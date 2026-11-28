"""PyInstaller 打包入口（EXE 的 main 脚本）。

不能直接用 pdf2img/__main__.py 当入口：它用的是包内相对导入，
被当作顶层脚本运行时 __package__ 为空会失败。这里用绝对导入。

正常双击 → 打开图形界面。
设置环境变量 PDF2IMG_SELFTEST=1 再运行 → 跑一次真实转换并写结果到临时文件，
用于验证打包产物里的 PyMuPDF 二进制是否可用（--windowed 模式没有控制台）。
"""

import os
import sys
from pathlib import Path

# 源码直接运行时保证包可导入；打包后由 PyInstaller 收集，此句无副作用
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _selftest() -> int:
    """生成一份两页 PDF 并真实转成 PNG，把结果写到临时文件。"""
    import tempfile
    import traceback

    report = Path(tempfile.gettempdir()) / "pdf2img_selftest.txt"
    lines: list[str] = []
    ok = False
    try:
        import pymupdf
        from pdf2img.core import ConvertOptions, convert_pdf

        lines.append(f"argv0={sys.argv[0]}")
        lines.append(f"pymupdf={pymupdf.__version__}")

        work = Path(tempfile.mkdtemp(prefix="pdf2img_st_"))
        pdf = work / "selftest.pdf"
        doc = pymupdf.open()
        for i in range(2):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), f"selftest page {i + 1}", fontsize=24)
            page.draw_rect(pymupdf.Rect(72, 150, 400, 300), color=(0.2, 0.4, 0.8), width=2)
        doc.save(pdf)
        doc.close()

        res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=120, out_dir=work / "out"))
        sizes = [p.stat().st_size for p in res.images]
        lines.append(f"png: ok={res.ok_pages} failed={res.failed_pages} "
                     f"images={len(res.images)} sizes={sizes} error={res.error or '-'}")

        # WEBP 走 Pillow 编码，单独验证插件是否被打进产物
        rw = convert_pdf(pdf, ConvertOptions(fmt="webp", dpi=72, out_dir=work / "out_webp"))
        lines.append(f"webp: ok={rw.ok_pages} failed={rw.failed_pages} error={rw.error or '-'}")

        ok = (res.success and len(res.images) == 2 and all(s > 1000 for s in sizes)
              and rw.success and rw.ok_pages == 2)
    except Exception:
        lines.append(traceback.format_exc())

    lines.append("RESULT=" + ("PASS" if ok else "FAIL"))
    report.write_text("\n".join(lines), encoding="utf-8")
    return 0 if ok else 1


def main() -> None:
    if os.environ.get("PDF2IMG_SELFTEST") == "1":
        raise SystemExit(_selftest())

    from pdf2img.gui import main as gui_main
    gui_main()


if __name__ == "__main__":
    main()
