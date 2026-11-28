"""启动器：自动寻找「同时带 tkinter 和 pymupdf」的 Python 来运行图形界面。

背景：部分精简版 Python（如某些嵌入式/工具内置 Python）不带 tkinter 模块。
本脚本只用标准库，可由任意 Python 执行；找到合适的解释器后再拉起 GUI。

    python launcher.py            # 自动选择解释器并启动界面
    python launcher.py --check    # 只体检，不启动
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NEED = "import tkinter, pymupdf"
CHECK_CODE = f"{NEED}; print('ok')"


def candidate_pythons() -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []

    def add(p: str | os.PathLike | None) -> None:
        if not p:
            return
        path = Path(p)
        if not path.name.lower().startswith("python"):
            return
        if path.suffix.lower() not in (".exe", ""):
            return
        if not path.is_file():
            return
        key = str(path.resolve()).lower()
        if key in seen:
            return
        seen.add(key)
        out.append(path)

    # 1. 当前解释器 + PATH
    add(sys.executable)
    for name in ("python", "python3"):
        add(shutil.which(name))

    # 2. py 启动器登记的所有版本
    try:
        res = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=15)
        for line in res.stdout.splitlines():
            for token in line.replace("\t", " ").split():
                if token.lower().endswith("python.exe"):
                    add(token)
    except Exception:
        pass

    # 3. 常见安装位置
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    for ver in ("313", "312", "311", "310", "39"):
        add(local / "Programs" / "Python" / f"Python{ver}" / "python.exe")
        add(Path(f"C:/Python{ver}/python.exe"))
    for base in ("C:/ProgramData/miniconda3", "C:/ProgramData/anaconda3",
                 str(Path.home() / "miniconda3"), str(Path.home() / "anaconda3"),
                 "D:/Soft/MINICONDA", "D:/miniconda3", "D:/anaconda3",
                 "C:/ProgramData/Miniconda3"):
        add(Path(base) / "python.exe")

    return out


def usable(python: Path) -> tuple[bool, str]:
    """返回 (是否可用, 说明)。缺失项会区分 tkinter / pymupdf。"""
    try:
        res = subprocess.run([str(python), "-c", CHECK_CODE],
                             capture_output=True, text=True, timeout=25)
        if res.returncode == 0 and "ok" in res.stdout:
            return True, "ok"
        err = (res.stderr or "").strip().splitlines()
        tail = err[-1] if err else "未知错误"
        if "tkinter" in tail:
            return False, "缺少 tkinter"
        if "pymupdf" in tail:
            return False, "缺少 pymupdf"
        return False, tail
    except subprocess.TimeoutExpired:
        return False, "检测超时"
    except Exception as exc:
        return False, str(exc)


def pick() -> tuple[Path | None, list[tuple[Path, str]]]:
    checked: list[tuple[Path, str]] = []
    for py in candidate_pythons():
        ok, why = usable(py)
        checked.append((py, why))
        if ok:
            return py, checked
    return None, checked


def pythonw_of(python: Path) -> Path:
    """同目录有 pythonw.exe 就用它，避免弹出黑窗口。"""
    pw = python.with_name("pythonw.exe")
    return pw if pw.is_file() else python


def main() -> int:
    check_only = "--check" in sys.argv
    py, checked = pick()

    if py is None:
        print("=" * 58)
        print("没有找到可用的 Python 运行环境。")
        print("=" * 58)
        if checked:
            print("已检测：")
            for path, why in checked:
                print(f"  [{why}] {path}")
        print("\n需要同时满足：① 带 tkinter 模块 ② 已安装 pymupdf")
        print("\n解决办法（任选其一）：")
        print("  1) 若上面某个环境只是缺 pymupdf，用它的 pip 安装：")
        print("     <上面的路径> -m pip install -r requirements.txt")
        print("  2) 安装官方 Python（自带 tkinter）：https://www.python.org/downloads/")
        print("     安装时勾选 Add python.exe to PATH，然后执行：")
        print("     python -m pip install -r requirements.txt")
        print("  3) 只想用命令行转换，可直接执行：")
        print("     python -m pdf2img 文件.pdf -f png -d 150")
        return 1

    print(f"使用解释器：{py}")
    if check_only:
        return 0

    target = py if py.name.lower() == "pythonw.exe" else pythonw_of(py)
    subprocess.Popen([str(target), "-m", "pdf2img"], cwd=str(ROOT), close_fds=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
