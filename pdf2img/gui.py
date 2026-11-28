"""PDF 批量转图片 · 桌面界面（tkinter，纯本地运行）。

视觉规范：Flat 桌面工具风 —— 白卡片 + 极淡描边 + 单一蓝色强调。
所有像素值经 S() 按屏幕 DPI 缩放，保证 100%~200% 缩放下比例一致。
"""

from __future__ import annotations

import queue
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .core import (
    DPI_MAX,
    DPI_MIN,
    ConvertOptions,
    FileResult,
    append_history,
    clear_history,
    collect_pdfs,
    convert_many,
    load_settings,
    open_folder,
    pdf_page_count,
    pdf_preview_png,
    read_history,
    save_settings,
    write_report,
)

# ---------------------------- 设计 token ----------------------------
APP_TITLE = "PDF 批量转图片"

BG = "#f7f8fa"            # 页面底色
SURFACE = "#ffffff"       # 卡片
SURFACE_ALT = "#f3f5f8"   # 悬停 / 芯片底色
BORDER = "#e6e8ec"        # 常规描边
BORDER_STRONG = "#d3d8e0"  # 强调描边

TEXT = "#111827"          # 主文字
TEXT_MUTED = "#5b6472"    # 次文字
TEXT_FAINT = "#98a0ae"    # 弱文字

ACCENT = "#2f6fed"        # 强调色
ACCENT_HOVER = "#1f5bd8"
ACCENT_ACTIVE = "#1a4fc0"
ACCENT_SOFT = "#eaf1ff"

SUCCESS = "#16a34a"
SUCCESS_SOFT = "#ecfdf5"
DANGER = "#dc2626"
DANGER_SOFT = "#fef2f2"

TRACK = "#e4e8ee"         # 进度条底槽
HEAD_BG = "#f7f8fa"       # 表头 / 分组底
SELECT_BG = "#e8f0fe"     # 列表选中
ZEBRA = "#fafbfc"         # 斑马纹

LOG_BG = "#0f172a"
LOG_FG = "#cbd5e1"

BASE = "Microsoft YaHei UI"
FONT_H1 = (BASE, 15, "bold")
FONT_CARD = (BASE, 10, "bold")
FONT = (BASE, 9)
FONT_B = (BASE, 9, "bold")
FONT_S = (BASE, 8)
FONT_MONO = ("Consolas", 9)

DPI_PRESETS = (72, 150, 200, 300, 600)
LABEL_W = 8

SCALE = 1.0  # 由 main() 按屏幕 DPI 设置


def S(px: float) -> int:
    """像素值按屏幕 DPI 缩放，保证高分屏下间距比例一致。"""
    return max(1, int(round(px * SCALE)))


# ---------------------------- 通用圆角绘制 ----------------------------
def round_rect(cv: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
               r: float, **kw) -> int:
    """在 Canvas 上画圆角矩形（用平滑多边形近似）。"""
    kw.setdefault("outline", "")
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
           x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def draw_doc_glyph(cv: tk.Canvas, x: float, y: float, w: float, h: float, *,
                   fill: str, outline: str, line_color: str, fold_color: str) -> None:
    """画一个带折角和内容线的文档图形（logo / 空状态 / 图标共用同一造型）。"""
    fold = h * 0.26
    body_w = w * 0.74
    round_rect(cv, x, y, x + body_w, y + h, h * 0.08, fill=fill, outline=outline)
    cv.create_polygon(x + body_w - fold, y, x + body_w, y + fold,
                      x + body_w - fold, y + fold, fill=fold_color, outline=outline)
    for frac in (0.44, 0.62, 0.80):
        cv.create_line(x + w * 0.16, y + h * frac, x + body_w - w * 0.14, y + h * frac,
                       fill=line_color, width=max(1, S(1)))


# ---------------------------- 自绘圆角进度条 ----------------------------
class ProgressBar(tk.Canvas):
    """ttk 进度条无法圆角，这里用 Canvas 画：8px 高、两端圆角。"""

    def __init__(self, master: tk.Misc, height: int = 8, **kw) -> None:
        self._h = S(height)
        super().__init__(master, height=self._h, bg=SURFACE,
                         highlightthickness=0, bd=0, **kw)
        self._pct = 0.0
        self._color = ACCENT
        self.bind("<Configure>", lambda _e: self._redraw())

    def set(self, pct: float, color: str | None = None) -> None:
        self._pct = max(0.0, min(100.0, float(pct)))
        if color:
            self._color = color
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self._h
        if w <= 2 or h <= 2:
            return
        r = h / 2
        round_rect(self, 0, 0, w, h, r, fill=TRACK)
        if self._pct > 0:
            fw = max(h, w * self._pct / 100.0)
            round_rect(self, 0, 0, fw, h, r, fill=self._color)


# ---------------------------- 自绘滑块 ----------------------------
class Slider(tk.Canvas):
    """替代 ttk.Scale：细槽 + 圆形手柄，和扁平风格统一；禁用态整体灰化。"""

    def __init__(self, master: tk.Misc, var: tk.DoubleVar, low: int = 40, high: int = 100,
                 width: int = 140, command=None) -> None:
        self._h = S(20)
        self._w = S(width)
        super().__init__(master, width=self._w, height=self._h, bg=SURFACE,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._var, self._min, self._max, self._cmd = var, low, high, command
        self._enabled = True
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_press)
        self._var.trace_add("write", lambda *_a: self._redraw())

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.config(cursor="hand2" if enabled else "arrow")
        self._redraw()

    # -- 几何 --
    def _dot(self) -> float:
        return S(13)

    def _pad(self) -> float:
        return self._dot() / 2 + S(1)

    def _x_of(self, value: float) -> float:
        span = max(1.0, self.winfo_width() - self._pad() * 2)
        ratio = (value - self._min) / float(self._max - self._min)
        return self._pad() + span * max(0.0, min(1.0, ratio))

    def _value_at(self, x: float) -> int:
        pad = self._pad()
        span = max(1.0, self.winfo_width() - pad * 2)
        ratio = max(0.0, min(1.0, (x - pad) / span))
        return int(round(self._min + ratio * (self._max - self._min)))

    def _on_press(self, event) -> None:
        if not self._enabled:
            return
        value = self._value_at(event.x)
        if value != int(float(self._var.get())):
            self._var.set(value)
            if self._cmd:
                self._cmd(value)

    def _redraw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self._h
        if w <= 4:
            return
        cy, pad, th = h / 2, self._pad(), S(4)
        round_rect(self, pad, cy - th / 2, w - pad, cy + th / 2, th / 2,
                   fill=TRACK if self._enabled else "#eef0f4")
        x = self._x_of(float(self._var.get() or self._min))
        if self._enabled and x > pad + 0.5:
            round_rect(self, pad, cy - th / 2, x, cy + th / 2, th / 2, fill=ACCENT)
        d = self._dot()
        self.create_oval(x - d / 2, cy - d / 2, x + d / 2, cy + d / 2,
                         fill="#ffffff",
                         outline=ACCENT if self._enabled else "#dfe3ea",
                         width=max(1, S(2)) if self._enabled else 1)


