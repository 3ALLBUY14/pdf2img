# PDF 批量转图片（本地版）

把 PDF 的每一页转成 PNG / JPG / WEBP 图片。批量处理、可调分辨率、可指定保存目录，**全部在本机完成，不联网、不上传任何文件**。

## 启动

双击 **`启动工具.bat`**。

启动器会自动找一个可用的 Python（需带 tkinter 且装了 pymupdf），找到后拉起界面；找不到会列出检测过的环境并给出处理办法。已在运行时再次双击 EXE，会唤起已有窗口而不是多开。

命令行方式：

```bash
python -m pdf2img          # 图形界面
python -m pdf2img 文件.pdf  # 命令行转换
```

## 功能

- **批量**：一次加多个 PDF，或整个文件夹（可选递归子目录）
- **页数预览**：添加 PDF 后自动在列表里显示各文件页数（加密或打不开的显示 —），汇总处显示整批总页数
- **格式**：PNG / JPG / WEBP，JPG、WEBP 可调质量（40–100），可选灰度输出（扫描件更省体积）
- **分辨率**：36–600 DPI，常用 72 / 150 / 200 / 300 / 600 一键选（默认 150）
- **尺寸上限**：可限制图片最长边像素（如 2000px），按页等比缩小，方便微信 / 网页传输
- **保存目录**：默认每个 PDF 同级建同名文件夹；也可统一指定输出目录
- **页码范围**：留空转全部，支持 `1-3,5,8-`
- **结果统计**：结束时报告成功 / 失败的文件数与页数、输出体积（MB），可导出 txt 报告
- **状态列**：文件列表实时标记每个 PDF 的转换结果（✓ 页数 / ✗ 失败 / ■ 中断）
- **右键预览**：列表里右键或双击任一 PDF 打开迷你查看器，可 ‹ › 按钮或左右方向键翻页，逐页确认内容再转换
- **转换历史**：每批转换自动记录到本地（`%APPDATA%\pdf2img\history.jsonl`，界面和 CLI 都写），「≡ 历史」可查最近 20 次、一键打开当时的输出目录，或把该批源文件重新加回列表
- **异常隔离**：单个 PDF 或单页出错不影响其余，失败原因逐条记录
- **随时中断**：停止按钮在当前页完成后生效，已转好的图片保留
- **断点续转**：勾选「跳过已存在的图片」重跑同一批，只补缺的页；源 PDF 更新过会自动全部重转，不会新旧混杂（CLI `--skip-existing`）
- **记住设置**：关闭窗口时自动保存格式、分辨率、输出目录、窗口位置与文件列表（存 `%APPDATA%\pdf2img\settings.json`），下次打开直接沿用，已失效的文件自动跳过；可选「完成后自动打开」输出目录
- **键盘操作**：`Ctrl+O` 添加 PDF，回车开始转换（焦点在输入框内时回车不触发）
- **内存保护**：单页超过 1.2 亿像素（如 600 DPI 的 A0 图纸）会被拦截并提示降分辨率，避免吃爆内存；也可勾选「超大页自动降分辨率」，按页自动降到刚好不超限的档位（报告和日志会注明降档页数）
- **加密 PDF**：支持输入密码（界面密码框 / 命令行 `--password`）

## 输出规则

```
D:/docs/合同.pdf
  → D:/docs/合同/合同_p001.png
      D:/docs/合同/合同_p002.png
```

指定保存目录 `D:/out` 时 → `D:/out/合同/合同_p001.png`（仍按 PDF 名分文件夹，避免多份混在一起）。统一目录下出现同名 PDF（含仅大小写差异）时自动加序号分开存放，不会互相覆盖。

## 命令行

```bash
python -m pdf2img 报告.pdf -f jpg -d 200 -o D:/out
python -m pdf2img D:/docs -r --pages 1-3 --quality 85 --report out.txt
```

| 参数 | 说明 |
| --- | --- |
| `-f, --format` | `png` / `jpg` / `webp`，默认 png |
| `-d, --dpi` | 分辨率 36–600，默认 150 |
| `--max-edge` | 图片最长边像素上限，0=不限（如 2000） |
| `-o, --out` | 保存目录，默认 PDF 同级的同名文件夹 |
| `-p, --pages` | 页码范围，如 `1-3,5,8-` |
| `-q, --quality` | jpg/webp 质量 40–100，默认 90 |
| `-r, --recursive` | 递归扫描子文件夹 |
| `--no-overwrite` | 不覆盖同名图片，自动加序号 |
| `--password` | 加密 PDF 密码 |
| `--gray` | 灰度输出 |
| `--shrink` | 超大页自动降低分辨率而非报错 |
| `--skip-existing` | 断点续转：跳过已存在且不旧于 PDF 的图片 |
| `--open` | 转换完成后打开输出目录 |
| `--report` | 输出统计报告到 txt |
| `--quiet` | 只输出最终统计 |

