"""PDF 批量转图片核心引擎（纯本地处理，不联网）。"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

import pymupdf

SUPPORTED_FORMATS = ("png", "jpg", "webp")
DPI_MIN, DPI_MAX = 36, 600
JPG_DEFAULT_QUALITY = 90
# 单页渲染上限，防止 600 DPI + A0 图纸这类组合把内存吃爆（约 120MP / 360MB）
MAX_PIXELS = 120_000_000


@dataclass
class ConvertOptions:
    """转换参数。"""

    fmt: str = "png"                 # png / jpg / webp
    dpi: int = 150                   # 输出分辨率
    quality: int = JPG_DEFAULT_QUALITY  # 仅 jpg / webp 生效
    out_dir: Path | None = None      # 空则输出到各 PDF 同级的同名文件夹
    overwrite: bool = True
    pages: str = ""                  # 空=全部；支持 "1-3,5,8-"
    password: str = ""
    gray: bool = False               # 灰度输出（扫描件/文档更省体积）
    shrink_oversize: bool = False    # 超大页自动降 DPI，而不是直接报错
    skip_existing: bool = False      # 断点续转：图片已存在且不旧于 PDF 时跳过
    max_edge: int = 0                # 图片最长边像素上限，0 = 不限制

    def normalized_fmt(self) -> str:
        fmt = (self.fmt or "png").lower().lstrip(".")
        if fmt == "jpeg":
            fmt = "jpg"
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"不支持的图片格式：{self.fmt}（可选 png / jpg / webp）")
        return fmt

    def normalized_dpi(self) -> int:
        try:
            dpi = int(self.dpi)
        except (TypeError, ValueError):
            raise ValueError(f"分辨率必须是整数：{self.dpi}")
        if not DPI_MIN <= dpi <= DPI_MAX:
            raise ValueError(f"分辨率需在 {DPI_MIN}-{DPI_MAX} 之间：{dpi}")
        return dpi


@dataclass
class FileResult:
    """单个 PDF 的转换结果。"""

    pdf: Path
    out_dir: Path
    ok_pages: int = 0
    failed_pages: int = 0
    images: list[Path] = field(default_factory=list)
    error: str = ""
    skipped: bool = False
    interrupted: bool = False
    shrunk_pages: int = 0            # 因超限被自动降分辨率的页数
    skipped_pages: int = 0           # 断点续转时因已存在而跳过的页数
    elapsed: float = 0.0

    @property
    def success(self) -> bool:
        return not self.error and self.failed_pages == 0 and self.ok_pages + self.skipped_pages > 0

    @property
    def output_bytes(self) -> int:
        """已输出图片的总字节数。"""
        return sum(p.stat().st_size for p in self.images if p.exists())


@dataclass
class BatchSummary:
    """整批转换汇总。"""

    results: list[FileResult] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0

    @property
    def files_ok(self) -> int:
        return sum(1 for r in self.results if r.success)

    @property
    def files_failed(self) -> int:
        return sum(1 for r in self.results if not r.success and not r.skipped)

    @property
    def files_skipped(self) -> int:
        return sum(1 for r in self.results if r.skipped)

    @property
    def files_interrupted(self) -> int:
        return sum(1 for r in self.results if r.interrupted)

    @property
    def pages_ok(self) -> int:
        return sum(r.ok_pages + r.skipped_pages for r in self.results)

    @property
    def output_bytes(self) -> int:
        """整批输出图片的总字节数。"""
        return sum(r.output_bytes for r in self.results)

    @property
    def pages_failed(self) -> int:
        return sum(r.failed_pages for r in self.results)

    @property
    def elapsed(self) -> float:
        end = self.finished_at or time.time()
        return max(0.0, end - self.started_at)

    def clip(self, limit: int = 60) -> str:
        """单行汇总，适合写日志/终端输出。"""
        size = self.output_bytes
        return (f"成功 {self.files_ok} 个文件 / {self.pages_ok} 页，"
                f"失败 {self.files_failed} 个文件 / {self.pages_failed} 页"
                + (f"，跳过 {self.files_skipped} 个" if self.files_skipped else "")
                + (f"，中断 {self.files_interrupted} 个" if self.files_interrupted else "")
                + (f"，输出 {size / 1048576:.1f} MB" if size else "")
                + f"，耗时 {self.elapsed:.1f}s")


def parse_pages(expr: str, total: int) -> list[int]:
    """解析页码范围，返回 0 基页索引。

    支持 "1-3,5,8-"、"all"、"" 等写法，越界自动裁剪。
    """
    expr = (expr or "").strip().lower()
    if not expr or expr in {"all", "*"}:
        return list(range(total))

    picked: list[int] = []
    for chunk in re.split(r"[,，;；\s]+", expr):
        if not chunk:
            continue
        m = re.fullmatch(r"(\d*)\s*-\s*(\d*)", chunk)
        if m:
            start = int(m.group(1)) if m.group(1) else 1
            end = int(m.group(2)) if m.group(2) else total
        elif chunk.isdigit():
            start = end = int(chunk)
        else:
            raise ValueError(f"页码范围写法无法识别：{chunk}（示例：1-3,5,8-）")
        if start > end:
            start, end = end, start
        for p in range(max(1, start), min(total, end) + 1):
            if p - 1 not in picked:
                picked.append(p - 1)

    return [p for p in picked if 0 <= p < total]


def collect_pdfs(paths: Iterable[str | os.PathLike], recursive: bool = False) -> list[Path]:
    """把文件/文件夹混合列表展开成 PDF 路径列表（去重、保持顺序）。"""
    found: list[Path] = []
    seen: set[str] = set()

    def add(p: Path) -> None:
        key = str(p.resolve()).lower()
        if key not in seen:
            seen.add(key)
            found.append(p)

    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_dir():
            pattern = "**/*.pdf" if recursive else "*.pdf"
            for f in sorted(p.glob(pattern)):
                if f.is_file():
                    add(f)
        elif p.is_file() and p.suffix.lower() == ".pdf":
            add(p)

    return found


def _safe_stem(name: str) -> str:
    """清理 Windows 非法文件名字符。"""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return stem or "output"


def _unique_path(path: Path) -> Path:
    """文件已存在时追加序号，避免覆盖。"""
    if not path.exists():
        return path
    for i in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"无法为 {path.name} 生成可用文件名")


def _pix_to_bytes(pix: "pymupdf.Pixmap", fmt: str, quality: int) -> bytes:
    if fmt == "png":
        return pix.tobytes("png")
    # JPG 必须先去 alpha，否则编码失败
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    if fmt == "jpg":
        return pix.tobytes("jpeg", jpg_quality=quality)

    # PyMuPDF 不直接支持 webp，借 Pillow 编码（惰性导入，缺失时给明确提示）
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("输出 WEBP 需要 Pillow，请先执行：pip install pillow") from exc
    with Image.open(io.BytesIO(pix.tobytes("png"))) as im:
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def _friendly_error(exc: Exception) -> str:
    """把引擎抛出的英文异常转成用户能看懂的中文提示。"""
    raw = str(exc).strip() or exc.__class__.__name__
    low = raw.lower()
    if "failed to open" in low or "cannot open" in low or "no such file" in low:
        return "无法打开文件（可能已损坏、被占用或不是有效 PDF）"
    if "format error" in low or "no objects found" in low or "damaged" in low:
        return "PDF 结构损坏，无法解析"
    if "permission" in low or "access is denied" in low:
        return "没有读写权限（检查文件是否被占用或目录只读）"
    return raw


def _appdata_dir() -> Path | None:
    """设置/历史的存放目录：%APPDATA%/pdf2img，不可用时返回 None。"""
    base = os.environ.get("APPDATA") or Path.home()
    try:
        folder = Path(base) / "pdf2img"
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    except OSError:
        return None


def default_settings_path() -> Path | None:
    folder = _appdata_dir()
    return folder / "settings.json" if folder else None


def load_settings(path: str | os.PathLike | None = None) -> dict:
    """读取设置；文件缺失或损坏一律当作首次启动（返回空字典）。"""
    p = Path(path) if path else default_settings_path()
    if p is None or not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: dict, path: str | os.PathLike | None = None) -> bool:
    p = Path(path) if path else default_settings_path()
    if p is None:
        return False
    try:
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except OSError:
        return False


def default_history_path() -> Path | None:
    folder = _appdata_dir()
    return folder / "history.jsonl" if folder else None


def append_history(entry: dict, path: str | os.PathLike | None = None,
                   limit: int = 50) -> bool:
    """追加一条转换历史（JSONL），文件最多保留 limit 条。"""
    p = Path(path) if path else default_history_path()
    if p is None:
        return False
    try:
        lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
        lines.append(json.dumps(entry, ensure_ascii=False))
        p.write_text("\n".join(lines[-limit:]) + "\n", encoding="utf-8")
        return True
    except (OSError, TypeError, ValueError):
        return False


def read_history(path: str | os.PathLike | None = None, limit: int = 20) -> list[dict]:
    """读取最近的转换历史，损坏行跳过；无记录返回空列表。"""
    p = Path(path) if path else default_history_path()
    if p is None or not p.is_file():
        return []
    try:
        raw = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict] = []
    for line in raw[-limit:]:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def clear_history(path: str | os.PathLike | None = None) -> bool:
    p = Path(path) if path else default_history_path()
    if p is None:
        return False
    try:
        p.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def open_folder(path: str | os.PathLike) -> bool:
    """用系统文件管理器打开目录；目录不存在或调用失败返回 False。"""
    p = Path(path)
    if not p.is_dir():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True
    except OSError:
        return False


def pdf_page_count(path: str | os.PathLike) -> int | None:
    """快速读 PDF 页数；打不开或已加密未解锁时返回 None。"""
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                return None
            return int(doc.page_count)
    except Exception:
        return None


def pdf_preview_png(path: str | os.PathLike, page: int = 0, max_width: int = 360) -> bytes | None:
    """渲染指定页（0 基）缩略图 PNG 字节；越界、打不开或加密未解锁返回 None。"""
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass or not 0 <= page < doc.page_count:
                return None
            pg = doc.load_page(page)
            scale = max(0.1, min(8.0, max_width / max(pg.rect.width, 1.0)))
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return pix.tobytes("png")
    except Exception:
        return None


def convert_pdf(
    pdf_path: str | os.PathLike,
    opts: ConvertOptions,
    progress: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    subdir: str | None = None,
) -> FileResult:
    """转换单个 PDF 为逐页图片。异常不抛出，统一收敛到 FileResult.error。

    subdir 用于批量场景下的输出子文件夹名；缺省按 PDF 文件名（清理非法字符）。
    """
    pdf_path = Path(pdf_path)
    fmt = opts.normalized_fmt()
    dpi = opts.normalized_dpi()

    result = FileResult(pdf=pdf_path, out_dir=Path())
    t0 = time.perf_counter()

    try:
        base_out = Path(opts.out_dir).expanduser() if opts.out_dir else pdf_path.parent
        # 每个 PDF 一个同名子文件夹，避免多份 PDF 的图片混在一起
        out_dir = base_out / (subdir if subdir else _safe_stem(pdf_path.stem))
        out_dir.mkdir(parents=True, exist_ok=True)
        result.out_dir = out_dir

        with pymupdf.open(pdf_path) as doc:
            if doc.needs_pass:
                if not opts.password:
                    raise ValueError("PDF 已加密，请提供打开密码")
                if not doc.authenticate(opts.password):
                    raise ValueError("PDF 密码错误")

            total = doc.page_count
            if total == 0:
                raise ValueError("PDF 没有任何页面")

            indexes = parse_pages(opts.pages, total)
            if not indexes:
                raise ValueError(f"页码范围未命中任何页（共 {total} 页）")

            pad = max(3, len(str(total)))
            scale = dpi / 72.0
            pdf_mtime = pdf_path.stat().st_mtime

            for order, page_no in enumerate(indexes, 1):
                if should_stop and should_stop():
                    result.interrupted = True
                    break
                if progress:
                    progress(order - 1, len(indexes), pdf_path.name)
                try:
                    page = doc.load_page(page_no)
                    w, h = page.rect.width, page.rect.height
                    eff_scale = scale
                    if opts.max_edge > 0:
                        longest = max(w, h)
                        if longest * eff_scale > opts.max_edge:
                            eff_scale = opts.max_edge / longest
                    if (w * eff_scale) * (h * eff_scale) > MAX_PIXELS:
                        if not opts.shrink_oversize:
                            raise ValueError(
                                f"该页在 {dpi} DPI 下约需 {(w * eff_scale) * (h * eff_scale) / 1_000_000:.0f} 百万像素，"
                                f"超出安全上限 {MAX_PIXELS // 1_000_000} 百万，请降低分辨率"
                            )
                        # 自动降到刚好不超限的档位，留 2% 余量防浮点误差
                        eff_scale = 0.98 * (MAX_PIXELS / (w * h)) ** 0.5
                        result.shrunk_pages += 1
                    pix = page.get_pixmap(
                        matrix=pymupdf.Matrix(eff_scale, eff_scale), alpha=False,
                        colorspace=pymupdf.csGRAY if opts.gray else None,
                    )
                    data = _pix_to_bytes(pix, fmt, opts.quality)

                    img_name = f"{_safe_stem(pdf_path.stem)}_p{page_no + 1:0{pad}d}.{fmt}"
                    img_path = out_dir / img_name
                    if opts.skip_existing:
                        # 图片比源 PDF 新才算有效续转；PDF 更新过则全部重转，避免新旧混杂
                        if img_path.exists() and img_path.stat().st_mtime >= pdf_mtime:
                            result.skipped_pages += 1
                            continue
                    elif img_path.exists() and not opts.overwrite:
                        img_path = _unique_path(img_path)

                    img_path.write_bytes(data)
                    result.images.append(img_path)
                    result.ok_pages += 1
                except Exception as exc:  # 单页失败不影响其余页
                    result.failed_pages += 1
                    result.error = f"第 {page_no + 1} 页失败：{exc}" if not result.error else result.error

            if progress:
                progress(len(indexes), len(indexes), pdf_path.name)

    except Exception as exc:
        result.error = _friendly_error(exc)

    result.elapsed = time.perf_counter() - t0
    return result


def _plan_subdirs(pdf_paths: Sequence[str | os.PathLike], opts: ConvertOptions) -> list[str | None]:
    """统一输出目录时，同名 PDF（含仅大小写差异，NTFS 不区分）的图片
    会写进同一文件夹互相覆盖——预先给重复者加序号消歧。
    默认按 PDF 同级目录输出时不存在该问题，返回 None 让 convert_pdf 自行命名。
    """
    if not opts.out_dir:
        return [None] * len(pdf_paths)
    counts: dict[str, int] = {}
    for raw in pdf_paths:
        key = _safe_stem(Path(raw).stem).lower()
        counts[key] = counts.get(key, 0) + 1
    seen: dict[str, int] = {}
    plan: list[str | None] = []
    for raw in pdf_paths:
        stem = _safe_stem(Path(raw).stem)
        key = stem.lower()
        seen[key] = seen.get(key, 0) + 1
        plan.append(stem if counts[key] == 1 else f"{stem}_{seen[key]}")
    return plan


def convert_many(
    pdf_paths: Sequence[str | os.PathLike],
    opts: ConvertOptions,
    on_file_start: Callable[[Path, int, int], None] | None = None,
    on_page: Callable[[Path, int, int], None] | None = None,
    on_file_done: Callable[[FileResult], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> BatchSummary:
    """批量转换入口。回调用于 GUI 刷新进度，均带异常隔离。"""
    summary = BatchSummary()
    total = len(pdf_paths)
    subdirs = _plan_subdirs(pdf_paths, opts)

    for i, raw in enumerate(pdf_paths, 1):
        pdf = Path(raw)
        if should_stop and should_stop():
            break

        if on_file_start:
            _safe_call(on_file_start, pdf, i, total)

        def _page_progress(done: int, pages: int, _name: str, _pdf: Path = pdf) -> None:
            if on_page:
                _safe_call(on_page, _pdf, done, pages)

        res = convert_pdf(pdf, opts, progress=_page_progress, should_stop=should_stop,
                          subdir=subdirs[i - 1])
        summary.results.append(res)

        if on_file_done:
            _safe_call(on_file_done, res)

    summary.finished_at = time.time()
    return summary


def _safe_call(fn: Callable, *args) -> None:
    try:
        fn(*args)
    except Exception:
        pass  # 进度回调失败不应中断转换


def write_report(summary: BatchSummary, path: str | os.PathLike) -> Path:
    """导出纯文本报告，便于留档排查。"""
    out = Path(path)
    lines = [
        "PDF 转图片 · 转换报告",
        "=" * 46,
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"总结：{summary.clip()}",
        "",
    ]
    for r in summary.results:
        if r.skipped:
            status = "跳过"
        elif r.interrupted:
            status = "中断"
        else:
            status = "成功" if r.success else "失败"
        lines.append(f"[{status}] {r.pdf}")
        lines.append(f"    输出目录：{r.out_dir}")
        pages_line = f"    页数：成功 {r.ok_pages}"
        if r.skipped_pages:
            pages_line += f" / 跳过已存在 {r.skipped_pages}"
        pages_line += f" / 失败 {r.failed_pages}，耗时 {r.elapsed:.1f}s"
        lines.append(pages_line)
        if r.images:
            lines.append(f"    输出：{r.output_bytes / 1048576:.2f} MB（{len(r.images)} 张图片）")
        if r.shrunk_pages:
            lines.append(f"    其中 {r.shrunk_pages} 页超出安全上限，已自动降低分辨率")
        if r.error:
            lines.append(f"    错误：{r.error}")
        lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out