# ---------------------------- 自绘圆角按钮 ----------------------------
class CanvasButton(tk.Canvas):
    """自绘扁平按钮：圆角 + 悬停/按下/禁用三态，替代 ttk 方角按钮。

    style: primary（实心蓝）/ secondary（白底细边）/ quiet（无边框文字）。
    """

    STYLES = {
        "primary": dict(bg=ACCENT, hover=ACCENT_HOVER, active=ACCENT_ACTIVE,
                        disabled="#a9c2f0", fg="#ffffff", fg_disabled="#f0f4fb",
                        border=None, border_hover=None),
        "secondary": dict(bg=SURFACE, hover=SURFACE_ALT, active=SURFACE_ALT,
                          disabled=SURFACE, fg=TEXT, fg_disabled=TEXT_FAINT,
                          border=BORDER_STRONG, border_hover="#b9c1cd"),
        "quiet": dict(bg=SURFACE, hover=SURFACE_ALT, active=SURFACE_ALT,
                      disabled=SURFACE, fg=TEXT_MUTED, fg_disabled="#c3c9d4",
                      border=None, border_hover=None, fg_hover=ACCENT),
    }

    def __init__(self, master: tk.Misc, text: str, command=None,
                 style: str = "secondary", font=FONT, padx: int = 11, pady: int = 7) -> None:
        self._text, self._cmd = text, command
        self._st = self.STYLES[style]
        self._tkfont = tkfont.Font(font=font)
        self._enabled = True
        w = self._tkfont.measure(text) + S(padx) * 2
        h = self._tkfont.metrics("linespace") + S(pady) * 2
        super().__init__(master, width=w, height=h, bg=SURFACE,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._paint("normal")
        self.bind("<Enter>", lambda _e: self._paint("hover"))
        self.bind("<Leave>", lambda _e: self._paint("normal"))
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.config(cursor="hand2" if enabled else "arrow")
        self._paint("normal")

    def _paint(self, state: str) -> None:
        self.delete("all")
        st = self._st
        border = st["border"]
        if not self._enabled:
            bg, fg, border = st["disabled"], st["fg_disabled"], ("#eceef2" if border else None)
        elif state == "pressed":
            bg, fg = st["active"], st["fg"]
        elif state == "hover":
            bg, fg = st["hover"], st.get("fg_hover", st["fg"])
            if border:
                border = st["border_hover"]
        else:
            bg, fg = st["bg"], st["fg"]
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:  # 首次布局前 winfo 尺寸未定，用请求值
            w, h = int(self["width"]), int(self["height"])
        if (self._st is self.STYLES["primary"] and self._enabled and state == "normal"):
            self._paint_gradient(w, h)
        else:
            round_rect(self, 1, 1, w - 1, h - 1, S(6), fill=bg,
                       outline=border if border else bg)
        self.create_text(w / 2, h / 2, text=self._text, font=self._tkfont, fill=fg)

    def _paint_gradient(self, w: int, h: int) -> None:
        """常态主按钮：纵向渐变（上浅下深），按行做圆角裁剪。"""
        r = S(6)
        c1, c2 = (91, 143, 245), (41, 99, 214)
        for y in range(1, h - 1):
            d = (r - y) if y < r else ((y - (h - 1 - r)) if y > (h - 1 - r) else 0.0)
            inset = max(0.0, r - (max(0.0, r * r - d * d)) ** 0.5)
            t = (y - 1) / max(1, h - 3)
            color = "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))
            self.create_line(1 + inset, y, w - 1 - inset, y, fill=color)

    def _on_press(self, _event) -> None:
        if self._enabled:
            self._paint("pressed")

    def _on_release(self, event) -> None:
        if not self._enabled:
            return
        self._paint("normal")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2:  # 未布局时 winfo 尺寸不可用，退回请求值
            w, h = int(self["width"]), int(self["height"])
        if 0 <= event.x < w and 0 <= event.y < h and self._cmd:
            self._cmd()


# ---------------------------- 自绘复选框 ----------------------------
class ModernCheck(tk.Frame):
    """自绘圆角复选框：选中为主题色圆角块 + 白色对勾，替代系统旧样式。"""

    def __init__(self, master: tk.Misc, text: str, variable: tk.BooleanVar,
                 command=None, font=FONT) -> None:
        super().__init__(master, bg=SURFACE)
        self._var, self._cmd = variable, command
        box = tk.Canvas(self, width=S(16), height=S(16), bg=SURFACE,
                        highlightthickness=0, bd=0, cursor="hand2")
        box.pack(side="left")
        tk.Label(self, text=text, bg=SURFACE, fg=TEXT_MUTED, font=font,
                 cursor="hand2").pack(side="left")
        self._box = box
        for w in (box, self):
            w.bind("<Button-1>", self._toggle)
        for child in self.winfo_children():
            child.bind("<Button-1>", self._toggle)
        variable.trace_add("write", lambda *_a: self._safe_paint())
        self._safe_paint()

    def _toggle(self, _event=None) -> None:
        self._var.set(not self._var.get())
        if self._cmd:
            self._cmd()

    def _safe_paint(self) -> None:
        try:
            self._paint()
        except tk.TclError:
            pass  # 窗口销毁后 trace 仍可能触发

    def _paint(self) -> None:
        c = self._box
        c.delete("all")
        checked = bool(self._var.get())
        round_rect(c, 0.5, 0.5, S(15.5), S(15.5), S(4.5),
                   fill=ACCENT if checked else SURFACE,
                   outline=ACCENT if checked else "#b9c3d2")
        if checked:
            c.create_line(S(3.5), S(8.5), S(7), S(11.5), S(12.5), S(4.5),
                          fill="#ffffff", width=max(2, S(1.6)),
                          capstyle="round", joinstyle="round")


# ---------------------------- 胶囊分段选择器 ----------------------------
class Chip(tk.Canvas):
    """圆角胶囊选择格：选中蓝底白字、未选中浅灰、悬停微亮。"""

    def __init__(self, master: tk.Misc, text: str, var: tk.StringVar, padx: int = 12) -> None:
        self._text, self._var, self._hover = text, var, False
        self._f = tkfont.Font(font=FONT_S)
        w = self._f.measure(text) + S(padx) * 2
        super().__init__(master, width=w, height=S(22), bg=SURFACE,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda _e: var.set(text))
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        var.trace_add("write", lambda *_a: self._safe_paint())
        self._safe_paint()

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._safe_paint()

    def _safe_paint(self) -> None:
        try:
            self._paint()
        except tk.TclError:
            pass  # 窗口销毁后 trace 仍可能触发

    def _paint(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2:
            w, h = int(self["width"]), int(self["height"])
        on = self._var.get() == self._text
        fill = ACCENT if on else ("#e2e8f1" if self._hover else SURFACE_ALT)
        round_rect(self, 0, 0, w, h, h / 2, fill=fill)
        self.create_text(w / 2, h / 2, text=self._text, font=self._f,
                         fill="#ffffff" if on else TEXT_MUTED)


# ---------------------------- 自绘圆角输入框 ----------------------------
class RoundedEntry(tk.Frame):
    """圆角描边输入框：无边框 Entry 内嵌于 Canvas 外框。

    聚焦描边变强调色；stretch=True 时随父容器拉伸（用于长路径输入）。
    """

    def __init__(self, master: tk.Misc, textvariable=None, width: int = 20,
                 show: str | None = None, stretch: bool = False, enabled: bool = True):
        super().__init__(master, bg=SURFACE)
        self._enabled = enabled
        self._focused = False
        self._entry = tk.Entry(self, textvariable=textvariable, width=width,
                               show=show, bd=0, highlightthickness=0,
                               bg=SURFACE, fg=TEXT, insertbackground=TEXT,
                               selectbackground=SELECT_BG, font=FONT,
                               disabledforeground=TEXT_FAINT)
        if not enabled:
            self._entry.configure(state="disabled")
        self._canvas = tk.Canvas(self, bg=SURFACE, highlightthickness=0, bd=0,
                                 height=S(34))
        if stretch:
            self._canvas.pack(fill="x")
        else:
            self._canvas.configure(width=self._entry.winfo_reqwidth() + S(22))
            self._canvas.pack()
        opts = dict(x=S(10), rely=0.5, anchor="w", height=self._entry.winfo_reqheight())
        if stretch:
            opts.update(relwidth=1.0, width=-S(20))
        self._entry.place(**opts)
        self._entry.lift(self._canvas)  # Entry 晚于画布创建前需手动抬到上层，否则被白底遮挡
        self._canvas.bind("<Button-1>", lambda _e: self._entry.focus_set())
        self._entry.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self._entry.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self._paint()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._entry.configure(state="normal" if enabled else "disabled")
        self._paint()

    def _set_focus(self, on: bool) -> None:
        self._focused = on
        self._paint()

    def _paint(self) -> None:
        c = self._canvas
        w = max(c.winfo_width(), int(c["width"]))
        h = max(c.winfo_height(), int(c["height"]))
        if self._enabled:
            border = ACCENT if self._focused else BORDER
        else:
            border = "#eceef2"
        c.delete("all")
        round_rect(c, 0.5, 0.5, w - 1, h - 1, S(8), fill=SURFACE, outline=border)


# ---------------------------- 主界面 ----------------------------
class App(ttk.Frame):
    def __init__(self, master: tk.Tk) -> None:
        super().__init__(master)
        self.pack(fill="both", expand=True)

        self.pdfs: list[Path] = []
        self.msg_q: "queue.Queue[tuple]" = queue.Queue()
        self._page_counts: dict[str, int | None] = {}  # iid -> 页数（None=统计失败）
        self.worker: threading.Thread | None = None
        self.stop_flag = threading.Event()
        self.last_summary = None
        self._current_base = 0.0
        self._current_span = 0.0
        self._log_empty = True
        self._pulse_job: str | None = None

        self._init_style()
        self._build()
        self._apply_settings(load_settings())
        self._bind_keys()
        self._poll_queue()

    def _bind_keys(self) -> None:
        self.master.bind("<Control-o>", lambda _e: self.add_files())
        self.master.bind("<Control-O>", lambda _e: self.add_files())
        self.master.bind("<Return>", self._on_return)

    def _on_return(self, _event) -> str:
        """回车开始转换；焦点在输入控件里时不抢（用户可能还在输入页码）。"""
        if isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
            return ""
        if self.pdfs and not (self.worker and self.worker.is_alive()):
            self.start()
        return "break"

    # ---------------- 样式表 ----------------
    def _init_style(self) -> None:
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        self.master.configure(bg=BG)
        st.configure(".", font=FONT, background=BG, foreground=TEXT)

        # 主按钮：实心蓝
        st.configure("Primary.TButton", background=ACCENT, foreground="#ffffff",
                     bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                     padding=(S(16), S(7)), font=FONT_B, relief="flat", borderwidth=0, cursor="hand2",
                     focusthickness=0)
        st.map("Primary.TButton",
               background=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               lightcolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               darkcolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               bordercolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               foreground=[("disabled", "#f0f4fb")])

        # 次级按钮：白底细边
        st.configure("TButton", background=SURFACE, foreground=TEXT,
                     bordercolor=BORDER_STRONG, lightcolor=SURFACE, darkcolor=SURFACE,
                     padding=(S(11), S(7)), font=FONT, relief="flat", borderwidth=0, cursor="hand2")
        st.map("TButton",
               background=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               lightcolor=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               darkcolor=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               bordercolor=[("focus", ACCENT), ("active", "#b9c1cd"), ("disabled", "#eceef2")],
               foreground=[("disabled", TEXT_FAINT)])

        # 小号主按钮（卡片内）
        st.configure("PrimarySmall.TButton", background=ACCENT, foreground="#ffffff",
                     bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                     padding=(S(11), S(5)), font=FONT_B, relief="flat", borderwidth=0, cursor="hand2")
        st.map("PrimarySmall.TButton",
               background=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               lightcolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               darkcolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               bordercolor=[("disabled", "#a9c2f0"), ("pressed", ACCENT_ACTIVE), ("active", ACCENT_HOVER)],
               foreground=[("disabled", "#f0f4fb")])

        # 文字按钮
        st.configure("Quiet.TButton", background=SURFACE, foreground=TEXT_MUTED,
                     bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE,
                     padding=(S(11), S(7)), font=FONT, relief="flat", borderwidth=0, cursor="hand2")
        st.map("Quiet.TButton",
               background=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               lightcolor=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               darkcolor=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               bordercolor=[("pressed", SURFACE_ALT), ("active", SURFACE_ALT), ("disabled", SURFACE)],
               foreground=[("active", ACCENT), ("disabled", "#c3c9d4")])

        # 文件列表
        st.configure("Files.Treeview", background=SURFACE, fieldbackground=SURFACE,
                     foreground=TEXT, rowheight=S(27), font=FONT,
                     borderwidth=0, relief="flat")
        st.configure("Files.Treeview.Heading", background=HEAD_BG, foreground=TEXT_MUTED,
                     font=FONT_S, relief="flat", padding=(S(8), S(5)))
        st.map("Files.Treeview",
               background=[("selected", SELECT_BG)],
               foreground=[("selected", TEXT)])
        st.map("Files.Treeview.Heading", background=[("active", SURFACE_ALT)])

        # 滚动条：细、无重边框
        st.configure("Vertical.TScrollbar", background="#cfd5de", troughcolor=HEAD_BG,
                     bordercolor=HEAD_BG, arrowcolor="#9aa3b0",
                     lightcolor=HEAD_BG, darkcolor=HEAD_BG,
                     relief="flat", arrowsize=S(9), width=S(9))
        st.map("Vertical.TScrollbar",
               background=[("active", "#b6bdca"), ("pressed", "#a7afbd")])
        # 去掉箭头，只留细滑块（滚轮可直接滚动）
        try:
            st.layout("Vertical.TScrollbar", [
                ("Vertical.Scrollbar.trough", {
                    "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                    "sticky": "ns",
                })
            ])
        except tk.TclError:
            pass

        # 日志区暗色滚动条：与深色面板融合
        st.configure("Log.Vertical.TScrollbar", background="#475569",
                     troughcolor=LOG_BG, bordercolor=LOG_BG,
                     lightcolor=LOG_BG, darkcolor=LOG_BG,
                     relief="flat", arrowsize=S(9), width=S(9))
        st.map("Log.Vertical.TScrollbar",
               background=[("active", "#64748b"), ("pressed", "#64748b")])
        try:
            st.layout("Log.Vertical.TScrollbar", [
                ("Vertical.Scrollbar.trough", {
                    "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                    "sticky": "ns",
                })
            ])
        except tk.TclError:
            pass

    # ---------------- 骨架 ----------------
    def _build(self) -> None:
        self._build_header()
        self.body = tk.Frame(self, bg=BG)
        self._place_body()
        self.bind("<Configure>", lambda _e: self._place_body())
        self._build_files(self.body)
        self._build_options(self.body)
        self._build_actions(self.body)
        self._build_log(self.body)

    def _place_body(self) -> None:
        """内容区限宽居中：超宽窗口下不至于控件散满整屏。

        高度取窗口可用高度，日志卡片作为唯一可伸缩项在内部吸收差值
        （与旧 pack 布局的压缩行为一致）。
        """
        top = S(65) + S(12)  # 横幅 + 分隔线 + 上边距
        w = max(S(680), min(self.winfo_width() - S(36), S(1150)))
        avail = max(S(200), self.winfo_height() - top - S(12))
        self.body.place(relx=0.5, anchor="n", y=top, width=w, height=avail)

    def _build_header(self) -> None:
        self.header = tk.Canvas(self, height=S(64), bg=ACCENT,
                                highlightthickness=0, bd=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", lambda _e: self._paint_header())
        self._paint_header()  # 首帧兜底，之后随 <Configure> 重绘

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

    def _paint_header(self) -> None:
        """蓝色系渐变横幅 + 装饰圆 + 白色文档 logo + 白底徽章。"""
        cv = self.header
        cv.delete("all")
        w = max(1, cv.winfo_width())
        h = S(64)
        c1, c2 = (74, 131, 240), (30, 80, 200)  # ACCENT → 深一档蓝（拉大跨度更可感知）
        bands = max(2, w // 3)
        for i in range(bands):
            t = i / (bands - 1)
            color = "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))
            x0, x1 = round(w * i / bands), round(w * (i + 1) / bands)
            cv.create_rectangle(x0, 0, x1 + 1, h, fill=color, outline=color)
        # 装饰圆：比所在位置的渐变亮半档，增加层次
        cv.create_oval(w - S(150), -S(80), w + S(60), S(130), fill="#6f9cf4", outline="")
        cv.create_oval(w - S(330), -S(100), w - S(90), S(140), fill="#5c8ef3", outline="")
        cv.create_oval(-S(60), h - S(50), S(120), h + S(80), fill="#5c8ef3", outline="")
        # 白色折角文档 logo
        draw_doc_glyph(cv, S(20), S(15), S(26), S(34),
                       fill="#ffffff", outline="", line_color=ACCENT, fold_color="#dbe7ff")
        # 标题 + 副题
        cv.create_text(S(58), S(31), text=APP_TITLE, font=FONT_H1,
                       fill="#ffffff", anchor="w")
        tw = tkfont.Font(font=FONT_H1).measure(APP_TITLE)
        cv.create_text(S(58) + tw + S(12), S(33), text="批量 · 逐页导出",
                       font=FONT_S, fill="#c7d9fe", anchor="w")
        # 白底胶囊徽章
        badge_font = tkfont.Font(font=FONT_S)
        text = "纯本地处理 · 文件不上传"
        bw = badge_font.measure(text) + S(48)
        bx = w - bw - S(20)
        round_rect(cv, bx, S(17), bx + bw, S(47), S(15), fill="#ffffff")
        cv.create_oval(bx + S(14), S(29), bx + S(20), S(35), fill=SUCCESS, outline="")
        cv.create_text(bx + S(26), S(32), text=text, font=badge_font,
                       fill="#15803d", anchor="w")

    def _card(self, parent: tk.Misc) -> tk.Frame:
        return tk.Frame(parent, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)

    def _card_head(self, card: tk.Frame, index: str, title: str) -> tk.Frame:
        bar = tk.Frame(card, bg=SURFACE)
        bar.pack(fill="x", padx=S(16), pady=(S(11), S(7)))
        tk.Label(bar, text=index, bg=ACCENT_SOFT, fg=ACCENT, font=FONT_B,
                 padx=S(7), pady=S(1)).pack(side="left")
        tk.Label(bar, text=title, bg=SURFACE, fg=TEXT, font=FONT_CARD).pack(side="left", padx=(S(6), 0))
        return bar

    def _row(self, card: tk.Frame, label: str) -> tk.Frame:
        """固定宽度标签 + 自适应内容，保证多行对齐。"""
        row = tk.Frame(card, bg=SURFACE)
        row.pack(fill="x", padx=S(16), pady=S(4))
        tk.Label(row, text=label, bg=SURFACE, fg=TEXT_MUTED, font=FONT,
                 width=LABEL_W, anchor="w").pack(side="left")
        return row

    # ---------------- ① 文件 ----------------
    def _build_files(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.pack(fill="x")

        bar = self._card_head(card, "①", "选择 PDF")
        self.count_lbl = tk.Label(bar, text="尚未添加文件", bg=SURFACE, fg=TEXT_FAINT, font=FONT_S)
        self.count_lbl.pack(side="left", padx=(S(8), 0))

        for text, cmd, style, font, pady in (
                ("＋ 添加 PDF", self.add_files, "primary", FONT_B, 5),
                ("＋ 添加文件夹", self.add_folder, "secondary", FONT, 7),
                ("− 移除", self.remove_selected, "secondary", FONT, 7),
                ("× 清空", self.clear_files, "quiet", FONT, 7)):
            CanvasButton(bar, text, command=cmd, style=style, font=font,
                         pady=pady).pack(side="right", padx=(S(6), 0))

        wrap = tk.Frame(card, bg=SURFACE)
        wrap.pack(fill="x", padx=S(16), pady=(0, S(13)))
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(wrap, columns=("name", "dir", "pages", "status", "path"),
                                 displaycolumns=("name", "dir", "pages", "status"),
                                 show="headings", height=4, style="Files.Treeview",
                                 selectmode="extended")
        self.tree.heading("name", text="文件名", anchor="w")
        self.tree.heading("dir", text="所在目录", anchor="w")
        self.tree.heading("pages", text="页数", anchor="center")
        self.tree.heading("status", text="状态", anchor="center")
        self.tree.column("name", width=S(300), minwidth=S(160), stretch=False, anchor="w")
        self.tree.column("dir", width=S(330), minwidth=S(120), stretch=True, anchor="w")
        self.tree.column("pages", width=S(56), minwidth=S(40), stretch=False, anchor="center")
        self.tree.column("status", width=S(110), minwidth=S(72), stretch=False, anchor="center")
        self.tree.column("path", width=0, stretch=False)
        self.tree.tag_configure("odd", background=ZEBRA)

        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.files_sb = sb
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Delete>", lambda _e: self.remove_selected())
        self.tree.bind("<Double-Button-1>", lambda _e: self.preview_selected())

        self.ctx_menu = tk.Menu(self, tearoff=0)
        self.ctx_menu.add_command(label="预览首页", command=self.preview_selected)
        self.ctx_menu.add_command(label="打开所在目录", command=self._open_selected_dir)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="移除所选", command=self.remove_selected)
        self.tree.bind("<Button-3>", self._show_ctx_menu)

        self.empty_state = tk.Canvas(wrap, width=S(380), height=S(135), bg=SURFACE,
                                     highlightthickness=0, bd=0)
        self.empty_state.create_oval(S(140), S(-14), S(240), S(86),
                                     fill="#edf2fc", outline="")
        draw_doc_glyph(self.empty_state, S(164), S(6), S(52), S(62),
                       fill=SURFACE_ALT, outline=BORDER_STRONG, line_color="#c9d0da",
                       fold_color="#e8edf4")
        self.empty_state.create_text(S(190), S(90), text="还没有选择文件",
                                     font=FONT_B, fill=TEXT_MUTED)
        self.empty_state.create_text(S(190), S(114), text="点击右上角「＋ 添加 PDF」或「添加文件夹」",
                                     font=FONT_S, fill=TEXT_FAINT)
        # 空状态与列表二选一显示（grid 切换），避免浮层盖住表头
        self._update_count()

    # ---------------- ② 输出设置 ----------------
    def _build_options(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.pack(fill="x", pady=(S(13), 0))
        self._card_head(card, "②", "输出设置")

        # 格式 + 质量（分段选择器，与分辨率同款）
        r = self._row(card, "格式")
        self.fmt_var = tk.StringVar(value="PNG")
        for f in ("PNG", "JPG", "WEBP"):
            self._chip(r, f, self.fmt_var)
        self.fmt_var.trace_add("write", lambda *_a: self._sync_quality_state())

        tk.Label(r, text="质量", bg=SURFACE, fg=TEXT_MUTED, font=FONT).pack(side="left", padx=(S(24), S(8)))
        self.quality_var = tk.DoubleVar(value=90)
        self.quality_var.trace_add("write", lambda *_a: self._on_quality())
        self.quality_scale = Slider(r, self.quality_var, 40, 100, width=140,
                                    command=lambda _v: self._on_quality())
        self.quality_scale.pack(side="left")
        self.quality_lbl = tk.Label(r, text="90", bg=SURFACE, fg=TEXT, font=FONT, width=3)
        self.quality_lbl.pack(side="left", padx=(S(4), 0))
        self.quality_hint = tk.Label(r, text="(仅 JPG / WEBP)", bg=SURFACE, fg="#c3c9d4", font=FONT_S)
        self.quality_hint.pack(side="left", padx=(S(8), 0))

        # 分辨率：输入框 + 分段选择器
        r = self._row(card, "分辨率")
        self.dpi_var = tk.StringVar(value="150")
        RoundedEntry(r, textvariable=self.dpi_var, width=6).pack(side="left")
        tk.Label(r, text="DPI", bg=SURFACE, fg=TEXT_FAINT, font=FONT_S).pack(side="left", padx=(S(6), S(14)))
        for dpi in DPI_PRESETS:
            self._chip(r, str(dpi), self.dpi_var)

        # 最长边限制
        r = self._row(card, "尺寸上限")
        self.max_edge_var = tk.StringVar(value="0")
        RoundedEntry(r, textvariable=self.max_edge_var, width=6).pack(side="left")
        tk.Label(r, text="px", bg=SURFACE, fg=TEXT_FAINT, font=FONT_S).pack(side="left", padx=(S(6), S(14)))
        tk.Label(r, text="图片最长边像素上限，0 = 不限（如 2000，方便网络传输）", bg=SURFACE,
                 fg=TEXT_FAINT, font=FONT_S).pack(side="left")

        # 页码范围
        r = self._row(card, "页码")
        self.pages_var = tk.StringVar(value="")
        RoundedEntry(r, textvariable=self.pages_var, width=20).pack(side="left")
        tk.Label(r, text="留空 = 全部页；例 1-3,5,8-", bg=SURFACE, fg=TEXT_FAINT,
                 font=FONT_S).pack(side="left", padx=(S(10), 0))

        # 打开密码（仅加密 PDF 需要；刻意不持久化）
        r = self._row(card, "密码")
        self.password_var = tk.StringVar(value="")
        RoundedEntry(r, textvariable=self.password_var, show="•", width=16).pack(side="left")
        tk.Label(r, text="加密 PDF 的打开密码，无密码留空", bg=SURFACE, fg=TEXT_FAINT,
                 font=FONT_S).pack(side="left", padx=(S(10), 0))

        # 保存目录
        r = self._row(card, "保存到")
        self.outdir_var = tk.StringVar(value="")
        self.outdir_entry = RoundedEntry(r, textvariable=self.outdir_var, stretch=True)
        self.outdir_entry.pack(side="left", fill="x", expand=True, padx=(0, S(6)))
        self.browse_btn = CanvasButton(r, "浏览…", command=self.pick_outdir)
        self.browse_btn.pack(side="left")

        # 复选项
        r = tk.Frame(card, bg=SURFACE)
        r.pack(fill="x", padx=S(16), pady=(S(6), S(2)))
        self.same_dir_var = tk.BooleanVar(value=True)
        self._check(r, "每个 PDF 输出到其同级的同名文件夹（勾选时忽略上面的保存目录）",
                    self.same_dir_var, self._sync_outdir_state)

        r = tk.Frame(card, bg=SURFACE)
        r.pack(fill="x", padx=S(16), pady=(0, S(12)))
        self.overwrite_var = tk.BooleanVar(value=True)
        self._check(r, "覆盖同名图片", self.overwrite_var)
        self.recursive_var = tk.BooleanVar(value=False)
        self._check(r, "添加文件夹时递归子目录", self.recursive_var, padx=S(20))

        r = tk.Frame(card, bg=SURFACE)
        r.pack(fill="x", padx=S(16), pady=(0, S(12)))
        self.gray_var = tk.BooleanVar(value=False)
        self._check(r, "灰度输出（扫描件更省体积）", self.gray_var)
        self.shrink_var = tk.BooleanVar(value=False)
        self._check(r, "超大页自动降分辨率（A0 图纸等）", self.shrink_var, padx=S(20))

        r = tk.Frame(card, bg=SURFACE)
        r.pack(fill="x", padx=S(16), pady=(0, S(12)))
        self.skip_var = tk.BooleanVar(value=False)
        self._check(r, "跳过已存在的图片（断点续转，源 PDF 更新过则全部重转）", self.skip_var)

        self._sync_quality_state()
        self._sync_outdir_state()

    def _check(self, parent: tk.Frame, text: str, var: tk.BooleanVar,
               cmd=None, padx: int = 0) -> ModernCheck:
        cb = ModernCheck(parent, text, var, command=cmd)
        cb.pack(side="left", padx=(padx, 0))
        return cb

    # ---------------- ③ 操作区 ----------------
    def _build_actions(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.pack(fill="x", pady=(S(13), 0))

        row = tk.Frame(card, bg=SURFACE)
        row.pack(fill="x", padx=S(16), pady=(S(11), S(9)))
        self.run_btn = CanvasButton(row, "▶ 开始转换", command=self.start,
                                    style="primary", font=FONT_B, padx=16, pady=7)
        self.run_btn.pack(side="left")
        self.stop_btn = CanvasButton(row, "■ 停止", command=self.stop)
        self.stop_btn.pack(side="left", padx=S(8))
        self.stop_btn.set_enabled(False)
        CanvasButton(row, "↗ 打开输出目录", command=self.open_outdir,
                     style="quiet").pack(side="left", padx=(S(2), 0))
        self.autoopen_var = tk.BooleanVar(value=False)
        self._check(row, "完成后自动打开", self.autoopen_var, padx=S(8))

        state_box = tk.Frame(row, bg=SURFACE)
        state_box.pack(side="right")
        self.status_lbl = tk.Label(state_box, text="就绪", bg=SURFACE, fg=TEXT_MUTED, font=FONT)
        self.status_lbl.pack(side="right")
        self.status_dot = tk.Label(state_box, text="●", bg=SURFACE, fg="#c7ccd6", font=(BASE, 7))
        self.status_dot.pack(side="right", padx=(0, S(5)))

        pwrap = tk.Frame(card, bg=SURFACE)
        pwrap.pack(fill="x", padx=S(16), pady=(0, S(12)))
        self.progress = ProgressBar(pwrap, height=8)
        self.progress.pack(side="left", fill="x", expand=True)
        self.pct_lbl = tk.Label(pwrap, text="", bg=SURFACE, fg=TEXT_MUTED,
                                font=FONT_S, width=5, anchor="e")
        self.pct_lbl.pack(side="right", padx=(S(8), 0))

    # ---------------- ④ 日志 ----------------
    def _build_log(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.pack(fill="both", expand=True, pady=(S(13), 0))

        bar = self._card_head(card, "③", "运行日志")
        CanvasButton(bar, "↓ 导出报告", command=self.export_report).pack(side="right")
        CanvasButton(bar, "≡ 历史", command=self.show_history).pack(side="right", padx=(S(4), 0))
        CanvasButton(bar, "× 清空", command=self._clear_log,
                     style="quiet").pack(side="right", padx=(S(4), 0))

        wrap = tk.Frame(card, bg=SURFACE)
        wrap.pack(fill="both", expand=True, padx=S(16), pady=(0, S(13)))
        # 圆角深色日志面板：Canvas 画底，Text 内缩嵌入，右侧暗色滚动条
        holder = tk.Canvas(wrap, bg=SURFACE, highlightthickness=0, bd=0)
        holder.pack(fill="both", expand=True)
        self.log = tk.Text(holder, height=5, font=FONT_MONO, bg=LOG_BG, fg=LOG_FG,
                           insertbackground=LOG_FG, relief="flat", wrap="word",
                           padx=S(10), pady=S(8), spacing1=S(1), spacing3=S(2),
                           selectbackground="#334155", highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=self.log.yview,
                           style="Log.Vertical.TScrollbar")
        self.log.configure(yscrollcommand=sb.set)
        self.log.place(x=S(10), y=S(10), relwidth=1.0, width=-S(30),
                       relheight=1.0, height=-S(20))
        sb.place(relx=1.0, x=-S(16), y=S(10), relheight=1.0, height=-S(20), anchor="ne")
        holder.bind("<Configure>", lambda _e: self._paint_log_holder(holder))
        self._paint_log_holder(holder)
        for tag, color in (("ok", "#4ade80"), ("err", "#f87171"),
                           ("dim", "#7c8aa0"), ("hi", "#7fb3ff")):
            self.log.tag_config(tag, foreground=color)
        self.log.configure(state="normal")
        self.log.insert("end", "转换过程与结果会显示在这里…", "dim")
        self.log.configure(state="disabled")
        self._log_empty = True

    # ---------------- 状态联动 ----------------
    def _set_progress(self, pct: float, color: str | None = None) -> None:
        self.progress.set(pct, color)
        self.pct_lbl.config(text=f"{pct:.0f}%" if pct > 0 else "")

    @staticmethod
    def _paint_log_holder(cv: tk.Canvas) -> None:
        """绘制圆角深色日志底板。"""
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w > 2 and h > 2:
            round_rect(cv, 0, 0, w, h, S(8), fill=LOG_BG)

    def _pulse_dot(self) -> None:
        """运行中状态点呼吸闪烁；窗口销毁时自动停止。"""
        self._pulse_on = not getattr(self, "_pulse_on", False)
        try:
            if self.winfo_exists():
                self.status_dot.config(fg=ACCENT if self._pulse_on else "#a9c2f0")
                self._pulse_job = self.after(600, self._pulse_dot)
        except tk.TclError:
            pass

    def _on_quality(self, _value=None) -> None:
        self.quality_lbl.config(text=str(int(float(self.quality_var.get()))))

    def _sync_quality_state(self) -> None:
        jpg_like = self.fmt_var.get().upper() in ("JPG", "WEBP")
        self.quality_scale.set_enabled(jpg_like)
        self.quality_lbl.config(fg=TEXT if jpg_like else "#c3c9d4")
        self.quality_hint.config(fg=TEXT_FAINT if jpg_like else "#c3c9d4")

    def _sync_outdir_state(self) -> None:
        state = "disabled" if self.same_dir_var.get() else "normal"
        self.outdir_entry.set_enabled(state == "normal")
        self.browse_btn.set_enabled(state == "normal")

    def _chip(self, parent: tk.Misc, text: str, var: tk.StringVar) -> None:
        Chip(parent, text, var).pack(side="left", padx=(S(4), 0))

    # ---------------- 文件操作 ----------------
    def add_files(self) -> None:
        files = filedialog.askopenfilenames(title="选择 PDF 文件", filetypes=[("PDF 文件", "*.pdf")])
        if files:
            self.add_paths(files)

    def add_folder(self) -> None:
        folder = filedialog.askdirectory(title="选择包含 PDF 的文件夹")
        if folder:
            self.add_paths([folder])

    def add_paths(self, paths) -> None:
        pdfs = collect_pdfs(paths, recursive=bool(self.recursive_var.get()))
        if not pdfs:
            messagebox.showinfo(APP_TITLE, "没有找到 PDF 文件")
            return
        added = self._insert_pdfs(pdfs)
        if added:
            self._log(f"添加 {added} 个 PDF 文件", "dim")

    def _insert_pdfs(self, paths: list[Path]) -> int:
        """去重后插入文件列表，返回实际新增数；新增文件触发后台页数扫描。"""
        existing = {str(p.resolve()).lower() for p in self.pdfs}
        new_paths: list[Path] = []
        for p in paths:
            try:
                if not p.is_file():
                    continue
                key = str(p.resolve()).lower()
            except OSError:
                continue
            if key in existing:
                continue
            existing.add(key)
            new_paths.append(p)
        for p in new_paths:
            self.pdfs.append(p)
            self.tree.insert("", "end", iid=str(p),
                             values=(p.name, str(p.parent), "…", "—", str(p)),
                             tags=("odd",) if len(self.pdfs) % 2 == 1 else ())
        if new_paths:
            self._update_count()
            threading.Thread(target=self._scan_page_counts, args=(new_paths,),
                             daemon=True).start()
        return len(new_paths)

    def _restore_files(self, paths: list[Path]) -> None:
        """恢复上次会话的文件列表；已不存在的文件自动跳过。"""
        added = self._insert_pdfs(paths)
        if added:
            dropped = len(paths) - added
            self._log(f"已恢复上次会话的 {added} 个 PDF"
                      + (f"（另有 {dropped} 个文件已失效，跳过）" if dropped else ""), "dim")

    def _scan_page_counts(self, paths: list[Path]) -> None:
        """后台统计页数，结果经消息队列回主线程刷新列表。"""
        for p in paths:
            self.msg_q.put(("count", (p, pdf_page_count(p))))

    # ---------------- 预览 / 右键菜单 ----------------
    def _show_ctx_menu(self, event) -> None:
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        try:
            self.ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx_menu.grab_release()

    def _open_selected_dir(self) -> None:
        sel = self.tree.selection()
        if sel:
            open_folder(Path(self.tree.set(sel[0], "path")).parent)

    def preview_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        pdf = Path(self.tree.set(sel[0], "path"))
        total = pdf_page_count(pdf)
        if not total:
            messagebox.showinfo(APP_TITLE, "无法生成预览（加密或文件不可读）")
            return
        win = tk.Toplevel(self)
        win.title(f"预览 · {pdf.name}")
        win.configure(bg=SURFACE)
        win.resizable(False, False)

        head = tk.Frame(win, bg=SURFACE)
        head.pack(fill="x", padx=S(16), pady=S(10))
        tk.Label(head, text=pdf.name, bg=SURFACE, fg=TEXT, font=FONT_B).pack(side="left")
        tk.Label(head, text=f"共 {total} 页", bg=SURFACE, fg=TEXT_MUTED,
                 font=FONT).pack(side="left", padx=(S(8), 0))

        holder = tk.Frame(win, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        holder.pack(padx=S(16))
        img_lbl = tk.Label(holder, bg=SURFACE)
        img_lbl.pack(padx=S(12), pady=S(12))

        state = {"page": 0, "img": None}

        def show(page: int) -> None:
            page = max(0, min(total - 1, page))
            data = pdf_preview_png(pdf, page)
            if not data:
                return
            state["page"] = page
            img = tk.PhotoImage(data=data)
            state["img"] = img  # 防止被 GC
            img_lbl.config(image=img)
            page_lbl.config(text=f"第 {page + 1} / {total} 页")
            prev_btn.set_enabled(page > 0)
            next_btn.set_enabled(page < total - 1)

        nav = tk.Frame(win, bg=SURFACE)
        nav.pack(fill="x", padx=S(16), pady=S(10))
        page_lbl = tk.Label(nav, text="", bg=SURFACE, fg=TEXT, font=FONT_B)
        page_lbl.pack(side="left", expand=True)
        next_btn = CanvasButton(nav, "下一页 ›", command=lambda: show(state["page"] + 1))
        next_btn.pack(side="right")
        prev_btn = CanvasButton(nav, "‹ 上一页", command=lambda: show(state["page"] - 1))
        prev_btn.pack(side="right", padx=(0, S(8)))
        CanvasButton(win, "↗ 打开所在目录", command=lambda: open_folder(pdf.parent)
                     ).pack(anchor="e", padx=S(16), pady=(0, S(12)))

        show(0)
        win.bind("<Left>", lambda _e: show(state["page"] - 1))
        win.bind("<Right>", lambda _e: show(state["page"] + 1))
        win.focus_set()

    def _set_cell(self, iid: str, column: str, text: str) -> None:
        try:
            self.tree.set(iid, column, text)
        except tk.TclError:
            pass  # 转换期间该行可能已被移除

    def _set_status(self, iid: str, text: str) -> None:
        self._set_cell(iid, "status", text)

    def remove_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        for iid in sel:
            self.tree.delete(iid)
            self._page_counts.pop(iid, None)
        self._sync_from_tree()
        self._update_count()

    def clear_files(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.pdfs.clear()
        self._page_counts.clear()
        self._update_count()

    def _sync_from_tree(self) -> None:
        self.pdfs = [Path(self.tree.set(iid, "path")) for iid in self.tree.get_children()]

    def _update_count(self) -> None:
        n = len(self.pdfs)
        if not n:
            self.count_lbl.config(text="尚未添加文件")
        else:
            text = f"共 {n} 个文件"
            if len(self._page_counts) >= n:
                known = [v for v in self._page_counts.values() if v]
                if known:
                    text += f" / {sum(known)} 页"
            self.count_lbl.config(text=text)
        if n:
            self.empty_state.grid_remove()
            self.tree.grid()
            self.files_sb.grid()
        else:
            self.tree.grid_remove()
            self.files_sb.grid_remove()
            self.empty_state.grid(row=0, column=0, columnspan=2)

    def pick_outdir(self) -> None:
        folder = filedialog.askdirectory(title="选择保存目录")
        if folder:
            self.outdir_var.set(folder)
            self.same_dir_var.set(False)
            self._sync_outdir_state()

    # ---------------- 参数校验 ----------------
    def _build_opts(self) -> ConvertOptions | None:
        try:
            dpi = int(self.dpi_var.get().strip())
        except ValueError:
            messagebox.showwarning(APP_TITLE, "分辨率必须是数字")
            return None
        if not DPI_MIN <= dpi <= DPI_MAX:
            messagebox.showwarning(APP_TITLE, f"分辨率需在 {DPI_MIN}-{DPI_MAX} 之间")
            return None

        try:
            max_edge = int(self.max_edge_var.get().strip() or "0")
        except ValueError:
            messagebox.showwarning(APP_TITLE, "最长边上限必须是数字（0 表示不限制）")
            return None
        if max_edge < 0:
            messagebox.showwarning(APP_TITLE, "最长边上限不能为负数（0 表示不限制）")
            return None

        raw = self.pages_var.get().strip()
        if raw and not all(ch in "0123456789-,，;； " for ch in raw):
            messagebox.showwarning(APP_TITLE, "页码范围格式不对，示例：1-3,5,8-")
            return None

        out_dir = None
        if not self.same_dir_var.get():
            text = self.outdir_var.get().strip()
            if not text:
                messagebox.showwarning(APP_TITLE, "请选择保存目录，或勾选“输出到 PDF 同级文件夹”")
                return None
            out_dir = Path(text)
            if not out_dir.exists():
                if not messagebox.askyesno(APP_TITLE, f"目录不存在，是否创建？\n{out_dir}"):
                    return None
                try:
                    out_dir.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    messagebox.showerror(APP_TITLE, f"无法创建目录：{exc}")
                    return None

        return ConvertOptions(
            fmt=self.fmt_var.get().lower(),
            dpi=dpi,
            quality=int(float(self.quality_var.get())),
            out_dir=out_dir,
            overwrite=self.overwrite_var.get(),
            pages=raw,
            password=self.password_var.get(),
            gray=self.gray_var.get(),
            shrink_oversize=self.shrink_var.get(),
            skip_existing=self.skip_var.get(),
            max_edge=max_edge,
        )

    # ---------------- 设置记忆 ----------------
    def collect_settings(self) -> dict:
        try:
            quality = int(float(self.quality_var.get()))
        except (TypeError, ValueError):
            quality = 90
        data = {
            "fmt": self.fmt_var.get(),
            "dpi": self.dpi_var.get().strip(),
            "max_edge": self.max_edge_var.get().strip(),
            "quality": quality,
            "outdir": self.outdir_var.get(),
            "same_dir": bool(self.same_dir_var.get()),
            "overwrite": bool(self.overwrite_var.get()),
            "recursive": bool(self.recursive_var.get()),
            "gray": bool(self.gray_var.get()),
            "shrink_oversize": bool(self.shrink_var.get()),
            "skip_existing": bool(self.skip_var.get()),
            "autoopen": bool(self.autoopen_var.get()),
            "files": [str(p) for p in self.pdfs],
        }
        try:
            m = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", self.master.winfo_geometry())
            if m:
                data["win"] = [int(m.group(3)), int(m.group(4)),
                               int(m.group(1)), int(m.group(2))]
        except tk.TclError:
            pass
        return data

    def save_prefs(self) -> None:
        save_settings(self.collect_settings())

    def _apply_settings(self, data: dict) -> None:
        """启动时恢复上次设置；单项不合法就保持默认，互不影响。"""
        if not isinstance(data, dict):
            return
        fmt = str(data.get("fmt", "")).upper()
        if fmt in ("PNG", "JPG", "WEBP"):
            self.fmt_var.set(fmt)
        try:
            dpi = int(str(data.get("dpi", "")).strip())
            if DPI_MIN <= dpi <= DPI_MAX:
                self.dpi_var.set(str(dpi))
        except ValueError:
            pass
        try:
            me = int(str(data.get("max_edge", "0")).strip() or "0")
            if me >= 0:
                self.max_edge_var.set(str(me))
        except ValueError:
            pass
        try:
            q = int(float(data.get("quality", 90)))
            if 40 <= q <= 100:
                self.quality_var.set(q)
        except (TypeError, ValueError):
            pass
        self.outdir_var.set(str(data.get("outdir", "")))
        for key, var in (("same_dir", self.same_dir_var),
                         ("overwrite", self.overwrite_var),
                         ("recursive", self.recursive_var),
                         ("gray", self.gray_var),
                         ("shrink_oversize", self.shrink_var),
                         ("skip_existing", self.skip_var),
                         ("autoopen", self.autoopen_var)):
            if key in data:
                var.set(bool(data[key]))
        files = data.get("files")
        if isinstance(files, list):
            self._restore_files([Path(s) for s in files if isinstance(s, str) and s.strip()])
        self._sync_quality_state()
        self._sync_outdir_state()

    # ---------------- 启动 / 停止 ----------------
    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        if not self.pdfs:
            messagebox.showinfo(APP_TITLE, "请先添加 PDF 文件")
            return
        opts = self._build_opts()
        if opts is None:
            return

        self.stop_flag.clear()
        self.last_summary = None
        self._set_progress(0, ACCENT)
        self._pulse_on = False
        self._pulse_job = self.after(600, self._pulse_dot)
        for iid in self.tree.get_children():
            self._set_status(iid, "—")
        self.run_btn.set_enabled(False)
        self.stop_btn.set_enabled(True)
        self.status_dot.config(fg=ACCENT)
        self._log(f"开始：{len(self.pdfs)} 个文件 → {opts.normalized_fmt().upper()} @ "
                  f"{opts.normalized_dpi()} DPI", "hi")

        pdfs = list(self.pdfs)
        self.worker = threading.Thread(target=self._run_worker, args=(pdfs, opts), daemon=True)
        self.worker.start()

    def _run_worker(self, pdfs: list[Path], opts: ConvertOptions) -> None:
        try:
            summary = convert_many(
                pdfs, opts,
                on_file_start=lambda p, i, t: self.msg_q.put(("file_start", (p, i, t))),
                on_page=lambda p, d, s: self.msg_q.put(("page", (p, d, s))),
                on_file_done=lambda r: self.msg_q.put(("file_done", r)),
                should_stop=self.stop_flag.is_set,
            )
            self.msg_q.put(("done", summary))
        except Exception as exc:
            self.msg_q.put(("fatal", str(exc)))

    def stop(self) -> None:
        if self.worker and self.worker.is_alive():
            self.stop_flag.set()
            self.stop_btn.set_enabled(False)
            self._log("已请求停止：当前页完成后中断…", "err")

    # ---------------- 消息队列 ----------------
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.msg_q.get_nowait()
                if kind == "file_start":
                    pdf, idx, total = payload
                    name = pdf.name if len(pdf.name) <= 26 else pdf.name[:24] + "…"
                    self.status_lbl.config(text=f"[{idx}/{total}] {name}", fg=TEXT_MUTED)
                    self._set_status(str(pdf), "转换中…")
                    self._current_base = (idx - 1) / total * 100
                    self._current_span = 100 / total
                    self._set_progress(self._current_base)
                elif kind == "page":
                    _pdf, done, pages = payload
                    if pages:
                        self._set_progress(self._current_base + self._current_span * done / pages)
                        self._set_status(str(_pdf), f"转换中 {min(done + 1, pages)}/{pages}")
                elif kind == "count":
                    pdf, n = payload
                    self._set_cell(str(pdf), "pages", str(n) if n else "—")
                    self._page_counts[str(pdf)] = n
                    self._update_count()
                elif kind == "file_done":
                    self._on_file_done(payload)
                elif kind == "done":
                    self._on_all_done(payload)
                elif kind == "fatal":
                    self._log(f"致命错误：{payload}", "err")
                    self._finish_ui()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            if self.winfo_exists():
                self.after(80, self._poll_queue)
        except tk.TclError:
            pass

    def _on_file_done(self, res: FileResult) -> None:
        if res.interrupted:
            self._set_status(str(res.pdf), f"■ 中断 {res.ok_pages} 页")
            self._log(f"[STOP] {res.pdf.name} — 已中断，完成 {res.ok_pages} 页", "err")
        elif res.success:
            self._set_status(str(res.pdf), f"✓ {res.ok_pages + res.skipped_pages} 页")
            notes = ""
            if res.skipped_pages:
                notes += f"（跳过已存在 {res.skipped_pages} 页"
                notes += f"、降分辨率 {res.shrunk_pages} 页）" if res.shrunk_pages else "）"
            elif res.shrunk_pages:
                notes += f"（降分辨率 {res.shrunk_pages} 页）"
            self._log(f"[OK]   {res.pdf.name} — {res.ok_pages} 页 → {res.out_dir}{notes}", "ok")
        else:
            self._set_status(str(res.pdf), "✗ 失败")
            detail = res.error or f"{res.failed_pages} 页失败"
            extra = f"（已成功 {res.ok_pages} 页）" if res.ok_pages else ""
            self._log(f"[FAIL] {res.pdf.name} — {detail}{extra}", "err")

    def _on_all_done(self, summary) -> None:
        self.last_summary = summary
        ok = summary.files_failed == 0
        self._set_progress(100, SUCCESS if ok else DANGER)
        self.status_dot.config(fg=SUCCESS if ok else DANGER)
        self._finish_ui()

        stopped = "（已手动停止）" if self.stop_flag.is_set() else ""
        head = "转换完成" if ok else "转换完成 · 有失败项"
        line = (f"{head}{stopped}：成功 {summary.files_ok} 个文件 / {summary.pages_ok} 页，"
                f"失败 {summary.files_failed} 个文件 / {summary.pages_failed} 页，"
                f"耗时 {summary.elapsed:.1f}s")
        self._log("─" * 52, "dim")
        self._log(line, "ok" if ok else "err")
        self.status_lbl.config(text="完成", fg=TEXT_MUTED)
        first_ok = next((r for r in summary.results if r.success), None)
        append_history({
            "t": time.strftime("%Y-%m-%d %H:%M:%S"),
            "files": len(summary.results),
            "ok": summary.files_ok,
            "fail": summary.files_failed,
            "pages": summary.pages_ok,
            "out": str(first_ok.out_dir) if first_ok else "",
            "src": [str(r.pdf) for r in summary.results],
            "mb": round(summary.output_bytes / 1048576, 2),
        })
        if self.autoopen_var.get():
            ok_res = next((r for r in summary.results if r.success), None)
            if ok_res:
                open_folder(ok_res.out_dir)
        messagebox.showinfo(head,
                            f"成功：{summary.files_ok} 个文件（{summary.pages_ok} 页）\n"
                            f"失败：{summary.files_failed} 个文件（{summary.pages_failed} 页）\n"
                            f"输出：{summary.output_bytes / 1048576:.1f} MB\n"
                            f"耗时：{summary.elapsed:.1f} 秒{stopped}")

    def _finish_ui(self) -> None:
        self.run_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        try:
            if self._pulse_job:
                self.after_cancel(self._pulse_job)
        except (tk.TclError, AttributeError, RuntimeError):
            pass  # 窗口已关闭或任务尚未启动

    # ---------------- 日志 / 报告 ----------------
    def _log(self, text: str, tag: str = "") -> None:
        self.log.configure(state="normal")
        if self._log_empty:
            self.log.delete("1.0", "end")
            self._log_empty = False
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", "转换过程与结果会显示在这里…", "dim")
        self.log.configure(state="disabled")
        self._log_empty = True

    def show_history(self) -> None:
        entries = read_history(limit=20)
        win = tk.Toplevel(self)
        win.title("转换历史")
        win.configure(bg=SURFACE)
        bar = tk.Frame(win, bg=SURFACE)
        bar.pack(fill="x", padx=S(16), pady=(S(12), S(8)))
        tk.Label(bar, text=f"最近 {len(entries)} 次转换", bg=SURFACE, fg=TEXT,
                 font=FONT_CARD).pack(side="left")
        CanvasButton(bar, "× 清空历史", command=lambda: self._clear_history(win),
                     style="quiet").pack(side="right")
        tk.Frame(win, bg=BORDER, height=1).pack(fill="x", padx=S(16))
        if not entries:
            tk.Label(win, text="还没有转换记录", bg=SURFACE, fg=TEXT_FAINT,
                     font=FONT).pack(padx=S(16), pady=S(24))
            return
        listw = tk.Frame(win, bg=SURFACE)
        listw.pack(fill="both", expand=True, padx=S(16), pady=(S(6), S(12)))
        for e in reversed(entries):
            row = tk.Frame(listw, bg=SURFACE)
            row.pack(fill="x", pady=S(2))
            out = str(e.get("out", ""))
            tk.Label(row, text=f"{e.get('t', '?')} · 成功 {e.get('ok', 0)}"
                               f" / 失败 {e.get('fail', 0)}（{e.get('pages', 0)} 页）",
                     bg=SURFACE, fg=TEXT if not e.get("fail") else DANGER,
                     font=FONT).pack(side="left")
            shown = out if len(out) <= 46 else out[:44] + "…"
            tk.Label(row, text=shown, bg=SURFACE, fg=TEXT_FAINT,
                     font=FONT_S).pack(side="left", padx=(S(8), 0))
            src = e.get("src")
            if isinstance(src, list) and src:
                CanvasButton(row, "重新添加", style="quiet",
                             command=lambda s=[str(x) for x in src]:
                             self._rerun_history(s)).pack(side="right")
            if out and Path(out).is_dir():
                CanvasButton(row, "打开", style="quiet",
                             command=lambda o=out: open_folder(o)).pack(side="right")

    def _rerun_history(self, srcs: list[str]) -> None:
        added = self._insert_pdfs([Path(s) for s in srcs])
        if added:
            self._log(f"从历史记录重新添加 {added} 个 PDF", "dim")
        else:
            self._log("没有可重新添加的文件（已失效或已在列表中）", "dim")

    def _clear_history(self, win: tk.Toplevel) -> None:
        if not messagebox.askyesno(APP_TITLE, "清空全部转换历史记录？"):
            return
        clear_history()
        win.destroy()
        self._log("转换历史已清空", "dim")

    def export_report(self) -> None:
        if not self.last_summary:
            messagebox.showinfo(APP_TITLE, "还没有可导出的转换记录")
            return
        default = f"转换报告_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(title="导出报告", defaultextension=".txt",
                                            initialfile=default, filetypes=[("文本文件", "*.txt")])
        if not path:
            return
        write_report(self.last_summary, path)
        self._log(f"报告已保存：{path}", "dim")

    def open_outdir(self) -> None:
        target: Path | None = None
        if self.last_summary and self.last_summary.results:
            target = self.last_summary.results[0].out_dir
        elif not self.same_dir_var.get() and self.outdir_var.get().strip():
            target = Path(self.outdir_var.get().strip())
        elif self.pdfs:
            target = self.pdfs[0].parent
        if target and open_folder(target):
            return
        messagebox.showinfo(APP_TITLE, "输出目录还不存在，先转换一次吧")


def make_app_icon(size: int = 32) -> tk.PhotoImage:
    """程序化生成窗口图标：蓝色圆角底 + 白色折角文档，与头部 logo、EXE 图标同款。"""
    img = tk.PhotoImage(width=size, height=size)
    u = size / 32.0
    r = 7 * u
    doc = (9 * u, 5 * u, 23 * u, 27 * u)
    fold = 5 * u
    lines = (12 * u, 16 * u, 20 * u)
    for yy in range(size):
        for xx in range(size):
            # 圆角判定：像素到内缩矩形的距离不超过半径
            cx = min(max(xx, r), size - 1 - r)
            cy = min(max(yy, r), size - 1 - r)
            if (xx - cx) ** 2 + (yy - cy) ** 2 > (r + 0.4) ** 2:
                continue  # 圆角外保持透明
            if doc[0] <= xx < doc[2] and doc[1] <= yy < doc[3]:
                on_fold = (xx >= doc[2] - fold and yy <= doc[1] + fold
                           and (yy - doc[1]) < (doc[2] - xx))
                on_line = (not on_fold
                           and any(ly <= yy < ly + 2 * u and doc[0] + 2 * u <= xx < doc[2] - 2 * u
                                   for ly in lines))
                color = "#dbe7ff" if on_fold else ACCENT if on_line else "#ffffff"
            else:
                color = ACCENT
            img.put(color, to=(xx, yy, xx + 1, yy + 1))
    return img


def _single_instance_guard() -> bool:
    """Windows 下防止多开：已有实例时把其窗口带到前台并返回 False。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
        k32.CreateMutexW(None, False, "pdf2img_single_instance")
        if ctypes.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            hwnd = u32.FindWindowW(None, APP_TITLE)
            if hwnd:
                u32.ShowWindow(hwnd, 9)   # SW_RESTORE
                u32.SetForegroundWindow(hwnd)
            return False
    except Exception:
        pass  # 互斥失效时退化为允许多开
    return True


def main() -> None:
    if not _single_instance_guard():
        return
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = tk.Tk()
    root.title(APP_TITLE)

    global SCALE
    SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()

    saved = load_settings().get("win")
    if (isinstance(saved, list) and len(saved) == 4
            and all(isinstance(v, (int, float)) for v in saved)):
        # 恢复上次窗口位置；钳回主屏，避免副屏拔掉后窗口开在屏幕外
        x, y, w, h = (int(v) for v in saved)
        w, h = max(S(780), min(w, sw)), max(S(660), min(h, sh))
        x, y = max(0, min(x, sw - S(200))), max(0, min(y, sh - S(100)))
        root.geometry(f"{w}x{h}+{x}+{y}")
    else:
        w, h = min(S(900), sw - S(40)), min(S(860), sh - S(70))
        root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - S(20))}")
    root.minsize(min(S(780), w), min(S(660), h))
    root.configure(bg=BG)

    icon = make_app_icon()
    root.iconphoto(True, icon)
    root._icon_ref = icon  # 防止被 GC

    app = App(root)

    def _on_close() -> None:
        app.save_prefs()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