退出码：`0` 全部成功，`1` 有失败项，`2` 参数或输入错误。

## DPI 与体积参考（A4 单页）

| DPI | 像素 | PNG 约 | JPG 约 |
| --- | --- | --- | --- |
| 72 | 595×842 | 60 KB | 25 KB |
| 150 | 1240×1754 | 200 KB | 80 KB |
| 200 | 1654×2339 | 350 KB | 130 KB |
| 300 | 2480×3508 | 700 KB | 260 KB |
| 600 | 4961×7016 | 2.5 MB | 900 KB |

扫描件、文字文档 150–200 DPI 足够；印刷或要放大看细节用 300 以上。

## 环境要求

- Python 3.9+，**必须带 tkinter**（官方安装包默认包含；部分精简版/嵌入式 Python 没有）
- `pymupdf`（转换引擎），`pillow`（仅 WEBP 输出需要）

```bash
python -m pip install -r requirements.txt
```

不需要 Poppler、Ghostscript 或 Office。

## 目录结构

```
启动工具.bat      双击入口（自动挑解释器）
launcher.py       解释器探测 + 启动
build_exe.py      打包为 EXE
exe_entry.py      打包入口（含产物自检）
pdf2img/
  core.py         转换引擎（渲染、页码解析、批量调度、报告）
  gui.py          桌面界面
  cli.py          命令行
  __main__.py     入口（无参→界面，带参→命令行）
打包/
  dist/           打包成品 PDF转图片.exe
  hooks/          hook-pymupdf.py（PyInstaller 本地 hook）
  app.ico         自动生成的图标
  build/ spec/    中间文件，可随时删除
tests/
  smoke_test.py       冒烟测试（17 组，100+ 断言）
  make_test_pdf.py    生成测试 PDF
  sample/             测试用 PDF 样本
```

## 打包为 EXE

```bash
python build_exe.py             # 单文件版（默认，分发用）
python build_exe.py --onedir    # 目录版，启动更快
python build_exe.py --console   # 带控制台窗口，用于排查启动失败
python build_exe.py --clean-out # 打包前清空旧产物
```

**产物位置**：`打包/dist/PDF转图片.exe`（单文件，43.8 MB）。复制这一个文件即可分发，目标机无需安装 Python。

### 打包配置

| 配置 | 值 | 说明 |
| --- | --- | --- |
| 模式 | `--onefile --windowed` | 单文件、无控制台窗口 |
| 入口 | `exe_entry.py` | 不能直接用 `pdf2img/__main__.py`，它靠包内相对导入，当脚本跑会失败 |
| 图标 | `打包/app.ico` | 由脚本用 Pillow 生成 7 种尺寸 |
| hook | `打包/hooks/hook-pymupdf.py` | 关键：见下 |
| 排除 | `EXCLUDES`（build_exe.py） | torch / pandas / scipy / numba / numpy 等 |
| 输出 | `打包/dist`、`打包/build`、`打包/spec` | 通过 `--distpath/--workpath/--specpath` 全收进一个目录 |

### 依赖处理（重点）

PyMuPDF **官方没有 PyInstaller hook**，所以要自己控制二进制收集：

- 直接用 `--collect-all pymupdf` 会连 `mupdf-devel`（6.7 MB 开发头文件）等一起收，并顺带把环境里的 pandas / scipy / torch 拖进依赖图 —— **实测产物从 44 MB 变成 295 MB**，打包耗时也从 30 秒涨到 5 分钟
- 正确做法是本地 hook 只收二进制：`collect_dynamic_libs("pymupdf")` 拿到 `mupdfcpp64.dll`(26 MB) + `_mupdf.pyd`(13 MB) + `_extra.pyd`，配合 `collect_submodules` 收 14 个 Python 子模块
- `EXCLUDES` 再加一层保险，避免依赖分析从其他路径绕进重型库
- WEBP 依赖 Pillow 的 `_webp.pyd`，Pillow 自带的 hook 会处理

打包环境要求：**同时具备 tkinter + pymupdf + pyinstaller**。`build_exe.py` 会复用 `launcher.py` 的候选解释器列表自动探测，当前解释器不满足时会自动切换过去重新执行。

### 验证打包产物

EXE 内置了自检开关（正常双击不受影响）：

```bash
set PDF2IMG_SELFTEST=1
打包\dist\PDF转图片.exe
type %TEMP%\pdf2img_selftest.txt
```

输出 `RESULT=PASS` 表示产物内的 PDF 渲染、PNG 输出、WEBP 编码都正常。本次实测：在独立目录 + 最小 PATH（仅 System32，无 Python 路径）下运行，2 页 PNG + 2 页 WEBP 全部成功。

