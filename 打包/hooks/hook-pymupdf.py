"""PyInstaller 本地 hook：PyMuPDF。

官方没有提供 pymupdf 的 hook，直接 --collect-all pymupdf 会把包内示例/开发文件
（mupdf-devel 等）一并收进产物，并连带拖入 pandas / torch / scipy 等无关重型库，
单文件体积会从 ~70MB 涨到 ~295MB。

这里只做两件事：
  binaries      —— 收集 pymupdf 目录下的 dll / pyd（真正的渲染引擎）
  hiddenimports —— 枚举 pymupdf 自身的 Python 子模块（共 14 个 .py，体积可忽略）
"""

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

binaries = collect_dynamic_libs("pymupdf")
hiddenimports = collect_submodules("pymupdf")
