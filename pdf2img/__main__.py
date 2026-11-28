"""入口：无参数启动图形界面，带参数走命令行。

    python -m pdf2img                    # 打开 GUI
    python -m pdf2img a.pdf -f jpg -d 300  # 命令行转换
"""

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from .cli import main as cli_main
        return cli_main(sys.argv[1:])

    from .gui import main as gui_main
    gui_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
