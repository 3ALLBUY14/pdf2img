"""命令行入口：python -m pdf2img <PDF或目录> [选项]"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .core import (
    DPI_MAX,
    DPI_MIN,
    SUPPORTED_FORMATS,
    ConvertOptions,
    append_history,
    collect_pdfs,
    convert_many,
    open_folder,
    write_report,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pdf2img",
        description="PDF 批量转图片（纯本地处理，不上传文件）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python -m pdf2img a.pdf b.pdf -f jpg -d 200 -o D:/out\n"
               "  python -m pdf2img D:/docs -r --pages 1-3\n",
    )
    p.add_argument("inputs", nargs="+", help="PDF 文件或包含 PDF 的文件夹（可多个）")
    p.add_argument("-f", "--format", default="png", type=str.lower,
                   choices=list(SUPPORTED_FORMATS), help="图片格式，默认 png")
    p.add_argument("-d", "--dpi", default=150, type=int,
                   help=f"输出分辨率，{DPI_MIN}-{DPI_MAX}，默认 150")
    p.add_argument("-o", "--out", default=None, help="保存目录（默认每个 PDF 同级的同名文件夹）")
    p.add_argument("-p", "--pages", default="", help="页码范围，如 1-3,5,8-（默认全部）")
    p.add_argument("-q", "--quality", default=90, type=int, help="jpg/webp 质量 40-100，默认 90")
    p.add_argument("-r", "--recursive", action="store_true", help="递归扫描子文件夹")
    p.add_argument("--no-overwrite", action="store_true", help="不覆盖同名图片，自动加序号")
    p.add_argument("--password", default="", help="加密 PDF 的打开密码")
    p.add_argument("--gray", action="store_true", help="灰度输出，扫描件/文档更省体积")
    p.add_argument("--shrink", action="store_true", help="超大页自动降低分辨率而非报错")
    p.add_argument("--skip-existing", action="store_true",
                   help="断点续转：跳过已存在且不旧于 PDF 的图片")
    p.add_argument("--max-edge", default=0, type=int,
                   help="图片最长边像素上限，0=不限（如 2000）")
    p.add_argument("--open", action="store_true", help="转换完成后打开输出目录")
    p.add_argument("--report", default=None, help="把转换报告写入指定 txt 文件")
    p.add_argument("--quiet", action="store_true", help="只输出最终统计")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not DPI_MIN <= args.dpi <= DPI_MAX:
        print(f"错误：分辨率需在 {DPI_MIN}-{DPI_MAX} 之间", file=sys.stderr)
        return 2
    if not 1 <= args.quality <= 100:
        print("错误：质量需在 1-100 之间", file=sys.stderr)
        return 2
    if args.max_edge < 0:
        print("错误：最长边上限不能为负数（0 表示不限制）", file=sys.stderr)
        return 2

    pdfs = collect_pdfs(args.inputs, recursive=args.recursive)
    if not pdfs:
        print("错误：没有找到任何 PDF 文件", file=sys.stderr)
        return 2

    opts = ConvertOptions(
        fmt=args.format,
        dpi=args.dpi,
        quality=args.quality,
        out_dir=Path(args.out) if args.out else None,
        overwrite=not args.no_overwrite,
        pages=args.pages,
        password=args.password,
        gray=args.gray,
        shrink_oversize=args.shrink,
        skip_existing=args.skip_existing,
        max_edge=args.max_edge,
    )

    total = len(pdfs)
    mode = f"{args.format.upper()} @ {args.dpi} DPI" + (" · 灰度" if args.gray else "")
    if args.max_edge:
        mode += f" · 最长边 {args.max_edge}px"
    print(f"待转换 {total} 个 PDF → {mode}")

    def on_start(pdf: Path, idx: int, count: int) -> None:
        if not args.quiet:
            print(f"[{idx}/{count}] {pdf.name}", end="", flush=True)

    def on_done(res) -> None:
        if args.quiet:
            return
        if res.success:
            print(f"  -> {res.ok_pages} 页 OK ({res.elapsed:.1f}s)")
        else:
            print(f"  -> 失败：{res.error or str(res.failed_pages) + ' 页失败'}")

    summary = convert_many(pdfs, opts, on_file_start=on_start, on_file_done=on_done)

    print("-" * 46)
    print(summary.clip())
    if args.report:
        path = write_report(summary, args.report)
        print(f"报告已写入：{path}")
    if args.open and summary.results:
        first_ok = next((r for r in summary.results if r.success), summary.results[0])
        open_folder(first_ok.out_dir)
    hist_out = next((r for r in summary.results if r.success), None)
    append_history({
        "t": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": total,
        "ok": summary.files_ok,
        "fail": summary.files_failed,
        "pages": summary.pages_ok,
        "out": str(hist_out.out_dir) if hist_out else "",
        "src": [str(p) for p in pdfs],
        "mb": round(summary.output_bytes / 1048576, 2),
    })

    return 0 if summary.files_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
