"""生成测试用 PDF（不依赖外部素材）。"""

from pathlib import Path

import pymupdf


def make_pdf(path: Path, pages: int = 3, title: str = "测试文档") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page(width=595, height=842)  # A4 @72dpi
        page.insert_text((72, 100), f"{title} · 第 {i} 页",
                         fontname="china-s", fontsize=26, color=(0.1, 0.1, 0.1))
        page.insert_text((72, 150), "PDF to Image smoke test page.",
                         fontname="helv", fontsize=13, color=(0.3, 0.3, 0.3))
        page.insert_text((72, 180), f"page index = {i} / {pages}",
                         fontname="helv", fontsize=11, color=(0.45, 0.45, 0.45))
        page.draw_rect(pymupdf.Rect(72, 220, 523, 420), color=(0.15, 0.35, 0.75), width=1.5)
        page.draw_line(pymupdf.Point(72, 320), pymupdf.Point(523, 320), color=(0.8, 0.2, 0.2), width=2)
        page.draw_circle(pymupdf.Point(300, 500), 60, color=(0.2, 0.6, 0.3), width=2)
    doc.save(path)
    doc.close()
    return path


if __name__ == "__main__":
    target = Path(__file__).parent / "sample" / "测试文档.pdf"
    print(make_pdf(target))