## 界面设计规范

视觉走 Flat 桌面工具风：白卡片 + 极淡描边 + 单一蓝色强调。改界面时沿用下面这套 token，避免风格漂移（都在 `gui.py` 顶部）。

| 用途 | 值 |
| --- | --- |
| 页面底 / 卡片 | `#f7f8fa` / `#ffffff` |
| 描边 常规 / 强调 | `#e6e8ec` / `#d3d8e0` |
| 文字 主 / 次 / 弱 | `#111827` / `#5b6472` / `#98a0ae` |
| 强调 常态 / 悬停 / 按下 | `#2f6fed` / `#1f5bd8` / `#1a4fc0` |
| 强调浅底（索引片 / 悬停微亮） | `#eaf1ff` / `#e2e8f1` |
| 成功 / 失败 | `#16a34a` / `#dc2626` |
| 日志面板 | 底 `#0f172a`、字 `#cbd5e1` |

- **字号**：页面标题 15 / 卡片标题 10 / 正文 9 / 辅助 8，统一微软雅黑 UI；日志用 Consolas 9
- **间距**：8 为基准（4/8/12/16/20/24），全部经 `S()` 按屏幕 DPI 缩放，100%~200% 缩放下比例一致
- **按钮三档**：Primary（实心蓝，仅"开始转换""添加 PDF"）、Secondary（白底细边）、Quiet（无边框文字，用于清空类动作），统一手型光标
- **头部横幅**：Canvas 绘制的蓝色系渐变（`#4a83f0 → #1e50c8`，跨度加大保证可感知）+ 同色系亮色装饰圆，白色折角文档 logo、白字标题、白底胶囊徽章；随窗口宽度重绘
- **内容限宽**：内容区最大 `S(1150)` 居中（`_place_body`），超宽窗口下控件不再散满整屏；高度取窗口可用值，日志卡片作为唯一伸缩项吸收差值
- **日志面板**：圆角深色底板（Canvas 绘制，Text 内缩嵌入四角留白）+ 暗色滚动条（`Log.Vertical.TScrollbar`），与深底融合
- **分段选择器**：格式（PNG/JPG/WEBP）与分辨率预设用 `Chip` 胶囊（圆角、选中蓝底白字、悬停微亮、同组互斥），不用下拉框
- **图标**：统一用符号 ＋ − × ▶ ■ ↗ ≡ ↓，单色不用彩色 emoji
- **自绘组件**：`ProgressBar`（圆角进度条）、`Slider`（细槽 + 圆点手柄）、`CanvasButton`（圆角三态按钮，常态主按钮带纵向渐变，全部按钮不再用 ttk）、`RoundedEntry`（圆角输入框：聚焦描边变强调色、支持禁用态与随父拉伸；内嵌 Entry 必须 lift 到 Canvas 之上，否则被白底遮挡）、`ModernCheck`（圆角复选框 + 白色对勾）、`Chip`（胶囊选择格）、`draw_doc_glyph`（折角文档图形）——ttk 原生控件做不出这些形状
- **折角文档三处同款**：头部 logo（Canvas）、窗口图标（`make_app_icon` 逐像素画，圆角外透明）、EXE 图标（`build_exe.py` 用 Pillow 画同一造型）
- **进度区**：进度条右侧显示百分比；转换中状态点每 0.6s 呼吸闪烁，结束定格成功色/失败色
- **空状态**：文件列表为空时隐藏列表、显示淡色折角文档图形 + 引导文案（grid 切换而非浮层，避免盖住表头）

## 常见问题

- **双击后提示"没有找到可用的 Python 运行环境"**：按提示用某个环境的 pip 装 pymupdf，或装官方 Python 后再跑。带 tkinter 的常见来源：官方 Python、Anaconda / Miniconda。
- **EXE 首次启动慢**：单文件模式要先解压到临时目录，约 2–5 秒；之后每次启动同样有这个过程。想要秒开用 `--onedir` 打包。
- **EXE 被杀软拦了**：PyInstaller 单文件 + PyMuPDF 原生 DLL 是常见误报组合，加信任或用 `--onedir` 版本。
- **EXE 启动报"Error"**：检查系统 TEMP 目录是否可用（单文件模式必须能写临时目录）。用 `--console` 重打包可直接看到报错。
- **杀毒软件报毒**：PyMuPDF 内含原生 DLL，部分杀软误报，加信任即可。
- **转换很慢**：600 DPI 单页可达数秒，属正常；降低 DPI 或缩小页码范围。
- **大图纸报"超出安全上限"**：A0/A1 工程图请用 150–300 DPI。
- **中文乱码/空白**：源 PDF 本身字体内嵌异常，转出的图片与 PDF 阅读器显示一致。
- **脚本里跑测试**：`python tests/smoke_test.py`（在项目根目录执行）。
