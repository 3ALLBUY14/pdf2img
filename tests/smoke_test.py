"""冒烟测试：核心转换链路 + 页码解析 + 异常计入统计。

运行：python tests/smoke_test.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymupdf  # noqa: E402

from pdf2img.core import (  # noqa: E402
    ConvertOptions,
    collect_pdfs,
    convert_many,
    convert_pdf,
    parse_pages,
)
from tests.make_test_pdf import make_pdf  # noqa: E402

failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  PASS  {name}")
    else:
        failures.append(f"{name} {detail}")
        print(f"  FAIL  {name} {detail}")


def png_size(path: Path) -> tuple[int, int]:
    """直接读 PNG 头（IHDR）取宽高，避免依赖 Pillow。"""
    data = path.read_bytes()[:33]
    return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))


def test_parse_pages() -> None:
    print("\n[1] 页码解析")
    check("空表达式=全部", parse_pages("", 5) == [0, 1, 2, 3, 4])
    check("单页", parse_pages("3", 5) == [2])
    check("区间", parse_pages("1-3", 5) == [0, 1, 2])
    check("混合", parse_pages("1-2,4", 5) == [0, 1, 3])
    check("开区间到尾", parse_pages("4-", 5) == [3, 4])
    check("越界裁剪", parse_pages("1-99", 5) == [0, 1, 2, 3, 4])
    check("倒序纠正", parse_pages("4-2", 5) == [1, 2, 3])
    try:
        parse_pages("abc", 5)
        check("非法输入报错", False)
    except ValueError:
        check("非法输入报错", True)


def test_png(tmp: Path) -> None:
    print("\n[2] PNG 转换（150 DPI）")
    pdf = make_pdf(tmp / "in" / "测试文档.pdf", pages=3)
    res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=150, out_dir=tmp / "out"))
    check("页数全部成功", res.ok_pages == 3 and res.failed_pages == 0, f"ok={res.ok_pages} fail={res.failed_pages}")
    check("输出图片存在", len(res.images) == 3 and all(p.exists() for p in res.images))
    w, h = png_size(res.images[0])
    expect_w, expect_h = round(595 * 150 / 72), round(842 * 150 / 72)
    check("像素尺寸正确", abs(w - expect_w) <= 1 and abs(h - expect_h) <= 1, f"got {w}x{h} expect {expect_w}x{expect_h}")
    check("输出目录按 PDF 名建子文件夹", res.out_dir == tmp / "out" / "测试文档", str(res.out_dir))
    check("文件名含页码", res.images[0].name.endswith("_p001.png"), res.images[0].name)


def test_jpg_webp(tmp: Path) -> None:
    print("\n[3] JPG / WEBP 转换")
    pdf = tmp / "in" / "测试文档.pdf"
    rj = convert_pdf(pdf, ConvertOptions(fmt="jpg", dpi=96, quality=80, out_dir=tmp / "out_jpg"))
    check("jpg 全部成功", rj.success and rj.ok_pages == 3, rj.error)
    check("jpg 后缀", rj.images and rj.images[0].suffix == ".jpg")
    check("jpg 体积合理", rj.images[0].stat().st_size > 3000)
    rw = convert_pdf(pdf, ConvertOptions(fmt="webp", dpi=96, out_dir=tmp / "out_webp"))
    check("webp 全部成功", rw.success and rw.ok_pages == 3, rw.error)


def test_page_range(tmp: Path) -> None:
    print("\n[4] 页码范围只转指定页")
    pdf = tmp / "in" / "测试文档.pdf"
    res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_range", pages="2"))
    check("只输出 1 张", len(res.images) == 1)
    check("正确页号", res.images[0].name.endswith("_p002.png"), res.images[0].name)


def test_batch_and_failure(tmp: Path) -> None:
    print("\n[5] 批量 + 失败统计")
    ok1 = make_pdf(tmp / "batch" / "A.pdf", pages=2)
    ok2 = make_pdf(tmp / "batch" / "B.pdf", pages=2)
    bad = tmp / "batch" / "broken.pdf"
    bad.write_bytes(b"%PDF-1.7\nthis is not a real pdf")
    notpdf = tmp / "batch" / "note.txt"
    notpdf.write_text("ignore me")

    found = collect_pdfs([tmp / "batch"])
    check("文件夹收集到 3 个 PDF", len(found) == 3, str([p.name for p in found]))

    summary = convert_many(found, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_batch"))
    check("文件成功数=2", summary.files_ok == 2, f"ok={summary.files_ok}")
    check("文件失败数=1", summary.files_failed == 1, f"fail={summary.files_failed}")
    check("页成功数=4", summary.pages_ok == 4, f"pages={summary.pages_ok}")
    failed = [r for r in summary.results if not r.success]
    check("失败项带错误原因", bool(failed and failed[0].error), failed[0].error if failed else "none")
    print("  汇总文案：" + summary.clip())


def test_password(tmp: Path) -> None:
    print("\n[6] 加密 PDF")
    src = tmp / "in" / "测试文档.pdf"
    enc = tmp / "in" / "加密.pdf"
    with pymupdf.open(src) as d:
        d.save(enc, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="123456", owner_pw="123456")
    r1 = convert_pdf(enc, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_enc"))
    check("无密码时报错", not r1.success and "加密" in r1.error, r1.error)
    r2 = convert_pdf(enc, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_enc", password="123456"))
    check("有密码时成功", r2.success, r2.error)
    r3 = convert_pdf(enc, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_enc", password="wrong"))
    check("错误密码报错", not r3.success, r3.error)


def test_options_guard() -> None:
    print("\n[7] 参数校验")
    for bad_fmt in ("gif", "bmp", "tiff"):
        try:
            ConvertOptions(fmt=bad_fmt).normalized_fmt()
            check(f"拒绝格式 {bad_fmt}", False)
        except ValueError:
            check(f"拒绝格式 {bad_fmt}", True)
    for bad_dpi in (0, 1000, "abc"):
        try:
            ConvertOptions(dpi=bad_dpi).normalized_dpi()
            check(f"拒绝 DPI {bad_dpi}", False)
        except ValueError:
            check(f"拒绝 DPI {bad_dpi}", True)
    check("jpeg 归一为 jpg", ConvertOptions(fmt="JPEG").normalized_fmt() == "jpg")


def test_no_overwrite(tmp: Path) -> None:
    print("\n[8] 不覆盖模式生成新文件")
    pdf = tmp / "in" / "测试文档.pdf"
    opts = ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_nowrite", overwrite=False)
    first = convert_pdf(pdf, opts)
    second = convert_pdf(pdf, opts)
    check("第二次生成新文件名", second.images[0].name != first.images[0].name,
          f"{first.images[0].name} vs {second.images[0].name}")


def test_interrupt(tmp: Path) -> None:
    print("\n[9] 手动中断")
    pdf = tmp / "in" / "测试文档.pdf"
    calls = {"n": 0}

    def stop_after_first() -> bool:
        calls["n"] += 1
        return calls["n"] > 1  # 第一次不返回停止，转完 1 页后中断

    res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_stop"),
                      should_stop=stop_after_first)
    check("标记为中断", res.interrupted)
    check("已完成页保留", res.ok_pages == 1, f"ok={res.ok_pages}")
    check("不记为失败页", res.failed_pages == 0)


def test_pixel_guard(tmp: Path) -> None:
    print("\n[10] 超大像素保护")
    big = tmp / "in" / "A0图纸.pdf"
    with pymupdf.open() as d:
        d.new_page(width=2384, height=3370)  # A0 @72dpi
        d.save(big)
    res = convert_pdf(big, ConvertOptions(fmt="png", dpi=600, out_dir=tmp / "out_big"))
    check("超限被拦截", not res.success and "超出安全上限" in res.error, res.error)
    ok = convert_pdf(big, ConvertOptions(fmt="png", dpi=150, out_dir=tmp / "out_big2"))
    check("降分辨率后可转换", ok.success, ok.error)


def test_settings(tmp: Path) -> None:
    print("\n[11] 设置持久化")
    try:
        from pdf2img.gui import load_settings, save_settings
    except ImportError as exc:
        print(f"  SKIP  缺少 tkinter，跳过：{exc}")
        return
    p = tmp / "settings.json"
    data = {"fmt": "JPG", "dpi": "300", "quality": 85, "same_dir": False}
    check("保存成功", save_settings(data, p))
    check("读回一致", load_settings(p) == data, str(load_settings(p)))
    p.write_text("{oops", encoding="utf-8")
    check("损坏文件返回空字典", load_settings(p) == {})
    check("缺失文件返回空字典", load_settings(tmp / "absent.json") == {})


def test_gray_and_shrink(tmp: Path) -> None:
    print("\n[12] 灰度输出 + 超大页自动降档")
    pdf = tmp / "in" / "测试文档.pdf"
    res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=96, gray=True, out_dir=tmp / "out_gray"))
    check("灰度 PNG 转换成功", res.success, res.error)
    check("PNG 颜色类型=灰度", res.images and res.images[0].read_bytes()[25] == 0)
    rj = convert_pdf(pdf, ConvertOptions(fmt="jpg", dpi=96, gray=True, out_dir=tmp / "out_grayjpg"))
    check("灰度 JPG 转换成功", rj.success and rj.ok_pages == 3, rj.error)

    big = tmp / "in" / "A0图纸.pdf"  # 由 [10] 生成
    strict = convert_pdf(big, ConvertOptions(fmt="png", dpi=600, out_dir=tmp / "out_strict"))
    check("默认仍硬拦截", not strict.success and "超出安全上限" in strict.error, strict.error)
    auto = convert_pdf(big, ConvertOptions(fmt="png", dpi=600, shrink_oversize=True,
                                           out_dir=tmp / "out_auto"))
    check("开启后转换成功", auto.success, auto.error)
    check("记录降档页数", auto.shrunk_pages == 1, f"shrunk={auto.shrunk_pages}")
    w, h = png_size(auto.images[0])
    check("像素不超上限", w * h <= 120_000_000, f"{w}x{h} = {w * h}")


def test_skip_existing(tmp: Path) -> None:
    print("\n[13] 断点续转（跳过已存在页）")
    import os

    from pdf2img.core import open_folder

    pdf = tmp / "in" / "测试文档.pdf"
    opts = ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_resume", skip_existing=True)
    r1 = convert_pdf(pdf, opts)
    check("首次全部转换", r1.success and r1.ok_pages == 3 and r1.skipped_pages == 0,
          f"ok={r1.ok_pages} skip={r1.skipped_pages}")

    r1.images[1].unlink()  # 模拟中断后第 2 页缺失
    r2 = convert_pdf(pdf, opts)
    check("重跑只补缺失页", r2.ok_pages == 1 and r2.skipped_pages == 2,
          f"ok={r2.ok_pages} skip={r2.skipped_pages}")
    check("跳过页计入成功", r2.success, r2.error)
    check("三张图齐全", len(list((tmp / "out_resume" / "测试文档").glob("*.png"))) == 3)

    os.utime(pdf, (time.time() + 100,) * 2)  # 源 PDF 变新：应全部重转，不留旧图
    r3 = convert_pdf(pdf, opts)
    check("源更新后全部重转", r3.ok_pages == 3 and r3.skipped_pages == 0,
          f"ok={r3.ok_pages} skip={r3.skipped_pages}")

    r4 = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_resume"))
    check("默认模式不受影响", r4.ok_pages == 3 and r4.skipped_pages == 0)
    check("open_folder 拒绝不存在的目录", not open_folder(tmp / "nope"))


def test_same_stem_and_pagecount(tmp: Path) -> None:
    print("\n[14] 同名 PDF 消歧 + 页数统计")
    from pdf2img.core import pdf_page_count

    a = make_pdf(tmp / "batchA" / "同名.pdf", pages=2)
    b = make_pdf(tmp / "batchB" / "同名.pdf", pages=3)
    summary = convert_many([a, b], ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_dup"))
    base = tmp / "out_dup"
    dirs = sorted(p.name for p in base.iterdir() if p.is_dir())
    check("同名 PDF 生成两个文件夹", len(dirs) == 2, str(dirs))
    check("重复者依次编号", dirs == ["同名_1", "同名_2"], str(dirs))
    check("两批图片都完整", all(len(list((base / d).glob("*.png"))) >= 2 for d in dirs))
    check("统计不受影响", summary.files_ok == 2, summary.clip())

    check("页数=2", pdf_page_count(a) == 2)
    check("页数=3", pdf_page_count(b) == 3)
    bad = tmp / "bad.pdf"
    bad.write_bytes(b"junk")
    check("坏文件返回 None", pdf_page_count(bad) is None)
    check("不存在的文件返回 None", pdf_page_count(tmp / "ghost.pdf") is None)
    enc = tmp / "in" / "加密.pdf"  # 由 [6] 生成
    check("加密未解锁返回 None", pdf_page_count(enc) is None)


def test_preview_and_history(tmp: Path) -> None:
    print("\n[15] 首页预览 + 转换历史")
    from pdf2img.core import append_history, clear_history, pdf_preview_png, read_history

    pdf = tmp / "in" / "测试文档.pdf"
    shot = pdf_preview_png(pdf)
    check("预览渲染成功", bool(shot) and shot[:8] == b"\x89PNG\r\n\x1a\n")
    thumb = tmp / "thumb.png"
    thumb.write_bytes(shot)
    w, h = png_size(thumb)
    check("缩略图宽度受控", w <= 361 and h > 0, f"{w}x{h}")
    check("坏文件返回 None", pdf_preview_png(tmp / "bad.pdf") is None)  # bad.pdf 由 [14] 生成
    check("加密返回 None", pdf_preview_png(tmp / "in" / "加密.pdf") is None)  # 由 [6] 生成

    hfile = tmp / "history.jsonl"
    check("写入历史", append_history({"t": "t1", "ok": 1, "out": "x"}, path=hfile))
    append_history({"t": "t2", "ok": 0, "out": "y"}, path=hfile)
    hist = read_history(path=hfile)
    check("读回 2 条", len(hist) == 2 and hist[-1]["t"] == "t2", str(hist))
    for i in range(60):
        append_history({"t": f"x{i}"}, path=hfile)
    check("超过上限被裁剪到 50", len(read_history(path=hfile, limit=100)) == 50)
    with hfile.open("a", encoding="utf-8") as f:
        f.write("{broken line\n")
    check("损坏行被跳过", len(read_history(path=hfile, limit=100)) == 50)
    check("清空历史", clear_history(path=hfile) and read_history(path=hfile) == [])
    check("清空后再清无害", clear_history(path=hfile))


def test_max_edge_and_history_src(tmp: Path) -> None:
    print("\n[16] 最长边限制 + 历史源列表")
    from pdf2img.core import append_history, read_history

    big = tmp / "in" / "A0图纸.pdf"  # 2384x3370，由 [10] 生成
    res = convert_pdf(big, ConvertOptions(fmt="png", dpi=600, max_edge=2000,
                                          out_dir=tmp / "out_me"))
    check("超大页限边后成功", res.success and res.shrunk_pages == 0, res.error)
    w, h = png_size(res.images[0])
    check("最长边=2000", max(w, h) == 2000, f"{w}x{h}")

    a4 = tmp / "in" / "测试文档.pdf"
    r2 = convert_pdf(a4, ConvertOptions(fmt="png", dpi=150, max_edge=1000,
                                        out_dir=tmp / "out_me2"))
    w2, h2 = png_size(r2.images[0])
    check("A4 限到 1000", max(w2, h2) == 1000, f"{w2}x{h2}")
    r3 = convert_pdf(a4, ConvertOptions(fmt="png", dpi=150, out_dir=tmp / "out_me3"))
    w3, _ = png_size(r3.images[0])
    check("不限时不缩放", w3 > 1000, f"w={w3}")

    hfile = tmp / "history.jsonl"
    srcs = ["D:/a/合同.pdf", "D:/b/发票.pdf"]
    check("历史写入源列表", append_history({"t": "t3", "src": srcs}, path=hfile))
    check("历史读回源列表", read_history(path=hfile)[-1].get("src") == srcs)


def test_preview_pages_bytes_guard(tmp: Path) -> None:
    print("\n[17] 多页预览 + 体积统计 + 单实例")
    from pdf2img.core import pdf_preview_png

    pdf = tmp / "in" / "测试文档.pdf"
    check("第 1 页渲染", bool(pdf_preview_png(pdf, 0)))
    check("第 3 页渲染", bool(pdf_preview_png(pdf, 2)))
    check("越界返回 None", pdf_preview_png(pdf, 3) is None)
    check("负页码返回 None", pdf_preview_png(pdf, -1) is None)

    res = convert_pdf(pdf, ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_bytes"))
    check("单文件体积=图片之和",
          res.output_bytes > 0 and res.output_bytes == sum(p.stat().st_size for p in res.images))
    summary = convert_many([pdf], ConvertOptions(fmt="png", dpi=72, out_dir=tmp / "out_bytes2"))
    check("汇总体积一致", summary.output_bytes == res.output_bytes)
    check("摘要含体积", "MB" in summary.clip(), summary.clip())

    if sys.platform == "win32":
        import ctypes
        try:
            from pdf2img.gui import _single_instance_guard
        except ImportError as exc:
            print(f"  SKIP  缺少 tkinter，跳过单实例：{exc}")
        else:
            check("首次创建互斥=允许", _single_instance_guard() is True)
            ctypes.windll.kernel32.CreateMutexW(None, False, "pdf2img_single_instance")
            check("已存在互斥=拒绝", _single_instance_guard() is False)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="pdf2img_test_"))
    try:
        print(f"临时目录：{tmp}")
        test_parse_pages()
        test_png(tmp)
        test_jpg_webp(tmp)
        test_page_range(tmp)
        test_batch_and_failure(tmp)
        test_password(tmp)
        test_options_guard()
        test_no_overwrite(tmp)
        test_interrupt(tmp)
        test_pixel_guard(tmp)
        test_settings(tmp)
        test_gray_and_shrink(tmp)
        test_skip_existing(tmp)
        test_same_stem_and_pagecount(tmp)
        test_preview_and_history(tmp)
        test_max_edge_and_history_src(tmp)
        test_preview_pages_bytes_guard(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n" + "=" * 46)
    if failures:
        print(f"失败 {len(failures)} 项：")
        for f in failures:
            print("  - " + f)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
