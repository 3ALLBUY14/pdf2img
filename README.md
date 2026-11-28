<div align="center">

# 📄 PDF 批量转图片

**批量把 PDF 每页导出为 PNG / JPG / WEBP —— 全程本地离线，不上传任何文件**

[![Release](https://img.shields.io/github/v/release/3ALLBUY14/pdf2img?style=flat-square&label=%E7%89%88%E6%9C%AC)](https://github.com/3ALLBUY14/pdf2img/releases)
[![Platform](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-Windows-blue?style=flat-square)](https://github.com/3ALLBUY14/pdf2img/releases)
[![Python](https://img.shields.io/badge/Python-3.9%2B-blue?style=flat-square)](https://www.python.org/)
[![Offline](https://img.shields.io/badge/100%25-%E6%9C%AC%E5%9C%B0%E7%A6%BB%E7%BA%BF-success?style=flat-square)](#-安装)

![软件界面](docs/screenshot.png)

**[⬇️ 下载免安装版](https://github.com/3ALLBUY14/pdf2img/releases)** —— 双击即用，无需安装 Python

</div>

## 🚀 快速上手（三步）

| 步骤 | 操作 |
|:---:| --- |
| **① 添加文件** | 点「＋ 添加 PDF」或「＋ 添加文件夹」，列表自动显示每个文件的页数 |
| **② 设置输出** | 选格式（PNG / JPG / WEBP）、分辨率（72 / 150 / 200 / 300 / 600 一键选）、保存位置 |
| **③ 开始转换** | 点「▶ 开始转换」，进度与日志实时反馈，完成后一键打开输出目录 |

> 💡 **输出规则**：`D:/docs/合同.pdf` → `D:/docs/合同/合同_p001.png`、`合同_p002.png` …（每个 PDF 自动建一个同名文件夹，不会混在一起）
>
> 💡 **转换前预览**：双击列表中的文件打开迷你查看器，`‹ ›` 按钮或 ← → 方向键逐页翻看，确认内容再转

## ✨ 功能亮点

| | |
| --- | --- |
| 🖼️ 三种格式 | PNG / JPG / WEBP 可选，质量可调，支持灰度输出省体积 |
| 🔍 分辨率可控 | 36–600 DPI，可限制图片最长边（如 2000px）方便微信 / 网页传输 |
| 🔒 加密 PDF | 界面直接输入打开密码即可转换 |
| 🛡️ 稳定可靠 | 超大页自动降档防卡死；单个文件 / 单页失败不影响其余；断点续转只补缺失页 |
| 🕘 省心顺手 | 记住上次设置与文件列表；转换历史一键重跑；超大批次自动防同名覆盖 |
| ⌨️ 命令行 | 支持脚本化批量处理（见下文） |

## 📦 安装

| 方式 | 步骤 |
| --- | --- |
| **免安装 EXE**<br>（推荐） | 到 [Releases](https://github.com/3ALLBUY14/pdf2img/releases) 下载 `PDF2IMG-v1.0.exe`，双击即用，无需安装 Python |
| **源码运行** | ① 安装 [Python 3.9+](https://www.python.org/downloads/)（安装时勾选 **tcl/tk**）<br>② `pip install -r requirements.txt`<br>③ 双击 **`启动工具.bat`**，或命令行执行 `python -m pdf2img` |

## ⌨️ 命令行用法

```bash
# 单个文件转 JPG，200 DPI，输出到指定目录
python -m pdf2img 报告.pdf -f jpg -d 200 -o D:/out

# 整个文件夹递归转换，只转前 3 页，灰度输出
python -m pdf2img D:/docs -r --pages 1-3 --gray

# 断点续转：跳过已存在的图片，只补缺失的页
python -m pdf2img D:/docs --skip-existing
```

<details>
<summary><b>查看全部参数</b></summary>

| 参数 | 说明 |
| --- | --- |
| `-f, --format` | 图片格式 `png` / `jpg` / `webp`，默认 png |
| `-d, --dpi` | 分辨率 36–600，默认 150 |
| `-o, --out` | 保存目录（默认每个 PDF 同级的同名文件夹） |
| `-p, --pages` | 页码范围，如 `1-3,5,8-` |
| `-q, --quality` | jpg / webp 质量 40–100，默认 90 |
| `--max-edge` | 图片最长边像素上限，0 = 不限 |
| `--gray` | 灰度输出 |
| `-r, --recursive` | 递归扫描子文件夹 |
| `--skip-existing` | 断点续转，跳过已存在图片 |
| `--password` | 加密 PDF 的打开密码 |
| `--no-overwrite` | 不覆盖同名图片，自动加序号 |
| `--report` | 输出统计报告到 txt |
| `--open` | 转换完成后打开输出目录 |
| `--quiet` | 只输出最终统计 |

退出码：`0` 全部成功，`1` 有失败项，`2` 参数或输入错误。

</details>

## ❓ 常见问题

| 现象 | 解决办法 |
| --- | --- |
| EXE 首次启动慢 | 单文件模式要先解压到临时目录，约 2–4 秒，属正常现象 |
| 杀毒软件报毒 | PyInstaller + PyMuPDF 组合的常见误报，添加信任即可 |
| 双击 bat 提示没有可用的 Python | 安装官方 Python 或 Anaconda（自带 tkinter），再执行 `pip install -r requirements.txt` |
| 大图纸提示超出上限 | A0 / A1 工程图请用 150–300 DPI，或勾选「超大页自动降分辨率」 |
| 加密 PDF 转换失败 | 在界面「密码」框输入打开密码后再转换 |

## 🛠️ 自己打包 EXE

```bash
python build_exe.py        # 产物：打包/dist/PDF转图片.exe
```

> 需要环境同时具备 `tkinter + pymupdf + pyinstaller`，脚本会自动探测可用解释器。

---

<div align="center">

**如果这个工具对你有帮助，欢迎点个 ⭐ Star**

</div>
