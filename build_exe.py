"""一键打包为 Windows EXE（PyInstaller）。

    python build_exe.py             # 单文件版（默认，分发方便）
    python build_exe.py --onedir    # 目录版（启动更快，适合自己常用）
    python build_exe.py --console   # 带控制台，用于排查启动问题

产物统一落在「打包/」目录下：
    打包/dist/PDF转图片.exe
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "打包"
HOOK_DIR = OUT_DIR / "hooks"
APP_NAME = "PDF转图片"
ENTRY = ROOT / "exe_entry.py"
REQUIRE = "import tkinter, pymupdf, PyInstaller; print('ok')"
ACCENT = "#2f6fed"

# 这些库本工具完全用不到。打包环境（Miniconda）里若装了它们，
# PyInstaller 的依赖分析可能顺藤摸瓜整包收进来，单文件会暴涨到几百 MB。
EXCLUDES = [
    "torch", "torchvision", "torchaudio", "tensorflow", "onnxruntime", "tensorboard",
    "pandas", "scipy", "numba", "llvmlite", "matplotlib", "sklearn", "sympy",
    "numpy", "h5py", "dask", "cv2", "xgboost", "sqlalchemy",
    "IPython", "jupyter", "notebook", "nbconvert", "nbformat", "ipykernel",
    "pytest", "pydoc_data", "PyQt5", "PyQt6", "PySide2", "PySide6", "wx",
    "tkinter.test",
]


# ---------------------------------------------------------------- 环境选择
def can_build(python: Path) -> bool:
    try:
        r = subprocess.run([str(python), "-c", REQUIRE],
                           capture_output=True, text=True, timeout=60)
        return r.returncode == 0 and "ok" in r.stdout
    except Exception:
        return False


def candidate_pythons() -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []

    def add(p) -> None:
        if not p:
            return
        path = Path(p)
        if not path.is_file():
            return
        key = str(path.resolve()).lower()
        if key not in seen:
            seen.add(key)
            out.append(path)

    add(sys.executable)
    try:  # 复用启动器的探测逻辑，保持"能找到带 tkinter 的 Python"这一套判断
        import launcher
        for p in launcher.candidate_pythons():
            add(p)
    except Exception:
        pass
    add(r"D:\Soft\MINICONDA\python.exe")
    add(r"C:\ProgramData\miniconda3\python.exe")
    return out


def ensure_env() -> Path:
    """返回可用的打包解释器；若当前不是，则用它重新执行本脚本。"""
    if can_build(Path(sys.executable)):
        return Path(sys.executable)

    print("当前解释器缺少 tkinter / pymupdf / PyInstaller，正在查找可用的 Python…")
    for py in candidate_pythons():
        if py.resolve() == Path(sys.executable).resolve():
            continue
        if can_build(py):
            print(f"切换到：{py}")
            code = subprocess.call([str(py), str(Path(__file__).resolve()), *sys.argv[1:]])
            raise SystemExit(code)
        print(f"  [跳过] {py}")

    print("\n没有找到可用于打包的环境。需要同时满足：tkinter + pymupdf + PyInstaller。")
    print("在目标环境执行：")
    print("  <该环境的 python> -m pip install -r requirements.txt pyinstaller")
    raise SystemExit(1)


# ---------------------------------------------------------------- 图标
def make_icon(target: Path) -> bool:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("! 未安装 Pillow，跳过图标（EXE 将使用默认图标）")
        return False

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    u = size / 32.0
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(7 * u), fill=ACCENT)
    # 白色折角文档 + 三条内容线（与界面 logo / 窗口图标同款造型）
    doc = [int(9 * u), int(5 * u), int(23 * u), int(27 * u)]
    fold = int(5 * u)
    draw.rounded_rectangle(doc, radius=int(2 * u), fill="#ffffff")
    draw.polygon([(doc[2] - fold, doc[1] + 1), (doc[2] - 1, doc[1] + fold),
                  (doc[2] - fold, doc[1] + fold)], fill="#dbe7ff")
    for y in (12, 16, 20):
        draw.rounded_rectangle([int(13 * u), int(y * u), int(19 * u), int((y + 2) * u) - 1],
                               radius=int(1 * u), fill=ACCENT)

    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, format="ICO",
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return True


# ---------------------------------------------------------------- 打包
def build(onefile: bool, console: bool) -> int:
    dist = OUT_DIR / "dist"
    work = OUT_DIR / "build"
    spec = OUT_DIR / "spec"
    for d in (dist, work, spec):
        d.mkdir(parents=True, exist_ok=True)

    ico = OUT_DIR / "app.ico"
    has_icon = make_icon(ico)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile" if onefile else "--onedir",
        "--console" if console else "--windowed",
        "--name", APP_NAME,
        "--distpath", str(dist),
        "--workpath", str(work),
        "--specpath", str(spec),
        "--paths", str(ROOT),
        "--additional-hooks-dir", str(HOOK_DIR),
        "--log-level", "INFO",
    ]
    for mod in EXCLUDES:
        cmd += ["--exclude-module", mod]
    if has_icon:
        cmd += ["--icon", str(ico)]
    cmd.append(str(ENTRY))

    print("=" * 60)
    print(f"模式：{'单文件' if onefile else '目录'}｜{'控制台' if console else '无控制台'}")
    print(f"入口：{ENTRY.name}")
    print(f"输出：{dist}")
    print("=" * 60)

    t0 = time.time()
    code = subprocess.call(cmd, cwd=str(ROOT))
    elapsed = time.time() - t0

    if code != 0:
        print(f"\n[失败] PyInstaller 返回码 {code}，耗时 {elapsed:.0f}s")
        print("排查建议：加 --console 重新打包，运行 EXE 查看报错")
        return code

    exe = dist / f"{APP_NAME}.exe" if onefile else dist / APP_NAME / f"{APP_NAME}.exe"
    size_mb = exe.stat().st_size / 1024 / 1024 if exe.exists() else 0

    print("\n" + "=" * 60)
    print("打包完成")
    print(f"  文件：{exe}")
    print(f"  体积：{size_mb:.1f} MB")
    print(f"  耗时：{elapsed:.0f} 秒")
    if onefile:
        print("  提示：单文件首次启动需解压到临时目录，约 2-4 秒；可加 --onedir 换启动速度")
    print("=" * 60)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="打包 PDF 转图片工具为 EXE")
    ap.add_argument("--onedir", action="store_true", help="目录模式（启动更快）")
    ap.add_argument("--console", action="store_true", help="保留控制台窗口，便于排错")
    ap.add_argument("--clean-out", action="store_true", help="打包前删除旧的 打包/ 目录")
    args = ap.parse_args()

    if args.clean_out:
        # 只清产物与中间文件，保留 hooks/（手工维护，删掉会退回 295MB 的臃肿打包）
        for sub in ("dist", "build", "spec"):
            target = OUT_DIR / sub
            if target.exists():
                shutil.rmtree(target)
                print(f"已清理 {target}")

    ensure_env()
    return build(onefile=not args.onedir, console=args.console)


if __name__ == "__main__":
    raise SystemExit(main())
