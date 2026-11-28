"""pdf2img — PDF 批量转图片工具（纯本地处理，不联网、不上传）。"""

from .core import (
    DPI_MAX,
    DPI_MIN,
    SUPPORTED_FORMATS,
    BatchSummary,
    ConvertOptions,
    FileResult,
    collect_pdfs,
    convert_many,
    convert_pdf,
    parse_pages,
    write_report,
)

__version__ = "1.0.0"
__all__ = [
    "BatchSummary",
    "ConvertOptions",
    "FileResult",
    "SUPPORTED_FORMATS",
    "DPI_MIN",
    "DPI_MAX",
    "collect_pdfs",
    "convert_many",
    "convert_pdf",
    "parse_pages",
    "write_report",
]
