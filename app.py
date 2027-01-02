#!/usr/bin/env python3
"""陪练 Coach —— 屏幕上的实操带练浮窗。

结构：工作区（模块）→ 课程 → 步骤。
  · 打开先选模块，再选课程；
  · 播放时浮窗置顶，点「指给我看」截图 + 离线 OCR，在目标旁边贴「点这里」；
  · 内容多的时候可以把浮窗折叠成一个小条；
  · 卡住了点「AI」，会把当前步骤 + 截图发给 DeepSeek 答疑。
"""

from __future__ import annotations

import json
import math
import os
import platform
import queue
import re
from datetime import date
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from core import ai, capture, hotkey, library, locator, notes, ocr, plan, profile, progress  # noqa: E402
from core.pet import Pet  # noqa: E402
from core.pointer import Pointer  # noqa: E402

# ---------- 外观 ----------
BG = "#141519"
CARD = "#1C1F26"
CARD_SOFT = "#252935"
CODE_BG = "#0F1116"
TEXT = "#ECEDF0"
MUTED = "#8C92A3"
ACCENT = "#5B8CFF"
RED = "#FF453A"
GREEN = "#3DDC84"
WARN = "#FF9F43"

PANEL_W = 336
PILL_W = 252
PILL_H = 40
PREVIEW_W = 304
PREVIEW_H = 160
MEDIA_H = 180
ROW_H = 52

FILE_RE = re.compile(
    r"(?:[\w.@-]+/)*[\w.@-]+\.(?:java|kt|kts|py|js|ts|tsx|jsx|html|hbs|css|scss|less|"
    r"json|xml|yml|yaml|md|txt|sh|command|properties|gradle|sql|cpp|cc|cs|go|rs|php|rb|"
    r"swift|vue|m|h|ini|toml|lock|env)\b")

TOKEN = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


def _clamp(v, lo, hi):
    return max(lo, min(v, hi))


class CoachApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.pointer = Pointer(root)
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.collapsed = False
        self._gen = 0
        self._alpha_before = 1.0
        self._photo = None

        self.workspaces, self.problems = library.load_all()
        self.categories = library.group_by_category(self.workspaces)
        self.current_category = ""
        self.learning = progress.Progress()
        self.ws_index = 0
        self.course_index = 0
        self.step_index = 0
        self.view = "home"

        self._search_win = None
        self._search_results: list = []
        self._ai_win = None
        self._ai_history: list[dict] = []
        self._ai_busy = False
        self._gen_busy = False
        self._patch_busy = False
        self._teacher_busy = False
        self._check_busy = False
        self._ai_shot_var = tk.BooleanVar(value=True)

        self._hotkey_flag = False
        try:
            signal.signal(signal.SIGUSR1, self._on_hotkey_signal)
        except (ValueError, OSError):
            pass
        self._hotkey_proc = hotkey.start(os.getpid())

        self._fonts()
        self._build_shell()
        self._build_home()
        self._build_spaces()
        self._build_courses()
        self._build_player()
        self._build_finished()
        self._build_plan()
        self.show_home()

        self._sweep_cache()
        self.root.after(120, self._poll)
        threading.Thread(target=self._build_tools, daemon=True).start()

    # ================= 基础控件 =================

    def _fonts(self) -> None:
        self.f_title = tkfont.Font(family="PingFang SC", size=14, weight="bold")
        self.f_step = tkfont.Font(family="PingFang SC", size=13, weight="bold")
        self.f_body = tkfont.Font(family="PingFang SC", size=11)
        self.f_body_b = tkfont.Font(family="PingFang SC", size=11, weight="bold")
        self.f_small = tkfont.Font(family="PingFang SC", size=10)
        self.f_tiny = tkfont.Font(family="PingFang SC", size=9)
        self.f_mono = tkfont.Font(family="SF Mono", size=10)
        self.f_btn = tkfont.Font(family="PingFang SC", size=11, weight="bold")
        self.f_emoji = tkfont.Font(family="Apple Color Emoji", size=15)

    def _btn(self, parent: tk.Misc, text: str, command, kind: str = "ghost"):
        palette = {
            "ghost": (CARD_SOFT, TEXT, "#2E3442"),
            "primary": (ACCENT, "#0B1020", "#6E9BFF"),
            "quiet": (BG, MUTED, "#1E2230"),
        }
        bg, fg, hover = palette[kind]
        frame = tk.Frame(parent, bg=bg, cursor="pointinghand")
        label = tk.Label(frame, text=text, bg=bg, fg=fg, font=self.f_btn, padx=8, pady=6)
        label.pack(fill="both", expand=True)

        def on_enter(_):
            frame.configure(bg=hover)
            label.configure(bg=hover)

        def on_leave(_):
            frame.configure(bg=bg)
            label.configure(bg=bg)

        for w in (frame, label):
            w.bind("<Button-1>", lambda _e: command())
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.configure(cursor="pointinghand")
        frame.label = label  # type: ignore[attr-defined]
        return frame

    def _rich(self, widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for part in TOKEN.split(text):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                widget.insert("end", part[2:-2], "bold")
            elif part.startswith("`") and part.endswith("`"):
                payload = part[1:-1]
                tag = f"cp{getattr(self, '_copy_seq', 0)}"
                self._copy_seq = getattr(self, "_copy_seq", 0) + 1
                widget.insert("end", payload, ("code", tag))
                self._copy_payloads = getattr(self, "_copy_payloads", {})
                self._copy_payloads[tag] = payload
            else:
                widget.insert("end", part)
        widget.configure(state="disabled")

    def _copy_click(self, event) -> str | None:
        """点正文里的行内代码（文件名 / 命令）直接复制。"""
        try:
            index = event.widget.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return None
        for tag in event.widget.tag_names(index):
            payload = getattr(self, "_copy_payloads", {}).get(tag)
            if payload:
                self.root.clipboard_clear()
                self.root.clipboard_append(payload)
                self.status_lbl.configure(text=f"已复制：{payload}", fg=GREEN)
                return "break"
        return None

    def _file_candidates(self, step: library.Step) -> list[str]:
        found: list[str] = []
        if step.file:
            found.append(step.file)
        for text in (step.say, step.tip, step.check, step.warn):
            if not text:
                continue
            for match in FILE_RE.finditer(text):
                found.append(match.group(0).strip())
            for match in re.finditer(r"`([^`]+)`", text):
                token = match.group(1).strip()
                if "/" in token or "\\" in token:
                    found.append(token)
        seen = set()
        unique = []
        for token in found:
            if not token or token in seen:
                continue
            # 已经被某个完整路径包含的文件名就不再单独列
            if any(other != token and other.endswith("/" + token) for other in found):
                continue
            seen.add(token)
            unique.append(token)
        return unique[:4]

    def _render_files(self, step: library.Step) -> None:
        for child in self.files_row.winfo_children():
            child.destroy()
        tokens = self._file_candidates(step)
        if not tokens:
            self.files_row.pack_forget()
            return
        measure = tkfont.Font(font=self.f_mono)
        limit = PANEL_W - 50
        row = tk.Frame(self.files_row, bg=CARD)
        row.pack(fill="x", pady=(0, 1))
        tk.Label(row, text="文件", bg=CARD, fg=MUTED, font=self.f_tiny).pack(side="left")
        used = 34
        for token in tokens:
            shown = token if len(token) <= 24 else "…" + token[-23:]
            width = measure.measure(shown) + 18
            if used + width > limit and used > 34:
                row = tk.Frame(self.files_row, bg=CARD)
                row.pack(fill="x", pady=(0, 1))
                used = 0
            chip = tk.Label(row, text=shown, bg="#24304A", fg="#9FC2FF",
                            font=self.f_mono, padx=6, pady=1, cursor="pointinghand")
            chip.pack(side="left", padx=(6, 0))
            used += width + 6

            def copy(event=None, payload=token, widget=chip, label=shown):
                self.root.clipboard_clear()
                self.root.clipboard_append(payload)
                widget.configure(text="已复制 ✓")
                self.root.after(1400, lambda: widget.winfo_exists()
                                and widget.configure(text=label))

            chip.bind("<Button-1>", copy)
        self.files_row.pack(fill="x", padx=11, pady=(0, 2), before=self.tip_lbl)

    def _fit_height(self, widget: tk.Text, minimum: int = 1, maximum: int = 12) -> None:
        widget.update_idletasks()
        try:
            count = widget.count("1.0", "end", "displaylines", "update")
            lines = count[0] if isinstance(count, (tuple, list)) else count
        except tk.TclError:
            lines = minimum
        lines = _clamp(int(lines or 1), minimum, maximum)
        if int(widget.cget("height")) != lines:
            widget.configure(height=lines)

    # ================= 外壳 =================

    def _build_shell(self) -> None:
        r = self.root
        r.title("陪练")
        r.configure(bg=BG)
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        r.geometry(f"{PANEL_W}x420+{sw - PANEL_W - 16}+{max(40, (sh - 620) // 2)}")
        r.minsize(140, 28)
        r.attributes("-topmost", True)
        r.resizable(False, False)

        self.main = tk.Frame(r, bg=BG)
        self.main.pack(fill="both", expand=True)

        head = tk.Frame(self.main, bg=BG)
        head.pack(fill="x", padx=12, pady=(9, 0))

        self.back_btn = tk.Label(head, text="‹", bg=BG, fg=MUTED, font=(
            "PingFang SC", 15, "bold"), cursor="pointinghand")
        self.back_btn.bind("<Button-1>", lambda _e: self.go_back())

        self.brand_lbl = tk.Label(head, text="陪练", bg=BG, fg=TEXT,
                                  font=tkfont.Font(family="PingFang SC", size=11, weight="bold"))
        self.brand_lbl.pack(side="left")
        tk.Label(head, text="COACH", bg=BG, fg=MUTED, font=self.f_tiny).pack(side="left", padx=(5, 0))
        self.pet_head = Pet(head, size=32, bg=BG, on_click=self.toggle_collapse)
        self.pet_head.canvas.pack(side="left", padx=(6, 0))

        self.collapse_btn = tk.Label(head, text="—", bg=BG, fg=MUTED, font=(
            "PingFang SC", 12, "bold"), cursor="pointinghand")
        self.collapse_btn.pack(side="right")
        self.collapse_btn.bind("<Button-1>", lambda _e: self.toggle_collapse())

        self.ai_btn = tk.Label(head, text="AI", bg=CARD_SOFT, fg="#9FC2FF", font=self.f_tiny,
                               padx=8, pady=3, cursor="pointinghand")
        self.ai_btn.bind("<Button-1>", lambda _e: self.open_ai())

        self.mark_btn = tk.Label(head, text="◎", bg=BG, fg=MUTED, font=(
            "PingFang SC", 12, "bold"), cursor="pointinghand", padx=2)
        self.mark_btn.bind("<Button-1>", lambda _e: self.mark_position())

        self.context_btn = tk.Label(head, text="上下文", bg=CARD_SOFT, fg="#C9D3E6",
                                    font=self.f_tiny, padx=6, pady=3, cursor="pointinghand")
        self.context_btn.bind("<Button-1>", lambda _e: self.show_context())

        self.search_btn = tk.Label(head, text="🔍", bg=BG, fg=MUTED, font=(
            "PingFang SC", 11), cursor="pointinghand", padx=2)
        self.search_btn.pack(side="right", padx=(0, 6))
        self.search_btn.bind("<Button-1>", lambda _e: self.open_search())

        self.note_btn = tk.Label(head, text="📝", bg=BG, fg=MUTED, font=(
            "PingFang SC", 11), cursor="pointinghand", padx=2)
        self.note_btn.pack(side="right", padx=(0, 4))
        self.note_btn.bind("<Button-1>", lambda _e: self.open_notes())

        self.title_lbl = tk.Label(self.main, text="", bg=BG, fg=TEXT, font=self.f_title,
                                  anchor="w", justify="left", wraplength=PANEL_W - 24)
        self.title_lbl.pack(fill="x", padx=12, pady=(4, 0))

        self.sub_lbl = tk.Label(self.main, text="", bg=BG, fg=MUTED, font=self.f_tiny, anchor="w")
        self.sub_lbl.pack(fill="x", padx=12)

        self.body = tk.Frame(self.main, bg=BG)
        self.body.pack(fill="both", expand=True)

        # 折叠后的小条：左边点开，右边直接下一步
        self.pill = tk.Frame(r, bg=CARD, cursor="pointinghand")
        self.pet_pill = Pet(self.pill, size=36, bg=CARD, on_click=self.toggle_collapse)
        self.pet_pill.canvas.pack(side="left", padx=(8, 0), pady=2)
        self.pill_label = tk.Label(self.pill, text="陪练", bg=CARD, fg=TEXT, font=self.f_small,
                                   anchor="w", justify="left")
        self.pill_label.pack(side="left", fill="both", expand=True, padx=(10, 6), pady=8)
        self.pill_next = tk.Label(self.pill, text="下一步 →", bg=ACCENT, fg="#0B1020",
                                  font=self.f_tiny, padx=9, pady=6, cursor="pointinghand")
        self.pill_next.pack(side="right", padx=6, pady=6)
        self.pill_next.bind("<Button-1>", lambda _e: self._pill_next())
        for w in (self.pill, self.pill_label):
            w.bind("<Button-1>", lambda _e: self.toggle_collapse())
        self.pill.bind("<ButtonPress-1>", self._pill_press)
        self.pill.bind("<B1-Motion>", self._pill_drag)

        r.bind("<Command-g>", lambda _e: self.locate_now())
        r.bind("<Command-k>", lambda _e: self.open_ai())
        r.protocol("WM_DELETE_WINDOW", self._on_close)
        r.bind("<Command-f>", lambda _e: self.open_search())
        r.bind("<Command-b>", lambda _e: self.show_context())
        r.bind("<Command-n>", lambda _e: self.open_notes())
        r.bind("<Command-Right>", lambda _e: self.next_step())
        r.bind("<Command-Left>", lambda _e: self.prev_step())
        r.bind("<Escape>", lambda _e: self._expand() if self.collapsed else None)
        r.bind_all("<MouseWheel>", self._wheel_card)

    # ================= 首页 / 课程列表 =================

    def _scroll_area(self, parent: tk.Misc):
        canvas = tk.Canvas(parent, bg=BG, highlightthickness=0, bd=0, height=200)
        inner = tk.Frame(canvas, bg=BG)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")

        def on_inner(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas(event):
            canvas.itemconfigure(win, width=event.width)

        def on_wheel(event):
            canvas.yview_scroll(int(-1 * event.delta), "units")

        def on_map(_event=None):
            # 折叠再展开后，Canvas 的宽度可能还是 1，内层 frame 就看不见了
            canvas.itemconfigure(win, width=max(1, canvas.winfo_width()))
            canvas.configure(scrollregion=canvas.bbox("all"))

        inner.bind("<Configure>", on_inner)
        canvas.bind("<Configure>", on_canvas)
        canvas.bind("<Map>", on_map)
        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", on_wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))
        return canvas, inner

    def _row(self, parent: tk.Misc, emoji: str, title: str, sub: str, meta: str, command,
             info=None):
        row = tk.Frame(parent, bg=CARD, cursor="pointinghand")
        row.pack(fill="x", padx=10, pady=(0, 6))
        line = tk.Frame(row, bg=CARD)
        line.pack(fill="x", padx=9, pady=7)

        if emoji:
            tk.Label(line, text=emoji, bg=CARD, font=self.f_emoji).pack(side="left", padx=(0, 8))
        # 右侧的 meta / ⓘ 先占位，中间的标题列再拿剩下的宽度，否则 meta 会被挤到窗口外
        if meta:
            tk.Label(line, text=meta, bg=CARD, fg=MUTED, font=self.f_tiny).pack(side="right")
        info_btn = None
        if info is not None:
            info_btn = tk.Label(line, text="ⓘ", bg=CARD, fg=MUTED, font=self.f_small,
                                cursor="pointinghand", padx=4)
            info_btn.pack(side="right")
        col = tk.Frame(line, bg=CARD)
        col.pack(side="left", fill="x", expand=True)
        wrap = PANEL_W - 166 if (meta or info is not None) else PANEL_W - 110
        tk.Label(col, text=title, bg=CARD, fg=TEXT, font=self.f_step,
                 anchor="w", justify="left", wraplength=wrap).pack(fill="x")
        if sub:
            tk.Label(col, text=sub, bg=CARD, fg=MUTED, font=self.f_tiny,
                     anchor="w", justify="left", wraplength=wrap).pack(fill="x")

        def enter(_):
            for w in (row, line, col):
                w.configure(bg=CARD_SOFT)
            for child in line.winfo_children() + col.winfo_children():
                child.configure(bg=CARD_SOFT)

        def leave(_):
            for w in (row, line, col):
                w.configure(bg=CARD)
            for child in line.winfo_children() + col.winfo_children():
                child.configure(bg=CARD)

        for w in (row, line, col):
            if command is not None:
                w.bind("<Button-1>", lambda _e: command())
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
        for child in line.winfo_children() + col.winfo_children():
            if command is not None:
                child.bind("<Button-1>", lambda _e: command())
            child.bind("<Enter>", enter)
        if info_btn is not None:
            info_btn.bind("<Button-1>", lambda _e: info())
            info_btn.bind("<Enter>", lambda _e: info_btn.configure(fg=TEXT))
            info_btn.bind("<Leave>", lambda _e: info_btn.configure(fg=MUTED))
        return row

    def _build_home(self) -> None:
        self.home = tk.Frame(self.body, bg=BG)
        # 「对老师说」输入条：随便给我上课 / 我想学 XXX
        ask = tk.Frame(self.home, bg=CARD)
        ask.pack(fill="x", padx=10, pady=(8, 0))
        self._ask_input = tk.Text(ask, bg=CARD, fg=TEXT, bd=0, highlightthickness=0,
                                  wrap="char", padx=8, pady=6, font=self.f_small,
                                  height=1, width=1)
        self._ask_input.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self._ask_input.insert("1.0", "对老师说：随便给我上课，或者我想学…")
        self._ask_input.bind("<FocusIn>", lambda _e: self._ask_clear_hint())
        self._ask_input.bind("<Return>", self._teacher_send)
        ask_btn = tk.Label(ask, text="说", bg=ACCENT, fg="#0B1020", font=self.f_tiny,
                           padx=9, pady=6, cursor="pointinghand")
        ask_btn.pack(side="right", padx=4, pady=4)
        ask_btn.bind("<Button-1>", lambda _e: self._teacher_send())
        self.home_list = tk.Frame(self.home, bg=BG)
        self.home_list.pack(fill="both", expand=True, pady=(6, 0))
        self.home_status = tk.Label(self.home, text="", bg=BG, fg=MUTED, font=self.f_tiny,
                                    anchor="w", wraplength=PANEL_W - 24)
        self.home_status.pack(side="bottom", fill="x", padx=12, pady=(4, 2))
        links = tk.Frame(self.home, bg=BG)
        links.pack(side="bottom", fill="x", padx=10, pady=(2, 0))
        for text, cmd in (("搜索 ⌘F", self.open_search), ("课程表", self.show_plan),
                          ("心血来潮", self._whim), ("笔记", self.open_notes),
                          ("读屏工具", self.show_reader),
                          ("帮助", self.show_help), ("重新扫描", self.reload_library)):
            lb = tk.Label(links, text=text, bg=BG, fg=MUTED, font=self.f_tiny, cursor="pointinghand")
            lb.pack(side="left", padx=(0, 12))
            lb.bind("<Button-1>", lambda _e, c=cmd: c())

    def _fill_home(self) -> None:
        for child in self.home_list.winfo_children():
            child.destroy()
        canvas, inner = self._scroll_area(self.home_list)
        canvas.pack(fill="both", expand=True, padx=0, pady=0)
        self._plan_card(inner)
        if not self.workspaces:
            tk.Label(inner, text="还没有模块。\n在 workspaces/ 里建一个文件夹，\n放进课程 json 就行。",
                     bg=BG, fg=MUTED, font=self.f_small, justify="left").pack(padx=12, pady=12)
        for name, emoji, items in self.categories:
            courses = sum(len(w.courses) for w in items)
            steps = sum(c.count for w in items for c in w.courses)
            percent = self._category_percent(items)
            meta = f"{percent}%" if percent > 0 else f"{steps} 步"
            self._row(inner, emoji, name, f"{len(items)} 个模块 · {courses} 门课", meta,
                      lambda name=name: self.show_spaces(name))
        self.root.update_idletasks()
        canvas.configure(height=min(max(60, inner.winfo_reqheight()), 360))
        if self.problems:
            self.home_status.configure(text=f"有 {len(self.problems)} 个课程文件没读进来，"
                                            "点「帮助」看原因", fg=WARN)
        else:
            self.home_status.configure(text="")

    def _build_spaces(self) -> None:
        self.spaces = tk.Frame(self.body, bg=BG)
        self.spaces_list = tk.Frame(self.spaces, bg=BG)
        self.spaces_list.pack(fill="both", expand=True, pady=(6, 0))

    def _category_items(self, name: str) -> list:
        for cat_name, _emoji, items in self.categories:
            if cat_name == name:
                return items
        return []

    def _fill_spaces(self) -> None:
        for child in self.spaces_list.winfo_children():
            child.destroy()
        canvas, inner = self._scroll_area(self.spaces_list)
        canvas.pack(fill="both", expand=True)
        items = self._category_items(self.current_category)
        if not items:
            tk.Label(inner, text="这个大类下还没有模块", bg=BG, fg=MUTED,
                     font=self.f_small).pack(padx=12, pady=12)
        for ws in items:
            steps = sum(c.count for c in ws.courses)
            percent = self._workspace_percent(ws)
            if percent > 0:
                meta = f"{percent}% · {len(ws.courses)} 门"
            else:
                meta = f"{len(ws.courses)} 门 · {steps} 步"
            self._row(inner, ws.emoji, ws.name, ws.desc or "还没有课程", meta,
                      lambda ws=ws: self.show_courses(self.workspaces.index(ws)))
        self.root.update_idletasks()
        canvas.configure(height=min(max(60, inner.winfo_reqheight()), 380))

    def _build_courses(self) -> None:
        self.courses = tk.Frame(self.body, bg=BG)
        self.courses_list = tk.Frame(self.courses, bg=BG)
        self.courses_list.pack(fill="both", expand=True, pady=(6, 0))

    def _fill_courses(self) -> None:
        for child in self.courses_list.winfo_children():
            child.destroy()
        canvas, inner = self._scroll_area(self.courses_list)
        canvas.pack(fill="both", expand=True)
        ws = self.workspaces[self.ws_index]
        if not ws.courses:
            tk.Label(inner, text="这个模块还没有课程。\n把生成好的 json 放进\n"
                                 f"workspaces/{ws.name}/",
                     bg=BG, fg=MUTED, font=self.f_small, justify="left").pack(padx=12, pady=12)
        for i, course in enumerate(ws.courses):
            saved = self.learning.get(ws.id, course.id)
            percent = self._course_percent(ws, course)
            if saved.get("done"):
                meta = "100% ✓"
            elif saved.get("step", 0) > 0:
                meta = f"{percent}% · {min(saved['step'] + 1, course.count)}/{course.count}"
            elif course.minutes:
                meta = f"{course.minutes} 分钟"
            else:
                meta = f"{course.count} 步"
            self._row(inner, "", course.title, course.subtitle, meta,
                      lambda i=i: self.show_player(i),
                      info=lambda c=course, i=i: self.show_course_info(c, i))
        self.root.update_idletasks()
        canvas.configure(height=min(max(60, inner.winfo_reqheight()), 380))

    def show_course_info(self, course: library.Course, index: int | None = None) -> None:
        win = tk.Toplevel(self.root)
        win.title(course.title)
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"420x540+{max(20, self.root.winfo_x() - 440)}+{max(30, self.root.winfo_y())}")

        wrap = tk.Frame(win, bg=BG)
        wrap.pack(fill="both", expand=True, padx=18, pady=(16, 8))

        tk.Label(wrap, text=course.title, bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w", justify="left", wraplength=380).pack(fill="x")
        meta = " · ".join(x for x in [
            course.workspace.name if course.workspace else "",
            f"{course.count} 步",
            f"{course.minutes} 分钟" if course.minutes else "",
            course.level,
        ] if x)
        tk.Label(wrap, text=meta, bg=BG, fg=MUTED, font=self.f_tiny,
                 anchor="w").pack(fill="x", pady=(2, 10))

        body = tk.Text(wrap, bg=BG, fg="#D5D9E2", bd=0, highlightthickness=0, wrap="word",
                       font=self.f_small, cursor="arrow", spacing1=2, spacing3=6, height=12)
        body.pack(fill="both", expand=True)
        body.tag_configure("h", font=tkfont.Font(family="PingFang SC", size=11, weight="bold"),
                           foreground="#FFFFFF", spacing1=8)
        body.tag_configure("muted", foreground=MUTED)
        body.tag_configure("link", foreground="#9FC2FF", underline=True)

        if course.pitch:
            body.insert("end", "🎬 这节课我们要做\n", "h")
            body.insert("end", course.pitch + "\n")
        if course.intro:
            body.insert("end", course.intro + "\n")
        if course.goals:
            body.insert("end", "\n学完你会\n", "h")
            for g in course.goals:
                body.insert("end", f"· {g}\n")
        if course.prereq:
            body.insert("end", "\n开始前准备\n", "h")
            for g in course.prereq:
                body.insert("end", f"· {g}\n")
        if course.tags:
            body.insert("end", "\n标签：" + "、".join(course.tags) + "\n", "muted")
        if course.resources:
            body.insert("end", "\n参考资料\n", "h")
            for r in course.resources:
                start = body.index("end-1c")
                body.insert("end", f"· {r.title}\n")
                if r.url:
                    tag = f"url{id(r)}"
                    body.tag_add(tag, start, f"{start} lineend")
                    body.tag_configure(tag, foreground="#9FC2FF", underline=True)
                    body.tag_bind(tag, "<Button-1>", lambda _e, u=r.url: webbrowser.open(u))
        footer = " · ".join(x for x in [course.author, course.updated_at] if x)
        if footer:
            body.insert("end", f"\n{footer}\n", "muted")
        body.configure(state="disabled")

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 14))
        saved = self.learning.get(course.workspace.id, course.id) if course.workspace else {}

        def start_course() -> None:
            win.destroy()
            if index is not None:
                self.show_player(index)
            elif course.workspace is not None:
                self.show_player(course.workspace.courses.index(course))

        def restart_course() -> None:
            if course.workspace is not None:
                self.learning.reset(course.workspace.id, course.id)
            win.destroy()
            if index is not None:
                self.show_player(index, step=0)
            elif course.workspace is not None:
                self.show_player(course.workspace.courses.index(course), step=0)

        if saved.get("step", 0) > 0 or saved.get("done"):
            restart = self._btn(bar, "从头开始", restart_course, "ghost")
            restart.pack(side="left")
        if saved.get("done"):
            label = "从头复习"
        elif saved.get("step", 0) > 0:
            label = "继续学习"
        else:
            label = "开始学习"
        start = self._btn(bar, label, start_course, "primary")
        start.pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())

    # ================= 播放页 =================

    def _build_player(self) -> None:
        self.player = tk.Frame(self.body, bg=BG)

        self.status_lbl = tk.Label(self.player, text="", bg=BG, fg=MUTED, font=self.f_tiny,
                                   anchor="w", justify="left", wraplength=PANEL_W - 24, height=2)
        self.status_lbl.pack(side="bottom", fill="x", padx=12, pady=(0, 2))

        self.footer = tk.Frame(self.player, bg=BG)
        self.footer.pack(side="bottom", fill="x", padx=10, pady=(7, 9))
        self.prev_btn = self._btn(self.footer, "← 上一步", self.prev_step, "ghost")
        self.prev_btn.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.point_btn = self._btn(self.footer, "指给我看", self.locate_now, "primary")
        self.point_btn.pack(side="left", expand=True, fill="x", padx=4)
        self.next_btn = self._btn(self.footer, "下一步 →", self.next_step, "ghost")
        self.next_btn.pack(side="left", expand=True, fill="x", padx=(4, 0))

        self.progress = tk.Canvas(self.player, height=3, bg="#20232C", highlightthickness=0)
        self.progress.pack(fill="x", padx=12, pady=(7, 0))
        self.progress.bind("<Configure>", lambda _e: self._draw_progress())

        # 步骤卡片放进可滚动区域：长课程（代码/检查项多）可以滚，不会把底栏顶出窗口
        self.card_wrap = tk.Frame(self.player, bg=BG)
        self.card_wrap.pack(fill="both", expand=True, padx=9, pady=(8, 0))
        self.card_scroll, self.card_inner = self._scroll_area(self.card_wrap)
        self.card_scroll.pack(side="left", fill="both", expand=True)
        self.card_bar = tk.Scrollbar(self.card_wrap, orient="vertical",
                                     command=self.card_scroll.yview, width=8)
        self.card_scroll.configure(yscrollcommand=self.card_bar.set)

        self.pitch_box = tk.Frame(self.card_inner, bg="#1B2333")
        self.pitch_title = tk.Label(self.pitch_box, text="🎬 这节课我们要做", bg="#1B2333",
                                    fg="#9FC2FF", font=self.f_tiny, anchor="w", padx=10)
        self.pitch_title.pack(fill="x", pady=(8, 0))
        self.pitch_lbl = tk.Label(self.pitch_box, text="", bg="#1B2333", fg="#D8E0F0",
                                  font=self.f_small, anchor="w", justify="left",
                                  wraplength=PANEL_W - 54)
        self.pitch_lbl.pack(fill="x", padx=10, pady=(2, 10))

        self.bulk_box = tk.Frame(self.card_inner, bg="#2A2F3E")
        self.bulk_lbl = tk.Label(self.bulk_box, text="", bg="#2A2F3E", fg="#F2C14E",
                                 font=self.f_tiny, anchor="w", justify="left",
                                 wraplength=PANEL_W - 92)
        self.bulk_lbl.pack(side="left", fill="x", expand=True, padx=10, pady=8)
        self.bulk_skip = tk.Label(self.bulk_box, text="⏭️ 跳过", bg="#2A2F3E", fg="#F2C14E",
                                  font=self.f_tiny, padx=8, pady=8, cursor="pointinghand")
        self.bulk_skip.pack(side="right", padx=6, pady=4)
        self.bulk_skip.bind("<Button-1>", lambda _e: self._skip_bulk())
        self.bulk_box.pack_forget()

        self.card = tk.Frame(self.card_inner, bg=CARD)
        self.card.pack(fill="x")

        self.step_no = tk.Label(self.card, text="", bg=CARD, fg=ACCENT, font=self.f_tiny, anchor="w")
        self.step_no.pack(fill="x", padx=11, pady=(9, 0))

        self.step_title = tk.Label(self.card, text="", bg=CARD, fg=TEXT, font=self.f_step,
                                   anchor="w", justify="left", wraplength=PANEL_W - 42)
        self.step_title.pack(fill="x", padx=11, pady=(2, 5))

        self.body_text = tk.Text(self.card, bg=CARD, fg="#D5D9E2", font=self.f_body, bd=0,
                                 highlightthickness=0, wrap="char", width=1, height=4,
                                 cursor="arrow", spacing1=1, spacing3=2)
        self.body_text.pack(fill="x", padx=11, pady=(0, 4))
        self.body_text.tag_configure("bold", font=self.f_body_b, foreground="#FFFFFF")
        self.body_text.tag_configure("code", font=self.f_mono, foreground="#9FC2FF",
                                     background="#2A3040")
        self.body_text.configure(state="disabled")
        self.body_text.bind("<Button-1>", self._copy_click)

        self.detail_btn = tk.Label(self.card, text="详解 · 为什么这么做 ▸", bg=CARD, fg="#9FC2FF",
                                   font=self.f_small, anchor="w", cursor="pointinghand")
        self.detail_btn.bind("<Button-1>", lambda _e: self._show_detail())

        self.files_row = tk.Frame(self.card, bg=CARD)

        self.tip_lbl = tk.Label(self.card, text="", bg=CARD, fg="#93A7CC", font=self.f_small,
                                anchor="w", justify="left", wraplength=PANEL_W - 42)
        self.tip_lbl.pack(fill="x", padx=11, pady=(2, 8))

        # 完成判据（绿）和风险提示（红），没有就不占地方
        self.notes = tk.Frame(self.card, bg=CARD)
        self.notes.pack(fill="x", padx=11)
        self.check_lbl = tk.Label(self.notes, text="", bg=CARD, fg="#7FD6A4", font=self.f_small,
                                  anchor="w", justify="left", wraplength=PANEL_W - 44)
        self.warn_lbl = tk.Label(self.notes, text="", bg=CARD, fg="#FF9E80", font=self.f_small,
                                 anchor="w", justify="left", wraplength=PANEL_W - 44)
        self.celebrate_lbl = tk.Label(self.notes, text="", bg="#2C2340", fg="#FFD48A",
                                      font=self.f_small, anchor="w", justify="left",
                                      wraplength=PANEL_W - 58, padx=9, pady=7)

        self.extra = tk.Frame(self.card, bg=CODE_BG)
        # 顶部工具条：左边标题，右边按钮；代码正文占满下面整行
        self.extra_bar = tk.Frame(self.extra, bg=CODE_BG)
        self.extra_bar.pack(fill="x", padx=6, pady=(6, 0))
        self.extra_title = tk.Label(self.extra_bar, text="", bg=CODE_BG, fg=MUTED,
                                    font=self.f_tiny, anchor="w", justify="left",
                                    wraplength=PANEL_W - 215)
        self.extra_text = tk.Text(self.extra, bg=CODE_BG, fg="#D7E3FF", font=self.f_mono,
                                  bd=0, highlightthickness=0, wrap="char", width=1, height=1,
                                  padx=8, pady=6, cursor="arrow")
        self.extra_text.pack(fill="both", expand=True)
        self.copy_btn_lbl = tk.Label(self.extra_bar, text="复制", bg="#2B3242", fg="#BFC8DA",
                                     font=self.f_tiny, padx=8, pady=3, cursor="pointinghand")
        self.copy_btn_lbl.pack(side="right", padx=6, pady=6)
        self.copy_btn_lbl.bind("<Button-1>", lambda _e: self._copy())
        self.check_btn_lbl = tk.Label(self.extra_bar, text="🤖 检验修改", bg="#24304A",
                                      fg="#9FC2FF", font=self.f_tiny, padx=8, pady=3,
                                      cursor="pointinghand")
        self.check_btn_lbl.bind("<Button-1>", lambda _e: self._check_edit())
        self.check_btn_lbl.pack_forget()
        # 按钮先占位，标题拿剩下的宽度（否则标题会把按钮挤成省略号）
        self.extra_title.pack(side="left", fill="x", expand=True)
        # diff 视图：新增行绿底、删除行红底
        self.extra_text.tag_configure("add", background="#1E3A2B", foreground="#A8E6B8")
        self.extra_text.tag_configure("del", background="#3A2020", foreground="#FFB3A7")
        self.extra_text.tag_configure("ctx", background="#1A1F2B", foreground="#7D8798")
        self.extra_text.tag_configure("hunk", background="#232A3A", foreground="#9FC2FF")

        # 「应该看到」：命令跑完的输出，方便对照，不参与复制。
        # 现成代码：重复劳动交给脚本/目录，核心步骤仍由用户做
        self.scaffold_box = tk.Frame(self.card, bg="#141B29")
        row = tk.Frame(self.scaffold_box, bg="#141B29")
        row.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(row, text="现成代码", bg="#141B29", fg="#C9D3E6",
                 font=self.f_tiny).pack(side="left")
        self.scaffold_run = tk.Label(row, text="运行脚本", bg="#24304A", fg="#9FC2FF",
                                     font=self.f_tiny, padx=6, pady=2, cursor="pointinghand")
        self.scaffold_run.bind("<Button-1>", lambda _e: self._run_scaffold())
        self.scaffold_copy = tk.Label(row, text="复制命令", bg="#24304A", fg="#9FC2FF",
                                      font=self.f_tiny, padx=6, pady=2, cursor="pointinghand")
        self.scaffold_copy.bind("<Button-1>", lambda _e: self._copy_scaffold())
        self.scaffold_open = tk.Label(row, text="打开", bg="#24304A", fg="#9FC2FF",
                                      font=self.f_tiny, padx=6, pady=2, cursor="pointinghand")
        self.scaffold_open.bind("<Button-1>", lambda _e: self._open_scaffold())
        self.scaffold_open.pack(side="right", padx=(6, 0))
        self.scaffold_copy.pack(side="right", padx=(6, 0))
        self.scaffold_run.pack(side="right")
        self.scaffold_hint = tk.Label(self.scaffold_box, text="", bg="#141B29", fg=MUTED,
                                      font=self.f_tiny, anchor="w", justify="left",
                                      wraplength=PANEL_W - 40)
        self.scaffold_hint.pack(fill="x", padx=10, pady=(2, 6))

        self.output = tk.Frame(self.card, bg="#10141C")
        self.output_head = tk.Label(self.output, text="应该看到", bg="#10141C", fg=MUTED,
                                    font=self.f_tiny, anchor="w", padx=8)
        self.output_head.pack(fill="x", pady=(5, 0))
        self.output_text = tk.Text(self.output, bg="#10141C", fg="#9FB0C8", font=self.f_mono,
                                   bd=0, highlightthickness=0, wrap="char", width=1, height=1,
                                   padx=8, pady=4, cursor="arrow")
        self.output_text.pack(fill="x")
        self.output_text.configure(state="disabled")

        # 步骤媒体区：图片 / GIF，空的时候高度为 0
        self.media_wrap = tk.Frame(self.card_inner, bg=BG)
        self.media_wrap.pack(fill="x", padx=9)
        self.media_canvas = tk.Canvas(self.media_wrap, width=PREVIEW_W, height=MEDIA_H,
                                      bg=CODE_BG, highlightthickness=0, cursor="hand2")
        self.media_bar = tk.Frame(self.media_wrap, bg=BG)
        self.media_caption = tk.Label(self.media_bar, text="", bg=BG, fg=MUTED,
                                      font=self.f_tiny, anchor="w")
        self.media_caption.pack(side="left", fill="x", expand=True)
        self.media_prev = tk.Label(self.media_bar, text="‹", bg=BG, fg=MUTED,
                                   font=self.f_btn, cursor="pointinghand", padx=6)
        self.media_next = tk.Label(self.media_bar, text="›", bg=BG, fg=MUTED,
                                   font=self.f_btn, cursor="pointinghand", padx=6)
        self.media_prev.bind("<Button-1>", lambda _e: self._media_shift(-1))
        self.media_next.bind("<Button-1>", lambda _e: self._media_shift(1))
        self.media_canvas.bind("<Button-1>", lambda _e: self._open_media())
        self._media_items: list = []
        self._media_frames: list = []
        self._media_index = 0

        # 截图区：默认不存在，有图才 pack 出来
        self.preview_wrap = tk.Frame(self.card_inner, bg=BG)
        self.preview = tk.Canvas(self.preview_wrap, width=PREVIEW_W, height=PREVIEW_H,
                                 bg=CARD_SOFT, highlightthickness=0)
        self.preview.pack()
        self.preview_caption = tk.Label(self.card_inner, text="", bg=BG, fg=MUTED,
                                        font=self.f_tiny, anchor="w", height=1)
        self.preview_caption.pack_forget()

    # ================= 导航 =================

    def _set_body(self, frame: tk.Frame) -> None:
        for f in (self.home, self.spaces, self.courses, self.player, self.finished, self.plan):
            f.pack_forget()
        if frame is not self.player:
            self._hide_media()
            self._close_detail()
        frame.pack(fill="both", expand=True)

    def show_home(self) -> None:
        self.view = "home"
        total_courses = sum(len(w.courses) for w in self.workspaces)
        self.title_lbl.configure(text="选一个大类")
        self.sub_lbl.configure(
            text=f"{len(self.categories)} 个大类 · {len(self.workspaces)} 个模块 · {total_courses} 门课")
        self.back_btn.pack_forget()
        self.ai_btn.pack_forget()
        self.mark_btn.pack_forget()
        self.context_btn.pack_forget()
        self._fill_home()
        self._set_body(self.home)
        self.root.after(30, self._fit_window)

    def show_spaces(self, category: str) -> None:
        self.current_category = category
        self.view = "spaces"
        items = self._category_items(category)
        courses = sum(len(w.courses) for w in items)
        steps = sum(c.count for w in items for c in w.courses)
        if not self.back_btn.winfo_ismapped():
            self.back_btn.pack(side="left", padx=(0, 6), before=self.brand_lbl)
        self.title_lbl.configure(text=category)
        self.sub_lbl.configure(text=f"{len(items)} 个模块 · {courses} 门课 · {steps} 步")
        self.ai_btn.pack_forget()
        self.mark_btn.pack_forget()
        self.context_btn.pack_forget()
        self._fill_spaces()
        self._set_body(self.spaces)
        self.root.after(30, self._fit_window)

    def show_courses(self, ws_index: int) -> None:
        if not self.workspaces:
            return
        self.ws_index = _clamp(ws_index, 0, len(self.workspaces) - 1)
        ws = self.workspaces[self.ws_index]
        self.view = "courses"
        if not self.back_btn.winfo_ismapped():
            self.back_btn.pack(side="left", padx=(0, 6), before=self.brand_lbl)
        self.title_lbl.configure(text=ws.name)
        self.sub_lbl.configure(text=f"{len(ws.courses)} 门课 · 共 {sum(c.count for c in ws.courses)} 步")
        self.ai_btn.pack_forget()
        self._fill_courses()
        self._set_body(self.courses)
        self.root.after(30, self._fit_window)

    def show_player(self, course_index: int, step: int | None = None) -> None:
        ws = self.workspaces[self.ws_index]
        self.course_index = _clamp(course_index, 0, len(ws.courses) - 1)
        course = ws.courses[self.course_index]
        resumed = False
        reviewed = False
        if step is None:
            saved = self.learning.get(ws.id, course.id)
            if saved and not saved.get("done") and 0 < saved.get("step", 0) < course.count:
                self.step_index = saved["step"]
                resumed = True
            else:
                self.step_index = 0
                reviewed = bool(saved.get("done"))
        else:
            self.step_index = _clamp(int(step), 0, course.count - 1)
        self.view = "player"
        if not self.back_btn.winfo_ismapped():
            self.back_btn.pack(side="left", padx=(0, 6), before=self.brand_lbl)
        if not self.ai_btn.winfo_ismapped():
            self.ai_btn.pack(side="right", padx=(0, 6))
        if not self.context_btn.winfo_ismapped():
            self.context_btn.pack(side="right", padx=(0, 6))
        if not self.mark_btn.winfo_ismapped():
            self.mark_btn.pack(side="right", padx=(0, 6))
        self._set_body(self.player)
        self._hide_preview()
        self.render_step()
        self._remember()
        if resumed:
            self.status_lbl.configure(text=f"已跳到上次学到的第 {self.step_index + 1} 步", fg=MUTED)
        elif reviewed:
            self.status_lbl.configure(text="这门课已经完成，正在从头复习。", fg=MUTED)
        self.root.after(30, self._fit_window)

    def _course_percent(self, ws: library.Workspace, course: library.Course) -> int:
        return self.learning.percent(ws.id, course.id, course.count)

    def _workspace_percent(self, ws: library.Workspace) -> int:
        total = sum(c.count for c in ws.courses)
        if not total:
            return 0
        done = 0
        for course in ws.courses:
            saved = self.learning.get(ws.id, course.id)
            done += course.count if saved.get("done") else min(saved.get("step", 0), course.count)
        return int(round(done / total * 100))

    def _category_percent(self, items: list[library.Workspace]) -> int:
        total = sum(c.count for w in items for c in w.courses)
        if not total:
            return 0
        done = 0
        for ws in items:
            for course in ws.courses:
                saved = self.learning.get(ws.id, course.id)
                done += course.count if saved.get("done") else min(saved.get("step", 0), course.count)
        return int(round(done / total * 100))

    def _on_close(self) -> None:
        """关窗口前再存一次，保证「中途退出」也记得住。"""
        if getattr(self, "_hotkey_proc", None) is not None:
            try:
                self._hotkey_proc.terminate()
            except OSError:
                pass
        try:
            self._remember()
        except Exception:  # noqa: BLE001
            pass
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _on_hotkey_signal(self, _signum, _frame) -> None:
        # 信号处理里只置 flag，真正碰 Tk 的事交给 _poll（主线程）
        self._hotkey_flag = True

    def toggle_collapse(self) -> None:
        if self.collapsed:
            self._expand()
        else:
            self._collapse()

    def _remember(self) -> None:
        """把当前位置写进 .progress.json；失败不影响使用。"""
        cur = self._current()
        if not cur:
            return
        ws, course, _ = cur
        self.learning.save_step(ws.id, course.id, self.step_index, course.count)

    def go_back(self) -> None:
        if self.collapsed:
            self._expand()
        if self.view in ("player", "finished"):
            self.show_courses(self.ws_index)
        elif self.view == "plan":
            self.show_home()
        elif self.view == "courses":
            if self.current_category:
                self.show_spaces(self.current_category)
            else:
                self.show_home()
        elif self.view == "spaces":
            self.show_home()

    def _current(self) -> tuple[library.Workspace, library.Course, library.Step] | None:
        if self.view != "player" or not self.workspaces:
            return None
        ws = self.workspaces[self.ws_index]
        if not ws.courses:
            return None
        course = ws.courses[self.course_index]
        return ws, course, course.steps[self.step_index]

    # ================= 步骤渲染 =================

    def render_step(self) -> None:
        self._close_detail()
        cur = self._current()
        if not cur:
            return
        ws, course, step = cur
        self.pointer.hide()
        self._hide_preview()
        self._hide_media()
        if hasattr(self, "card_scroll"):
            self.card_scroll.yview_moveto(0)

        self.title_lbl.configure(text=course.title)
        # 这里显示「当前位置」，不跟完成标记走：复习时也从 0% 开始数
        percent = int(round(self.step_index / max(1, course.count) * 100))
        self.sub_lbl.configure(
            text=f"{ws.name} · 第 {self.step_index + 1}/{course.count} 步 · {percent}%")
        stage = f" · {step.stage}" if step.stage else ""
        mark = " · ✍️ 练习" if step.exercise else ""
        if step.bulk:
            mark += " · 🔁 重复"
        self.step_no.configure(
            text=f"第 {self.step_index + 1} 步 / 共 {course.count} 步{stage}{mark}")
        self._render_bulk()

        if self.step_index == 0 and course.pitch:
            self.pitch_lbl.configure(text=course.pitch)
            if not self.pitch_box.winfo_ismapped():
                self.pitch_box.pack(fill="x", padx=9, pady=(8, 0), before=self.card)
        else:
            self.pitch_box.pack_forget()
        self.step_title.configure(text=step.title)
        self._rich(self.body_text, step.say)
        self._fit_height(self.body_text, 1, 40)
        self._render_files(step)
        self.tip_lbl.configure(text=f"提示 · {step.tip}" if step.tip else "")
        if step.detail:
            self._detail_base = "看参考答案 ▸" if step.exercise else "详解 · 为什么这么做 ▸"
            self._detail_open = "收起参考答案 ▾" if step.exercise else "收起详解 ▾"
            self.detail_btn.configure(text=self._detail_base)
            if not self.detail_btn.winfo_ismapped():
                self.detail_btn.pack(fill="x", padx=11, pady=(0, 2), before=self.tip_lbl)
        else:
            self._detail_base = "详解 · 为什么这么做 ▸"
            self._detail_open = "收起详解 ▾"
            self.detail_btn.configure(text=self._detail_base)
            self.detail_btn.pack_forget()
        self.warn_lbl.pack_forget()
        self.check_lbl.pack_forget()
        self.celebrate_lbl.pack_forget()
        if step.celebrate:
            text = step.celebrate if step.celebrate.startswith("🎉") else "🎉 " + step.celebrate
            self.celebrate_lbl.configure(text=text)
            self._pet_cheer()
            self.celebrate_lbl.pack(fill="x", pady=(4, 4))
        if step.warn:
            self.warn_lbl.configure(text=f"注意 · {step.warn}")
            self.warn_lbl.pack(fill="x", pady=(0, 3))
        if step.check:
            self.check_lbl.configure(text=f"做完应该看到 · {step.check}")
            self.check_lbl.pack(fill="x", pady=(0, 3))
        self._render_extra(step)
        self._show_media(course, step)
        self._draw_progress()
        self.status_lbl.configure(text="", fg=MUTED)

        self.prev_btn.label.configure(fg=TEXT if self.step_index > 0 else "#4A5060")
        last = self.step_index >= course.count - 1
        self.next_btn.label.configure(text="完成 ✓" if last else "下一步 →")
        self._update_pill()
        self.root.after(50, self._refit)

    def _render_extra(self, step: library.Step) -> None:
        if step.code or step.copy:
            self.extra.pack(fill="x", padx=11, pady=(0, 10))
            self.extra_text.configure(state="normal")
            self.extra_text.delete("1.0", "end")
            if step.diff and step.code:
                where = step.file or "（看上面的文件找位置）"
                self.extra_title.configure(text=f"改文件 · {where}")
                self.extra_text.insert(
                    "end", "＋ 新增（绿）  － 删除（红）  空格开头是上下文，照着加\n", "ctx")
                for line in step.code.splitlines():
                    if line.startswith("+"):
                        self.extra_text.insert("end", line + "\n", "add")
                    elif line.startswith("-"):
                        self.extra_text.insert("end", line + "\n", "del")
                    elif line.startswith("@@"):
                        self.extra_text.insert("end", line + "\n", "hunk")
                    else:
                        self.extra_text.insert("end", line + "\n", "ctx")
                self.copy_btn_lbl.configure(text="复制新增")
                # 重新按「按钮 → 标题」顺序 pack：先给按钮占位，标题拿剩下的宽度
                self.copy_btn_lbl.pack_forget()
                self.check_btn_lbl.pack_forget()
                self.extra_title.pack_forget()
                self.copy_btn_lbl.pack(side="right", padx=(6, 2), pady=4)
                self.check_btn_lbl.pack(side="right", padx=(0, 2), pady=4)
                self.extra_title.pack(side="left", fill="x", expand=True)
            else:
                self.extra_title.configure(text="命令" if step.code else "文件")
                self.extra_text.insert("1.0", step.code or step.copy)
                self.copy_btn_lbl.configure(text="复制")
                self.check_btn_lbl.pack_forget()
                self.copy_btn_lbl.pack_forget()
                self.extra_title.pack_forget()
                self.copy_btn_lbl.pack(side="right", padx=6, pady=4)
                self.extra_title.pack(side="left", fill="x", expand=True)
            self.extra_text.configure(state="disabled")
            self._fit_height(self.extra_text, 1, 240)
        else:
            self.extra.pack_forget()

        self._render_scaffold(step)

        if step.output:
            self.output.pack(fill="x", padx=11, pady=(0, 10))
            self.output_text.configure(state="normal")
            self.output_text.delete("1.0", "end")
            self.output_text.insert("1.0", step.output)
            self.output_text.configure(state="disabled")
            self._fit_height(self.output_text, 1, 40)
        else:
            self.output.pack_forget()

    def _scaffold_path(self):
        cur = self._current()
        if not cur or not cur[2].scaffold:
            return None
        path = (cur[1].path.parent / cur[2].scaffold).expanduser()
        return path

    def _render_scaffold(self, step: library.Step) -> None:
        if not step.scaffold:
            self.scaffold_box.pack_forget()
            return
        path = self._scaffold_path()
        exists = bool(path and path.exists())
        is_dir = bool(path and path.is_dir())
        is_script = bool(path and path.suffix in (".sh", ".command"))
        self.scaffold_run.pack_forget()
        self.scaffold_copy.pack_forget()
        self.scaffold_open.pack_forget()
        if is_script:
            self.scaffold_run.pack(side="right")
            self.scaffold_copy.pack(side="right", padx=(6, 0))
        self.scaffold_open.pack(side="right", padx=(6, 0) if is_script else (0, 0))
        if not exists:
            self.scaffold_hint.configure(text=f"找不到 {step.scaffold}（检查课程文件旁边的路径）",
                                         fg=WARN)
        elif is_dir:
            self.scaffold_hint.configure(
                text="打开这个目录，把里面的文件复制/覆盖到你的项目里；核心步骤仍由你操作。",
                fg=MUTED)
        else:
            self.scaffold_hint.configure(
                text="重复劳动交给它：运行后回到这里继续；核心步骤仍由你操作。",
                fg=MUTED)
        if self.output.winfo_manager():
            self.scaffold_box.pack(fill="x", padx=9, pady=(0, 8), before=self.output)
        else:
            self.scaffold_box.pack(fill="x", padx=9, pady=(0, 8))

    def _open_scaffold(self) -> None:
        path = self._scaffold_path()
        if not path or not path.exists():
            return
        if path.is_dir():
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["open", "-R", str(path)])

    def _scaffold_command(self) -> str:
        path = self._scaffold_path()
        return f'bash "{path}"' if path else ""

    def _copy_scaffold(self) -> None:
        cmd = self._scaffold_command()
        if not cmd:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(cmd)
        self.scaffold_copy.configure(text="已复制")
        self.root.after(1200, lambda: self.scaffold_copy.configure(text="复制命令"))

    def _run_scaffold(self) -> None:
        path = self._scaffold_path()
        if not path or not path.exists():
            return
        if path.suffix not in (".sh", ".command"):
            self._open_scaffold()
            return
        ok = messagebox.askyesno(
            "运行现成代码",
            f"会打开终端执行：\n{path.name}\n\n它只处理重复劳动，"
            "运行完回到浮窗继续。确定吗？",
            parent=self.root)
        if ok:
            subprocess.Popen(["open", "-a", "Terminal", str(path)])

    def _copy(self) -> None:
        cur = self._current()
        step = cur[2] if cur else None
        label = "复制"
        if step is not None and step.diff and step.code:
            added = []
            for line in step.code.splitlines():
                if line.startswith("+"):
                    added.append(line[2:] if line.startswith("+ ") else line[1:])
            text = "\n".join(added).strip() or step.code.strip()
            label = "复制新增"
        else:
            text = self.extra_text.get("1.0", "end-1c").strip()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.copy_btn_lbl.configure(text="已复制 ✓")
        self.root.after(1200, lambda: self.copy_btn_lbl.configure(text=label))

    def _diff_file(self, step) -> Path | None:
        """diff 步的目标文件：step.file 优先，再从 copy/正文里猜。"""
        cands: list[Path] = []
        if step.file:
            p = Path(step.file).expanduser()
            if p.is_absolute():
                cands.append(p)
            else:
                cands += [BASE / p, Path.home() / p]
        for tok in self._file_candidates(step)[:4]:
            if step.file and tok == step.file:
                continue
            for base in (BASE, Path.home()):
                q = base / tok
                if q not in cands:
                    cands.append(q)
        for c in cands:
            if c.exists():
                return c
        return None

    @staticmethod
    def _diff_snippet(code: str, content: str, margin: int = 25,
                      max_chars: int = 6000) -> str:
        """用 diff 的上下文行在文件里定位，截出目标附近一段（找不到就取头部）。"""
        lines = content.splitlines()
        anchors = []
        for line in code.splitlines():
            if line.startswith(" "):
                a = line[1:].strip()
            elif line.startswith(("@", "+", "-")):
                continue
            else:
                a = line.strip()
            if a:
                anchors.append(a)
        best = None
        for anchor in anchors[:6]:
            for i, l in enumerate(lines):
                if anchor in l:
                    best = i
                    break
            if best is not None:
                break
        if best is None:
            return content[:max_chars]
        lo = max(0, best - margin)
        hi = min(len(lines), best + margin + 1)
        return "\n".join(lines[lo:hi])[:max_chars]

    def _check_edit(self) -> None:
        """「检验我的修改」：读磁盘上的文件，让 AI 对比目标 diff 找漏。"""
        cur = self._current()
        if not cur or self._check_busy:
            return
        _ws, _course, step = cur
        if not step.diff or not step.code:
            return
        path = self._diff_file(step)
        if path is None:
            self.open_ai()
            try:
                self._ai_input.insert(
                    "1.0", f"我按第 {self.step_index + 1} 步的 diff 改完了，帮我检查有没有漏：\n{step.code}\n\n")
            except tk.TclError:
                pass
            self.home_status.configure(text="这一步没标文件路径：已把 diff 放进 AI 窗口，粘上你改的文件即可", fg=MUTED)
            return
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self.home_status.configure(text=f"读不到 {path.name}：{exc}", fg=WARN)
            return
        self._check_busy = True
        self.home_status.configure(text=f"🤖 正在对照 {path.name} 检查你的修改…（几秒钟）", fg=MUTED)
        threading.Thread(target=self._check_worker,
                         args=(step, path, self._diff_snippet(step.code, content)),
                         daemon=True).start()

    def _check_worker(self, step, path: Path, snippet: str) -> None:
        sys_prompt = (
            "你是代码评审老师。学员按课程里的 diff 改完代码，请对比「目标 diff」和「文件现状」检查：\n"
            "1. 先说结论：改对了没有（对了/有漏/有错）；\n"
            "2. 漏了哪几处、改错了哪几处：指出位置 + 给正确写法；\n"
            "3. 全对就一句表扬，别啰嗦。200 字内，中文。")
        user = (f"课程步骤：{step.title}\n要做什么：{step.say}\n\n"
                f"目标 diff：\n{step.code}\n\n"
                f"文件：{path}\n文件现状（截取改动附近）：\n{snippet}")
        try:
            answer = ai.ask([{"role": "system", "content": sys_prompt},
                             {"role": "user", "content": user}],
                            timeout=90, max_tokens=600)
            payload = {"ok": True, "answer": answer}
        except ai.AIError as exc:
            payload = {"ok": False, "error": str(exc)}
        self.q.put(("check_edit", 0, payload))

    def _check_edit_finish(self, payload: dict) -> None:
        self._check_busy = False
        if not payload.get("ok"):
            self.home_status.configure(text=f"检验失败：{payload.get('error', '')}", fg=WARN)
            return
        win = getattr(self, "_check_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        win = tk.Toplevel(self.root)
        self._check_win = win
        win.title("🤖 检验结果")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"400x320+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        body = tk.Text(win, bg=CARD, fg="#E6E9EF", bd=0, highlightthickness=0,
                       wrap="char", padx=14, pady=12, font=self.f_small, height=7, width=1)
        body.pack(fill="both", expand=True, padx=16, pady=(14, 4))
        body.insert("1.0", str(payload["answer"]))
        body.configure(state="disabled")
        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=(0, 12))
        self._btn(bar, "去 AI 继续问", self.open_ai, "ghost").pack(side="left")
        self._btn(bar, "知道了", win.destroy, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        self.home_status.configure(text="检验完成，看结果窗口", fg=GREEN)

    def _draw_progress(self) -> None:
        self.progress.delete("all")
        cur = self._current()
        if not cur:
            return
        _, course, _ = cur
        width = self.progress.winfo_width() or (PANEL_W - 24)
        done = (self.step_index + 1) / max(1, course.count)
        self.progress.create_rectangle(0, 0, width, 3, fill="#20232C", outline="")
        self.progress.create_rectangle(0, 0, width * done, 3, fill=ACCENT, outline="")

    def next_step(self) -> None:
        cur = self._current()
        if not cur:
            return
        _, course, _ = cur
        if self.step_index < course.count - 1:
            self.step_index += 1
            self.render_step()
            self._remember()
        else:
            ws, course, _ = cur
            self.learning.mark_done(ws.id, course.id, self.step_index, course.count)
            self.status_lbl.configure(text="这一课走完了 🎉", fg=GREEN)
            self.show_finished()

    def prev_step(self) -> None:
        if self.step_index > 0:
            self.step_index -= 1
            self.render_step()
            self._remember()

    def _build_finished(self) -> None:
        self.finished = tk.Frame(self.body, bg=BG)
        wrap = tk.Frame(self.finished, bg=BG)
        wrap.pack(fill="both", expand=True, padx=18, pady=(20, 14))
        tk.Label(wrap, text="🎉", bg=BG, fg=TEXT,
                 font=("PingFang SC", 30)).pack(anchor="w")
        tk.Label(wrap, text="这一课走完了", bg=BG, fg=TEXT, anchor="w",
                 font=tkfont.Font(family="PingFang SC", size=17, weight="bold")
                 ).pack(fill="x", pady=(4, 2))
        self.finish_sub = tk.Label(wrap, text="", bg=BG, fg=MUTED, font=self.f_small,
                                   anchor="w", justify="left", wraplength=PANEL_W - 52)
        self.finish_sub.pack(fill="x", pady=(2, 16))
        bar = tk.Frame(wrap, bg=BG)
        bar.pack(fill="x")
        self.finish_back_btn = self._btn(bar, "返回列表", self._finish_back, "ghost")
        self.finish_back_btn.pack(side="left")
        self.finish_next_btn = self._btn(bar, "下一课 →", self._finish_next, "primary")
        self.finish_next_btn.pack(side="right")
        self.finish_note = tk.Label(wrap, text="", bg=BG, fg=MUTED, font=self.f_tiny,
                                    anchor="w", justify="left", wraplength=PANEL_W - 52)
        self.finish_note.pack(fill="x", pady=(14, 0))
        tk.Label(wrap, text="可以点左上角 ‹ 回列表；想重练，在课程详情里点「从头开始」。",
                 bg=BG, fg="#5F6775", font=self.f_tiny, anchor="w", justify="left",
                 wraplength=PANEL_W - 52).pack(fill="x", pady=(6, 0))

    def show_finished(self) -> None:
        cur = self._current()
        if not cur:
            return
        ws, course, _ = cur
        index = ws.courses.index(course)
        self._finish_index = index
        self.view = "finished"
        self.title_lbl.configure(text="完成")
        self.sub_lbl.configure(text=f"{ws.name} · {course.title}")
        if not self.back_btn.winfo_ismapped():
            self.back_btn.pack(side="left", padx=(0, 6), before=self.brand_lbl)
        self.ai_btn.pack_forget()
        self.mark_btn.pack_forget()
        self.context_btn.pack_forget()
        self.finish_sub.configure(text=f"《{course.title}》共 {course.count} 步，全部走完。")
        self._pet_cheer()
        nxt = ws.courses[index + 1] if index + 1 < len(ws.courses) else None
        if nxt:
            self.finish_next_btn.pack(side="right")
            self.finish_note.configure(text=f"下一课：{nxt.title} · {nxt.count} 步")
        else:
            self.finish_next_btn.pack_forget()
            self.finish_note.configure(text="这是这个模块的最后一课，去别的大类逛逛吧。")
        self._set_body(self.finished)
        self.root.after(30, self._fit_window)

    def _finish_back(self) -> None:
        self.show_courses(self.ws_index)

    def _finish_next(self) -> None:
        ws = self.workspaces[self.ws_index]
        index = getattr(self, "_finish_index", -1) + 1
        if 0 <= index < len(ws.courses):
            self.show_player(index, step=0)

    # ================= 搜索 =================

    def open_search(self) -> None:
        if self._search_win is not None:
            try:
                if self._search_win.winfo_exists():
                    self._search_win.lift()
                    self._search_entry.focus_set()
                    return
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title("搜索课程")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"380x470+{max(20, self.root.winfo_x() - 400)}+{max(30, self.root.winfo_y())}")
        self._search_win = win
        win.bind("<Destroy>", lambda e: self._search_closed(e, win))

        tk.Label(win, text="搜索课程", bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w").pack(fill="x", padx=16, pady=(14, 6))
        self._search_entry = tk.Entry(win, bg=CARD, fg=TEXT, insertbackground=TEXT, bd=0,
                                      highlightthickness=0, font=self.f_body)
        self._search_entry.pack(fill="x", padx=16, ipady=8)
        self._search_entry.bind("<KeyRelease>", lambda _e: self._search_update())
        self._search_entry.bind("<Return>", lambda _e: self._search_open_first())
        self._search_entry.bind("<Escape>", lambda _e: win.destroy())

        self._search_count = tk.Label(win, text="", bg=BG, fg=MUTED, font=self.f_tiny, anchor="w")
        self._search_count.pack(fill="x", padx=16, pady=(6, 2))

        wrap = tk.Frame(win, bg=BG)
        wrap.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._search_canvas, self._search_inner = self._scroll_area(wrap)
        self._search_canvas.pack(fill="both", expand=True)

        win.bind("<Escape>", lambda _e: win.destroy())
        self._search_entry.focus_set()
        win.after(80, lambda: self._search_entry.focus_force())
        self._search_update()

    def _search_closed(self, event, win) -> None:
        if event.widget is win:
            self._search_win = None

    def _search_update(self) -> None:
        if self._search_win is None:
            return
        query = self._search_entry.get().strip()
        results = library.search(self.workspaces, query)
        self._search_results = results
        for child in self._search_inner.winfo_children():
            child.destroy()

        total = sum(len(w.courses) for w in self.workspaces)
        if not query:
            self._search_count.configure(text=f"共 {total} 门课 · 输入课程名 / 模块名 / 标签")
            tk.Label(self._search_inner,
                     text="比如「材质」「Unity」「LangChain」",
                     bg=BG, fg="#5E6678", font=self.f_small).pack(padx=10, pady=10, anchor="w")
            return
        if not results:
            self._search_count.configure(text="0 个结果")
            tk.Label(self._search_inner, text="没找到，换个词试试", bg=BG, fg=MUTED,
                     font=self.f_small).pack(padx=10, pady=10)
            return

        self._search_count.configure(text=f"{len(results)} 个结果 · 回车打开第一条")
        index = {id(ws): i for i, ws in enumerate(self.workspaces)}
        for ws, course in results:
            wi = index.get(id(ws), 0)
            ci = ws.courses.index(course)
            self._row(self._search_inner, "", course.title, f"{ws.name} · {course.subtitle}",
                      f"{course.count} 步",
                      lambda wi=wi, ci=ci: self._search_open(wi, ci))

    def _search_open_first(self) -> None:
        if not self._search_results:
            return
        ws, course = self._search_results[0]
        index = {id(w): i for i, w in enumerate(self.workspaces)}
        self._search_open(index.get(id(ws), 0), ws.courses.index(course))

    def _search_open(self, ws_index: int, course_index: int) -> None:
        if self._search_win is not None:
            try:
                self._search_win.destroy()
            except tk.TclError:
                pass
            self._search_win = None
        self.ws_index = ws_index
        ws = self.workspaces[ws_index]
        self.current_category = ws.category or library.DEFAULT_CATEGORY
        self.show_player(course_index, 0)

    # ================= 详解弹窗 =================

    def _insert_inline(self, widget: tk.Text, text: str, base: tuple | None = None) -> None:
        for part in TOKEN.split(text):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                widget.insert("end", part[2:-2], "b")
            elif part.startswith("`") and part.endswith("`"):
                payload = part[1:-1]
                tag = f"cp{getattr(self, '_copy_seq', 0)}"
                self._copy_seq = getattr(self, "_copy_seq", 0) + 1
                widget.insert("end", payload, ("code", tag))
                self._copy_payloads = getattr(self, "_copy_payloads", {})
                self._copy_payloads[tag] = payload
            else:
                widget.insert("end", part, base or ())

    def _render_prose(self, widget: tk.Text, text: str) -> None:
        """把 `## 标题`、`- 列表`、**加粗**、`代码` 渲染到 Text 里。"""
        for raw in text.splitlines():
            line = raw.rstrip()
            if not line:
                widget.insert("end", "\n")
            elif line.startswith("## "):
                widget.insert("end", line[3:].strip() + "\n", "h")
            elif line.startswith(("- ", "* ")):
                widget.insert("end", "· ", "bullet")
                self._insert_inline(widget, line[2:].strip(), ("bullet",))
                widget.insert("end", "\n", "bullet")
            else:
                self._insert_inline(widget, line)
                widget.insert("end", "\n")

    def _pet_cheer(self) -> None:
        for pet in (getattr(self, "pet_head", None), getattr(self, "pet_pill", None)):
            if pet is not None:
                pet.cheer()

    # ================= 课程表（求职冲刺） =================

    def _plan_iter(self):
        by_name = {w.name: w for w in self.workspaces}
        for stage in plan.stages():
            for item in (stage.get("items") or []):
                if not isinstance(item, dict):
                    continue
                ws = by_name.get(item.get("ws") or "")
                # todo 项生成后（into/course 对应的课已存在）自动变成可点课程
                if ws is None and item.get("into"):
                    ws = by_name.get(item.get("into") or "")
                course = None
                if ws is not None and item.get("course"):
                    course = next((c for c in ws.courses if c.id == item.get("course")), None)
                yield stage, item, ws, course

    def _plan_next(self):
        pending_todo = None
        for stage, item, ws, course in self._plan_iter():
            if course is None:
                if pending_todo is None:
                    pending_todo = (stage, item)
                continue
            if not self.learning.get(ws.id, course.id).get("done"):
                return ("course", stage, item, ws, course)
        if pending_todo is not None:
            return ("todo", pending_todo[0], pending_todo[1], None, None)
        return ("done", None, None, None, None)

    def _plan_todo_count(self) -> int:
        return sum(1 for _s, _i, _w, c in self._plan_iter() if c is None)

    def _plan_today_steps(self) -> int:
        today = date.today().isoformat()
        total = 0
        for w in self.workspaces:
            for c in w.courses:
                updated = self.learning.get(w.id, c.id).get("updated_at") or ""
                if updated[:10] == today:
                    total += 1
        return total

    def _plan_open(self, ws, course) -> None:
        self.show_courses(self.workspaces.index(ws))
        self.show_player(ws.courses.index(course))

    def _plan_go(self) -> None:
        kind, _stage, _item, ws, course = self._plan_next()
        if kind == "course":
            self._plan_open(ws, course)
        else:
            self.show_plan()

    def _plan_gen(self) -> None:
        """「生成今天这节」：调 DeepSeek 现写下一节课，代码实测后落盘。"""
        if self._gen_busy:
            return
        kind, stage, item, _ws, _course = self._plan_next()
        if kind != "todo":
            return
        todo = str(item.get("todo") or "").strip()
        into = str(item.get("into") or "").strip()
        course_id = str(item.get("course") or "").strip()
        if not todo or not into or not course_id:
            self.home_status.configure(text="这条课程表缺 into/course 信息，先改 plan.json", fg=WARN)
            return
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.home_status.configure(text=str(exc), fg=WARN)
            return
        self._gen_busy = True
        self._fill_home()
        self.home_status.configure(text="正在生成… DeepSeek 在写课（约 1~3 分钟），窗口还能继续用")
        args = (todo, into, course_id, stage.get("emoji") or "📚",
                item.get("category") or "编程基础", item.get("desc") or "")
        threading.Thread(target=self._gen_worker, args=args, daemon=True).start()

    def _gen_worker(self, todo: str, into: str, course_id: str,
                    emoji: str, category: str, desc: str) -> None:
        cmd = [sys.executable, str(BASE / "tools" / "gen_section.py"),
               "--todo", todo, "--into", into, "--course", course_id,
               "--emoji", emoji, "--category", category, "--desc", desc,
               "--max-tokens", "8000"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            out = (r.stdout or "").strip()
            try:
                payload = json.loads(out)
                if not isinstance(payload, dict):
                    payload = {"ok": False, "error": out[:300] or f"退出码 {r.returncode}"}
            except json.JSONDecodeError:
                payload = {"ok": False, "error": (r.stderr or out)[:300] or f"退出码 {r.returncode}"}
        except subprocess.TimeoutExpired:
            payload = {"ok": False, "error": "生成超时（>15 分钟），网络慢或模型卡了，再点一次试试"}
        except OSError as exc:
            payload = {"ok": False, "error": f"起不了生成进程：{exc}"}
        self.q.put(("gen_section", 0, payload))

    def _gen_finish(self, payload: dict) -> None:
        self._gen_busy = False
        if payload.get("ok"):
            self.reload_library()
            self.home_status.configure(text=f"✓ {payload.get('msg', '生成完成')} —— 点「开始学习」", fg=GREEN)
        else:
            self._fill_home()
            self.home_status.configure(text=f"生成失败：{payload.get('error', '')}", fg=WARN)

    def _teacher_context(self) -> str:
        goal = plan.goal()
        kind, stage, item, ws, course = self._plan_next()
        if kind == "course":
            next_line = f"下一步：继续《{course.title}》（{ws.name}）"
        elif kind == "todo":
            next_line = f"课程表里下一步是待生成主题：「{item.get('todo', '')}」"
        else:
            next_line = "课程表已全部完成"
        by_name = {w.name: w for w in self.workspaces}
        stage_lines = []
        for st in plan.stages():
            done = total = 0
            for it in (st.get("items") or []):
                if not isinstance(it, dict):
                    continue
                total += 1
                ws2 = by_name.get(it.get("ws") or it.get("into") or "")
                if ws2 and it.get("course"):
                    c = next((c for c in ws2.courses if c.id == it.get("course")), None)
                    if c and self.learning.get(ws2.id, c.id).get("done"):
                        done += 1
            stage_lines.append(f"{st.get('emoji', '')} {st.get('title', '')}：{done}/{total} 完成")
        body = [goal, next_line, "", "课程表进度："] + stage_lines
        n = notes.read(600)
        p = profile.text(400)
        if n:
            body += ["", "学员最近的笔记：", n]
        if p:
            body += ["", "学员画像：", p]
        body.append(f"今天已学 {self._plan_today_steps()} 步")
        return "\n".join(body)

    def _ask_teacher(self) -> None:
        if self._teacher_busy:
            return
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.home_status.configure(text=str(exc), fg=WARN)
            return
        self._teacher_busy = True
        self.home_status.configure(text="老师在想…（几秒钟）", fg=MUTED)
        threading.Thread(target=self._teacher_worker, daemon=True).start()

    def _teacher_worker(self) -> None:
        sys_prompt = (
            "你是陪练学员的一对一老师。学员不知道今天该学什么，基于给定情况给一个明确建议：\n"
            "1. 第一句直接说「今天就学《X》」（优先从课程表里挑，可以是待生成主题）；\n"
            "2. 一句理由（结合他的画像、笔记、面试倒计时）；\n"
            "3. 最后一句给个可选项（如果他对别的突然感兴趣）。\n"
            "共 3~4 句、80 字内，语气鼓励、带点幽默，不要客套。")
        try:
            answer = ai.ask([{"role": "system", "content": sys_prompt},
                             {"role": "user", "content": self._teacher_context()}],
                            timeout=60, max_tokens=400)
            payload = {"ok": True, "answer": answer}
        except ai.AIError as exc:
            payload = {"ok": False, "error": str(exc)}
        self.q.put(("teacher", 0, payload))

    def _teacher_finish(self, payload: dict) -> None:
        self._teacher_busy = False
        if payload.get("ok"):
            self._teacher_dialog(str(payload["answer"]))
        else:
            self.home_status.configure(text=f"老师暂时不在：{payload.get('error', '')}", fg=WARN)

    def _teacher_dialog(self, answer: str) -> None:
        win = getattr(self, "_teacher_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        win = tk.Toplevel(self.root)
        self._teacher_win = win
        win.title("🧑‍🏫 老师的建议")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"400x300+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        body = tk.Text(win, bg=CARD, fg="#E6E9EF", bd=0, highlightthickness=0,
                       wrap="char", padx=14, pady=12, font=self.f_small, height=6, width=1)
        body.pack(fill="both", expand=True, padx=16, pady=(14, 4))
        body.insert("1.0", answer)
        body.configure(state="disabled")
        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=(0, 12))
        self._btn(bar, "再问一次", self._ask_teacher, "ghost").pack(side="left")
        self._btn(bar, "打开课程表", self.show_plan, "ghost").pack(side="right", padx=(8, 0))
        self._btn(bar, "就学这个", self._plan_go, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())

    def _ask_clear_hint(self) -> None:
        try:
            if self._ask_input.get("1.0", "end-1c").strip() == "对老师说：随便给我上课，或者我想学…":
                self._ask_input.delete("1.0", "end")
        except (tk.TclError, AttributeError):
            pass

    def _classify_teacher_input(self, text: str) -> dict:
        """把自然语言要求分成：teacher（随便学）/ todo（生成课程表主题）/
        course（已有课）/ generate（心血来潮生成）。纯函数，方便单测。"""
        t = text.strip()
        if not t:
            return {"kind": "empty"}
        if any(k in t for k in ("随便", "不知道学什么", "推荐", "学什么好", "没方向")):
            return {"kind": "teacher"}
        q_raw = t
        for pfx in ("我想学习", "我想学", "想学", "我要学", "教我", "给我讲", "帮我学",
                    "我想了解", "想了解", "学一下"):
            if q_raw.startswith(pfx):
                q_raw = q_raw[len(pfx):].lstrip("：: ").strip()
                break
        q = locator.norm(q_raw)
        # 1) 课程表里还没写的主题
        best_todo, best_ts, best_stage = None, 0.0, None
        for stage, item, _ws, course in self._plan_iter():
            if course is None and item.get("todo"):
                s = locator.score(q, locator.norm(str(item["todo"])))
                if s > best_ts:
                    best_ts, best_todo, best_stage = s, item, stage
        if best_todo is not None and best_ts >= 0.45:
            return {"kind": "todo", "stage": best_stage, "item": best_todo}
        # 2) 已有的课（标题匹配优先；模块名匹配时挑该模块第一门没学完的）
        best_c, best_cs, best_ws = None, 0.0, None
        for ws in self.workspaces:
            ws_score = locator.score(q, locator.norm(ws.name))
            for c in ws.courses:
                s = max(locator.score(q, locator.norm(c.title)), ws_score * 0.95)
                if s > best_cs:
                    best_cs, best_c, best_ws = s, c, ws
        if best_c is not None and best_cs >= 0.45:
            if locator.score(q, locator.norm(best_ws.name)) >= locator.score(
                    q, locator.norm(best_c.title)):
                # 靠模块名命中：挑这门没学完的课
                for c in best_ws.courses:
                    if not self.learning.get(best_ws.id, c.id).get("done"):
                        best_c = c
                        break
            return {"kind": "course", "ws": best_ws, "course": best_c}
        return {"kind": "generate", "topic": t}

    def _teacher_send(self, _event=None) -> None:
        text = self._ask_input.get("1.0", "end-1c").strip()
        if not text or text.startswith("对老师说"):
            return
        self._ask_input.delete("1.0", "end")
        res = self._classify_teacher_input(text)
        if res["kind"] == "empty":
            return
        if res["kind"] == "teacher":
            self._ask_teacher()
        elif res["kind"] == "todo":
            self._gen_todo_item(res["stage"], res["item"])
        elif res["kind"] == "course":
            self._offer_course(res["ws"], res["course"])
        else:
            self._offer_generate(res["topic"])

    def _gen_todo_item(self, stage: dict, item: dict) -> None:
        """生成课程表里指定的待写主题（和「生成今天这节」同一套流程）。"""
        todo = str(item.get("todo") or "").strip()
        into = str(item.get("into") or "").strip()
        course_id = str(item.get("course") or "").strip()
        if not todo or not into or not course_id or self._gen_busy:
            self.home_status.configure(text="这条课程表缺 into/course 信息，先改 plan.json", fg=WARN)
            return
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.home_status.configure(text=str(exc), fg=WARN)
            return
        self._gen_busy = True
        self.home_status.configure(text=f"老师正在写《{todo}》…（约 1~3 分钟，窗口还能用）", fg=MUTED)
        threading.Thread(target=self._gen_worker,
                         args=(todo, into, course_id, stage.get("emoji") or "📚",
                               item.get("category") or "编程基础", item.get("desc") or ""),
                         daemon=True).start()

    def _offer_course(self, ws, course) -> None:
        win = tk.Toplevel(self.root)
        win.title("找到了这门课")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"380x220+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        percent = self._course_percent(ws, course)
        tk.Label(win, text=f"《{course.title}》", bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w", justify="left", wraplength=330).pack(fill="x", padx=16, pady=(14, 2))
        tk.Label(win, text=f"{ws.name} · 共 {course.count} 步 · 已学 {percent}%",
                 bg=BG, fg=MUTED, font=self.f_tiny, anchor="w").pack(fill="x", padx=16)
        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 0))

        def start() -> None:
            win.destroy()
            self.ws_index = self.workspaces.index(ws)
            self.show_player(ws.courses.index(course))

        self._btn(bar, "换一门", self._ask_teacher, "ghost").pack(side="left")
        self._btn(bar, "开始学习", start, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())

    def _offer_generate(self, topic: str) -> None:
        win = tk.Toplevel(self.root)
        win.title("老师现场写课")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"400x240+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        tk.Label(win, text=f"没找到现成的《{topic}》。", bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w", justify="left", wraplength=350).pack(fill="x", padx=16, pady=(14, 2))
        tk.Label(win, text="老师可以当场写一门实操小课放进「随心学」（约 1~3 分钟），"
                           "不打断主线课程表。", bg=BG, fg=MUTED, font=self.f_tiny,
                 anchor="w", justify="left", wraplength=350).pack(fill="x", padx=16)
        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 0))

        def generate() -> None:
            win.destroy()
            self._generate_topic(topic)

        self._btn(bar, "问老师推荐", self._ask_teacher, "ghost").pack(side="left")
        self._btn(bar, "生成这门课", generate, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())

    def _generate_topic(self, topic: str) -> None:
        """心血来潮：当场生成一门课，放进「学习随想」，不打断主线。"""
        if self._gen_busy:
            return
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.home_status.configure(text=str(exc), fg=WARN)
            return
        profile.record("interests", topic)
        notes.append(topic, "心血来潮")
        self._gen_busy = True
        course_id = "whim-" + time.strftime("%m%d%H%M")
        self.home_status.configure(text=f"老师正在为你写《{topic}》…（约 1~3 分钟，窗口还能用）",
                                   fg=MUTED)
        threading.Thread(target=self._gen_worker,
                         args=(topic, "学习随想", course_id, "💡", "随心学", f"心血来潮：{topic}"),
                         daemon=True).start()

    def _start_patch(self, cur, note_text: str) -> None:
        """学员在课程里记了一笔：让 AI 当场补课，插到当前步后面。"""
        if self._patch_busy:
            self.home_status.configure(text="已记下 ✓ 上一处补课还在生成，这条下次会一起参考", fg=MUTED)
            return
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.home_status.configure(text=f"已记下 ✓ 补课跳过：{exc}", fg=WARN)
            return
        ws, course, _step = cur
        self._patch_busy = True
        self.home_status.configure(text="已记下 ✓ AI 正在补课（约 1 分钟），先继续往下学，好了我会说", fg=MUTED)
        threading.Thread(target=self._patch_worker,
                         args=(ws.name, course.id, self.step_index + 1, note_text),
                         daemon=True).start()

    def _patch_worker(self, ws_name: str, course_id: str, at: int, note_text: str) -> None:
        """让 AI 分析笔记：当场补课 + 判断是否要重构后续（先提案，不落盘）。"""
        cmd = [sys.executable, str(BASE / "tools" / "gen_section.py"), "--propose",
               "--into", ws_name, "--course", course_id, "--at", str(at), "--note", note_text]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            out = (r.stdout or "").strip()
            try:
                payload = json.loads(out)
                if not isinstance(payload, dict):
                    payload = {"ok": False, "error": out[:300] or f"退出码 {r.returncode}"}
            except json.JSONDecodeError:
                payload = {"ok": False, "error": (r.stderr or out)[:300] or f"退出码 {r.returncode}"}
        except subprocess.TimeoutExpired:
            payload = {"ok": False, "error": "分析超时（>10 分钟），稍后再记一条试试"}
        except OSError as exc:
            payload = {"ok": False, "error": f"起不了生成进程：{exc}"}
        payload["into"] = ws_name
        payload["course"] = course_id
        payload["note"] = note_text
        self.q.put(("patch", 0, payload))

    def _propose_finish(self, payload: dict) -> None:
        self._patch_busy = False
        if not payload.get("ok"):
            self.home_status.configure(
                text=f"补课失败：{payload.get('error', '')}（笔记已记下，下次生成会参考）", fg=WARN)
            return
        if payload.get("proposal"):
            self._proposal_dialog(payload)
        else:
            self._launch_apply(payload, include_proposal=False)

    def _proposal_dialog(self, payload: dict) -> None:
        proposal = payload.get("proposal") or {}
        win = getattr(self, "_prop_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        win = tk.Toplevel(self.root)
        self._prop_win = win
        win.title("🧑‍🏫 老师建议调整课程后续")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"430x520+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)

        tk.Label(win, text="基于你刚记的这一笔，老师建议：", bg=BG, fg=TEXT,
                 font=self.f_title, anchor="w", justify="left").pack(fill="x", padx=18, pady=(14, 4))
        tk.Label(win, text=str(proposal.get("summary") or ""), bg=BG, fg="#E6E9EF",
                 font=self.f_small, anchor="w", justify="left", wraplength=390
                 ).pack(fill="x", padx=18, pady=(0, 2))
        reason = str(proposal.get("reason") or "")
        if reason:
            tk.Label(win, text=f"理由：{reason}", bg=BG, fg=MUTED, font=self.f_tiny,
                     anchor="w", justify="left", wraplength=390).pack(fill="x", padx=18)
        tail = [s for s in (proposal.get("new_tail") or []) if isinstance(s, dict)]
        body = tk.Text(win, bg=CODE_BG, fg="#D5D9E2", bd=0, highlightthickness=0,
                       wrap="char", padx=12, pady=10, font=self.f_small, height=8, width=1)
        body.pack(fill="both", expand=True, padx=18, pady=(10, 4))
        lines = [f"将当前步之后的 {len(tail)} 步整体换成：", ""]
        lines.extend(f"{i + 1}. {s.get('title', '')}" for i, s in enumerate(tail[:8]))
        rest = [str(x) for x in (proposal.get("rest_map") or []) if str(x).strip()]
        if rest:
            lines.append("")
            lines.append(f"课程地图更新为：{'、'.join(rest[:6])}")
        lines.append("")
        lines.append("（已有的进度不受影响，改的是后面的内容）")
        body.insert("1.0", "\n".join(lines))
        body.configure(state="disabled")

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=18, pady=12)
        self._btn(bar, "仅记笔记", lambda: self._decline(payload), "quiet").pack(side="left")
        self._btn(bar, "只补课", lambda: self._launch_apply(payload, include_proposal=False),
                  "ghost").pack(side="right", padx=(8, 0))
        self._btn(bar, "应用改动", lambda: self._launch_apply(payload, include_proposal=True),
                  "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: self._decline(payload))

    def _decline(self, payload: dict) -> None:
        win = getattr(self, "_prop_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        self._prop_win = None
        self.home_status.configure(text="已记下 ✓ 课程保持原样", fg=GREEN)

    def _launch_apply(self, payload: dict, include_proposal: bool) -> None:
        win = getattr(self, "_prop_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        self._prop_win = None
        if self._patch_busy:
            return
        plan = {
            "into": payload.get("into"),
            "course": payload.get("course"),
            "patch": payload.get("patch") or [],
            "patch_at": payload.get("patch_at") or 1,
            "proposal": payload.get("proposal") if include_proposal else None,
            "note": payload.get("note") or "",
        }
        plan_path = BASE / ".cache" / "apply-plan.json"
        try:
            plan_path.parent.mkdir(parents=True, exist_ok=True)
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            self.home_status.configure(text=f"方案没存上：{exc}", fg=WARN)
            return
        self._patch_busy = True
        self.home_status.configure(text="正在应用改动…", fg=MUTED)
        threading.Thread(target=self._apply_worker, args=(plan_path,), daemon=True).start()

    def _apply_worker(self, plan_path) -> None:
        cmd = [sys.executable, str(BASE / "tools" / "gen_section.py"), "--apply",
               "--plan", str(plan_path)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            out = (r.stdout or "").strip()
            try:
                payload = json.loads(out)
                if not isinstance(payload, dict):
                    payload = {"ok": False, "error": out[:300] or f"退出码 {r.returncode}"}
            except json.JSONDecodeError:
                payload = {"ok": False, "error": (r.stderr or out)[:300] or f"退出码 {r.returncode}"}
        except subprocess.TimeoutExpired:
            payload = {"ok": False, "error": "应用超时（>5 分钟）"}
        except OSError as exc:
            payload = {"ok": False, "error": f"起不了进程：{exc}"}
        try:
            plan_path.unlink(missing_ok=True)
        except OSError:
            pass
        self.q.put(("apply", 0, payload))

    def _apply_finish(self, payload: dict) -> None:
        self._patch_busy = False
        cur = self._current()
        keep = (cur[0].id, cur[1].id, self.step_index) if cur is not None else None
        if payload.get("ok"):
            self.reload_library()
            if keep is not None:
                ws_id, course_id, step_idx = keep
                for i, w in enumerate(self.workspaces):
                    if w.id != ws_id:
                        continue
                    for j, c in enumerate(w.courses):
                        if c.id == course_id:
                            self.ws_index = i
                            self.show_player(j, step=min(step_idx, c.count - 1))
                            break
                    break
            self.home_status.configure(
                text=f"✓ {payload.get('msg', '改好了')} —— 点「下一步」接着学", fg=GREEN)
        else:
            self.home_status.configure(
                text=f"应用失败：{payload.get('error', '')}（课程保持原样，笔记还在）", fg=WARN)

    def _plan_card(self, parent) -> None:
        kind, stage, item, ws, course = self._plan_next()
        card = tk.Frame(parent, bg=CARD)
        card.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(card, text="📅 今天学什么", bg=CARD, fg=TEXT, anchor="w",
                 font=tkfont.Font(family="PingFang SC", size=12, weight="bold")
                 ).pack(fill="x", padx=12, pady=(10, 0))
        goal_text = plan.goal()
        if goal_text:
            tk.Label(card, text=goal_text, bg=CARD, fg=MUTED, font=self.f_tiny, anchor="w",
                     justify="left", wraplength=PANEL_W - 64).pack(fill="x", padx=12, pady=(2, 0))
        if kind == "course":
            tk.Label(card, text=f"{stage['emoji']} {stage['title']}", bg=CARD, fg=ACCENT,
                     font=self.f_tiny, anchor="w").pack(fill="x", padx=12, pady=(6, 0))
            saved = self.learning.get(ws.id, course.id)
            verb = "继续" if saved.get("step", 0) > 0 else "开始"
            percent = self._course_percent(ws, course)
            tk.Label(card, text=f"下一步：{verb}《{course.title}》\n{ws.name} · 已完成 {percent}%",
                     bg=CARD, fg="#E6E9EF", font=self.f_body, anchor="w", justify="left",
                     wraplength=PANEL_W - 64).pack(fill="x", padx=12, pady=(2, 8))
        elif kind == "todo":
            tk.Label(card, text=f"主线课都学完了，下一件事：\n生成「{item.get('todo', '')}」",
                     bg=CARD, fg="#E6E9EF", font=self.f_body, anchor="w", justify="left",
                     wraplength=PANEL_W - 64).pack(fill="x", padx=12, pady=(8, 8))
        else:
            tk.Label(card, text="课程表全部完成 🎉 去项目冲刺和面试刷题吧！",
                     bg=CARD, fg="#E6E9EF", font=self.f_body, anchor="w", justify="left",
                     wraplength=PANEL_W - 64).pack(fill="x", padx=12, pady=(8, 8))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", padx=12, pady=(0, 4))
        if self._gen_busy:
            tk.Label(row, text="⏳ 生成中… DeepSeek 在写课（约 1~3 分钟）",
                     bg=CARD, fg=ACCENT, font=self.f_tiny, anchor="w").pack(side="left")
        elif kind == "todo":
            self._btn(row, "生成今天这节", self._plan_gen, "primary").pack(side="left")
            self._btn(row, "打开课程表", self.show_plan, "ghost").pack(side="left", padx=(8, 0))
        else:
            self._btn(row, "开始学习" if kind == "course" else "打开课程表", self._plan_go,
                      "primary").pack(side="left")
            self._btn(row, "课程表 →", self.show_plan, "ghost").pack(side="left", padx=(8, 0))
        foot = tk.Frame(card, bg=CARD)
        foot.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(foot, text=f"待生成 {self._plan_todo_count()} 门 · 今天已学 {self._plan_today_steps()} 步",
                 bg=CARD, fg="#5F6775", font=self.f_tiny, anchor="w",
                 wraplength=PANEL_W - 120).pack(side="left")
        teach = tk.Label(foot, text="问老师 ▸" if not self._teacher_busy else "老师在想…",
                         bg=CARD, fg=ACCENT, font=self.f_tiny, cursor="pointinghand")
        teach.pack(side="right")
        teach.bind("<Button-1>", lambda _e: self._ask_teacher())

    def _build_plan(self) -> None:
        self.plan = tk.Frame(self.body, bg=BG)
        self.plan_list = tk.Frame(self.plan, bg=BG)
        self.plan_list.pack(fill="both", expand=True, pady=(6, 0))
        self.plan_status = tk.Label(self.plan, text="", bg=BG, fg=MUTED, font=self.f_tiny,
                                    anchor="w", wraplength=PANEL_W - 24)
        self.plan_status.pack(side="bottom", fill="x", padx=12, pady=(4, 2))

    def _fill_plan(self) -> None:
        for child in self.plan_list.winfo_children():
            child.destroy()
        canvas, inner = self._scroll_area(self.plan_list)
        canvas.pack(fill="both", expand=True)
        tk.Label(inner, text=f"{plan.goal()} · 每天约 {plan.minutes_per_day()} 分钟",
                 bg=BG, fg=MUTED, font=self.f_tiny, anchor="w", justify="left",
                 wraplength=PANEL_W - 24).pack(fill="x", padx=12, pady=(2, 4))
        by_name = {w.name: w for w in self.workspaces}
        for stage in plan.stages():
            done = total = 0
            rows = []
            for item in (stage.get("items") or []):
                if not isinstance(item, dict):
                    continue
                ws = by_name.get(item.get("ws") or "")
                course = next((c for c in ws.courses if c.id == item.get("course")), None) if ws else None
                rows.append((item, ws, course))
                total += 1
                if course is not None and self.learning.get(ws.id, course.id).get("done"):
                    done += 1
            percent = int(round(done / total * 100)) if total else 0
            self._row(inner, stage.get("emoji", ""), stage.get("title", ""),
                      f"{done}/{total} 门", f"{percent}%", None)
            for item, ws, course in rows:
                line = tk.Frame(inner, bg=BG)
                line.pack(fill="x", padx=22, pady=(0, 3))
                if course is None:
                    tk.Label(line, text=f"· 待生成：{item.get('todo', '')}", bg=BG, fg=MUTED,
                             font=self.f_tiny, anchor="w", justify="left",
                             wraplength=PANEL_W - 120).pack(side="left", fill="x", expand=True)
                    copy_lbl = tk.Label(line, text="复制指令", bg="#24304A", fg="#9FC2FF",
                                        font=self.f_tiny, padx=6, pady=1, cursor="pointinghand")
                    copy_lbl.pack(side="right")
                    copy_lbl.bind("<Button-1>", lambda e, t=item.get("todo", ""), w=copy_lbl:
                                  self._plan_copy_todo(t, w))
                else:
                    saved = self.learning.get(ws.id, course.id)
                    meta = "100% ✓" if saved.get("done") else f"{self._course_percent(ws, course)}%"
                    tk.Label(line, text=f"· {course.title}", bg=BG, fg="#D5D9E2",
                             font=self.f_tiny, anchor="w", justify="left",
                             wraplength=PANEL_W - 120).pack(side="left", fill="x", expand=True)
                    tk.Label(line, text=meta, bg=BG, fg=MUTED, font=self.f_tiny
                             ).pack(side="right", padx=(4, 0))
                    for wgt in line.winfo_children():
                        wgt.bind("<Button-1>", lambda e, ws=ws, c=course: self._plan_open(ws, c))
        self.root.update_idletasks()
        canvas.configure(height=min(max(120, inner.winfo_reqheight()), 420))
        self.plan_status.configure(
            text="点课程开始学；「复制指令」会把生成这课的提示词放进剪贴板，粘给 DSH。")

    def _plan_copy_todo(self, topic: str, widget) -> None:
        text = (f"加载 skill `coach-course-author`。\n"
                f"我要学「{topic}」。我已有 10 年 Java 后端经验，跳过基础语法，"
                "直接讲架构、原理、选型、生产实践和坑。"
                "先按阶段 0~5 走（立项 → 调研 → 对标 → 知识点 → 课程地图），"
                "出课程地图给我确认，再一门一门生成课程放进 workspaces/ 对应模块（记得写 category），"
                "每段代码自己跑过。")
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        widget.configure(text="已复制 ✓")
        self.root.after(1500, lambda: widget.winfo_exists() and widget.configure(text="复制指令"))

    def show_plan(self) -> None:
        self.view = "plan"
        self.title_lbl.configure(text="课程表")
        self.sub_lbl.configure(text=plan.goal() or "求职冲刺")
        if not self.back_btn.winfo_ismapped():
            self.back_btn.pack(side="left", padx=(0, 6), before=self.brand_lbl)
        self.ai_btn.pack_forget()
        self.mark_btn.pack_forget()
        self.context_btn.pack_forget()
        self._fill_plan()
        self._set_body(self.plan)
        self.root.after(30, self._fit_window)

    def _whim(self) -> None:
        win = getattr(self, "_whim_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            win.focus_force()
            return
        win = tk.Toplevel(self.root)
        self._whim_win = win
        win.title("心血来潮 · 想学就学")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"430x300+{max(20, self.root.winfo_x() - 450)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        tk.Label(win, text="突然对什么感兴趣？", bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w").pack(fill="x", padx=18, pady=(14, 2))
        tk.Label(win, text="写下来，老师当场给你写一门小课，放进「随心学」模块。\n"
                           "主线课程表不受影响，随时回来接着学。约 1~3 分钟。",
                 bg=BG, fg=MUTED, font=self.f_tiny, anchor="w", justify="left",
                 wraplength=390).pack(fill="x", padx=18, pady=(0, 6))
        entry = tk.Text(win, bg=CODE_BG, fg="#D5D9E2", bd=0, highlightthickness=0, wrap="char",
                        padx=12, pady=10, font=self.f_small, height=4, width=1)
        entry.pack(fill="x", padx=18, pady=(4, 8))
        entry.focus_set()
        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 14))
        hint = tk.Label(bar, text="", bg=BG, fg=WARN, font=self.f_tiny)
        hint.pack(side="left")

        def generate() -> None:
            topic = entry.get("1.0", "end-1c").strip()
            if not topic:
                hint.configure(text="先写一句想学什么")
                return
            if self._gen_busy:
                hint.configure(text="上一门还在生成，稍等")
                return
            win.destroy()
            self._whim_win = None
            self._generate_topic(topic)

        self._btn(bar, "取消", win.destroy, "quiet").pack(side="right", padx=(8, 0))
        self._btn(bar, "生成这门课", generate, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Command-Return>", lambda _e: generate())

    def open_notes(self) -> None:
        """随手记：想学什么 / 卡在哪，写下来，生成下一节时参考。"""
        win = getattr(self, "_notes_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            win.focus_force()
            return
        win = tk.Toplevel(self.root)
        self._notes_win = win
        win.title("随手记 · 想学什么")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"420x420+{max(20, self.root.winfo_x() + PANEL_W + 16)}+{max(30, self.root.winfo_y())}")
        win.protocol("WM_DELETE_WINDOW", win.destroy)

        cur = self._current()
        if cur is not None:
            ws, course, _step = cur
            tip = f"会记进《{course.title}》的反馈，也会进总笔记——\n下次生成下一节时都会参考。"
        else:
            tip = "记进总笔记：生成新课时会读它，把课程重心往你的想法上调。"
        tk.Label(win, text=tip, bg=BG, fg=MUTED, font=self.f_tiny, anchor="w",
                 justify="left").pack(fill="x", padx=18, pady=(14, 6))

        entry = tk.Text(win, bg=CODE_BG, fg="#D5D9E2", bd=0, highlightthickness=0,
                        wrap="char", padx=12, pady=10, font=self.f_small, height=6, width=1)
        entry.pack(fill="x", padx=18, pady=(0, 4))
        entry.focus_set()

        patch_var = tk.BooleanVar(value=True)
        if cur is not None:
            cb = tk.Checkbutton(win, text="🤖 让 AI 现场调整课程：在当前这一步后面补讲+练习（约 1 分钟）",
                                variable=patch_var, bg=BG, fg=MUTED, selectcolor=CARD,
                                activebackground=BG, activeforeground=TEXT,
                                font=self.f_tiny, anchor="w", justify="left",
                                wraplength=370)
            cb.pack(fill="x", padx=18, pady=(0, 2))

        recent = notes.read(max_chars=1200)
        if recent:
            tk.Label(win, text="最近的笔记", bg=BG, fg=MUTED, font=self.f_tiny,
                     anchor="w").pack(fill="x", padx=18, pady=(6, 0))
            prev = tk.Text(win, bg=BG, fg="#8A93A6", bd=0, highlightthickness=0,
                           wrap="char", padx=12, pady=8, font=self.f_tiny, height=5, width=1)
            prev.pack(fill="x", padx=18, pady=(2, 0))
            prev.insert("1.0", recent)
            prev.configure(state="disabled")

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=18, pady=12)
        hint = tk.Label(bar, text="", bg=BG, fg=GREEN, font=self.f_tiny)
        hint.pack(side="left")

        def save() -> None:
            text = entry.get("1.0", "end-1c").strip()
            if not text:
                return
            context = ""
            if cur is not None:
                ws, course, _step = cur
                context = f"《{course.title}》第 {self.step_index + 1} 步"
            try:
                notes.append(text, context)
                self._note_preference(text)
                if cur is not None:
                    self._note_feedback(text, "笔记")
                win.destroy()
                self._notes_win = None
                if cur is not None and patch_var.get():
                    self._start_patch(cur, text)
                else:
                    self.home_status.configure(text="已记下 ✓ 下次生成课程会参考", fg=GREEN)
            except OSError as exc:
                hint.configure(text=f"没存上：{exc}", fg=WARN)

        self._btn(bar, "取消", win.destroy, "quiet").pack(side="right", padx=(8, 0))
        self._btn(bar, "保存", save, "primary").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Command-Return>", lambda _e: save())

    def _copy_to_clip(self, text: str, hint=None) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        if hint is not None:
            hint.configure(text="已复制 ✓")

    def _note_preference(self, text: str) -> None:
        """从笔记里识别喜好，记进学员画像（以后所有生成都参考）。"""
        t = " ".join(text.strip().split())
        if t.startswith("不喜欢"):
            profile.record("dislikes", t[3:].lstrip("：:").strip())
        elif t.startswith("喜欢"):
            profile.record("likes", t[2:].lstrip("：:").strip())
        elif t.startswith("感兴趣"):
            profile.record("interests", t[3:].lstrip("：:").strip())
        elif t.startswith(("想学", "想了解")):
            profile.record("interests", t[2:].lstrip("：:").strip())
        elif t.startswith(("薄弱", "不熟", "不会")):
            profile.record("weak", t[2:].lstrip("：:").strip())

    def _note_feedback(self, text: str, kind: str = "提问") -> None:
        """把学员的提问/笔记记进 feedback 文件，下次「生成下一节」时带着走。"""
        cur = self._current()
        if cur is None:
            return
        _ws, course, _step = cur
        try:
            fpath = course.path.parent / "feedback" / f"{course.id}.md"
            fpath.parent.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M")
            with open(fpath, "a", encoding="utf-8") as fh:
                fh.write(f"\n## {stamp} · 第 {self.step_index + 1} 步 · {kind}\n{text}\n")
        except OSError:
            pass

    def _bulk_run(self) -> int:
        """从当前步起连续有多少步重复操作（练习步不算）。"""
        cur = self._current()
        if not cur:
            return 0
        _, course, step = cur
        if not step.bulk:
            return 0
        run = 0
        for s in course.steps[self.step_index:]:
            if s.bulk and not s.exercise:
                run += 1
            else:
                break
        return run

    def _render_bulk(self) -> None:
        run = self._bulk_run()
        if run <= 0:
            self.bulk_box.pack_forget()
            return
        cur = self._current()
        tip = cur[2].bulk_tip or "操作和上面一样"
        self.bulk_lbl.configure(text=f"接下来 {run} 步比较重复（{tip}）。要老师帮你跳过，"
                                      "快速进入下一步吗？")
        self.bulk_skip.configure(text=f"⏭️ 跳过这 {run} 步")
        if not self.bulk_box.winfo_ismapped():
            self.bulk_box.pack(fill="x", padx=0, pady=(6, 0), before=self.card)

    def _skip_bulk(self) -> None:
        cur = self._current()
        if not cur:
            return
        ws, course, _ = cur
        run = self._bulk_run()
        if run <= 0:
            return
        self.step_index += run
        self._remember()
        if self.step_index >= course.count:
            self.learning.mark_done(ws.id, course.id, course.count, course.count)
            self.status_lbl.configure(text="重复部分已跳过，这一课走完了 🎉", fg=GREEN)
            self.show_finished()
            return
        self.status_lbl.configure(
            text=f"⏭️ 已帮你跳过 {run} 步重复操作，直接到第 {self.step_index + 1} 步", fg=MUTED)
        self.render_step()

    def _detail_is_open(self) -> bool:
        win = getattr(self, "_detail_win", None)
        try:
            return win is not None and win.winfo_exists()
        except tk.TclError:
            return False

    def _close_detail(self) -> None:
        win = getattr(self, "_detail_win", None)
        self._detail_win = None
        self._detail_key = None
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        try:
            self.detail_btn.configure(
                text=getattr(self, "_detail_base", "详解 · 为什么这么做 ▸"))
        except tk.TclError:
            pass

    @staticmethod
    def _split_detail(text: str) -> list[tuple[str, str]]:
        """把详解拆成正文 / 代码块，顶部复制栏和正文渲染共用一份结果。"""
        blocks: list[tuple[str, str]] = []
        prose: list[str] = []
        code: list[str] = []
        in_code = False

        def flush(kind: str, lines: list[str]) -> None:
            if lines:
                blocks.append((kind, "\n".join(lines)))
            lines.clear()

        for raw in text.splitlines():
            line = raw.rstrip()
            if line.strip().startswith("```"):
                if in_code:
                    flush("code", code)
                    in_code = False
                else:
                    flush("prose", prose)
                    in_code = True
                continue
            (code if in_code else prose).append(line)
        flush("prose", prose)
        flush("code", code)
        return blocks

    def _show_detail(self) -> None:
        cur = self._current()
        if not cur:
            return
        _, course, step = cur
        if not step.detail:
            return
        key = (course.id, self.step_index)
        if self._detail_is_open() and getattr(self, "_detail_key", None) == key:
            self._close_detail()
            return
        self._close_detail()
        win = tk.Toplevel(self.root)
        win.title(f"{step.title} · 详解")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"440x560+{max(20, self.root.winfo_x() - 460)}+{max(30, self.root.winfo_y())}")

        blocks = self._split_detail(step.detail)
        codes = [content for kind, content in blocks if kind == "code"]
        prose_text = "\n".join(content for kind, content in blocks if kind == "prose")
        inline = re.findall(r"`([^`\n]+)`", prose_text)

        # 标题行：复制按钮就贴在窗口最上方，滚动正文时一直看得见
        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=18, pady=(12, 2))
        tk.Label(head, text=step.title, bg=BG, fg=TEXT, font=self.f_title, anchor="w",
                 justify="left", wraplength=240).pack(side="left", fill="x", expand=True)
        bar = tk.Frame(head, bg=BG)
        bar.pack(side="right", padx=(8, 0))

        def revert(widget: tk.Label, original: str) -> None:
            try:
                if widget.winfo_exists():
                    widget.configure(text=original)
            except tk.TclError:
                pass

        def copy_text(payload: str, widget: tk.Label, original: str) -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(payload)
            widget.configure(text="已复制 ✓")
            win.after(1400, lambda: revert(widget, original))

        if codes:
            main_text = "复制全部代码" if len(codes) > 1 else "复制代码"
            main_payload = "\n\n".join(codes)
        elif inline:
            main_text = "复制代码"
            main_payload = "\n".join(inline)
        else:
            main_text = "复制全文"
            main_payload = step.detail

        main_label = tk.Label(bar, text=main_text, bg="#24304A", fg="#9FC2FF",
                              font=self.f_tiny, padx=8, pady=3, cursor="pointinghand")
        main_label.pack(side="right")
        main_label.bind(
            "<Button-1>",
            lambda _e: copy_text(main_payload, main_label, main_text))

        if len(codes) > 1:
            for index, content in reversed(list(enumerate(codes, 1))):
                chip = tk.Label(bar, text=f" {index} ", bg="#1E2738", fg="#9FC2FF",
                                font=self.f_tiny, padx=4, pady=3, cursor="pointinghand")
                chip.pack(side="right", padx=(0, 6))
                chip.bind("<Button-1>",
                          lambda _e, c=content, w=chip, n=index:
                          copy_text(c, w, f" {n} "))

        tk.Label(win, text=f"{course.title} · 第 {self.step_index + 1} 步",
                 bg=BG, fg=MUTED, font=self.f_tiny, anchor="w").pack(fill="x", padx=18)

        outer = tk.Frame(win, bg=BG)
        outer.pack(fill="both", expand=True, padx=18, pady=(6, 6))
        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
        scroll = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=BG)
        holder = canvas.create_window((0, 0), window=inner, anchor="nw", width=380)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(holder, width=max(200, e.width)))

        def wheel(event) -> None:
            canvas.yview_scroll(-2 if event.delta > 0 else 2, "units")

        win.bind("<MouseWheel>", wheel)

        self._render_detail_blocks(inner, blocks)

        tk.Label(win, text="Esc 关闭", bg=BG, fg=MUTED, font=self.f_tiny).pack(pady=(0, 8))
        win.bind("<Escape>", lambda _e: self._close_detail())
        win.protocol("WM_DELETE_WINDOW", self._close_detail)
        self._detail_win = win
        self._detail_key = key
        try:
            self.detail_btn.configure(
                text=getattr(self, "_detail_open", "收起详解 ▾"))
        except tk.TclError:
            pass

    def _render_detail_blocks(self, parent: tk.Frame, blocks: list[tuple[str, str]]) -> None:
        """渲染正文和代码块；复制按钮由顶部固定栏负责。"""
        code_no = 0
        for kind, content in blocks:
            if kind == "prose":
                body = tk.Text(parent, bg=BG, fg="#D5D9E2", bd=0, highlightthickness=0,
                               wrap="char", font=self.f_small,
                               spacing1=2, spacing3=7, cursor="arrow", height=1)
                body.pack(fill="x", pady=(0, 6))
                body.tag_configure("h", font=tkfont.Font(family="PingFang SC", size=12,
                                                         weight="bold"),
                                   foreground="#FFFFFF", spacing1=12, spacing3=4)
                body.tag_configure("b", font=self.f_body_b, foreground="#FFFFFF")
                body.tag_configure("code", font=self.f_mono, foreground="#9FC2FF",
                                   background="#2A3040")
                body.tag_configure("bullet", lmargin1=4, lmargin2=16)
                self._render_prose(body, content)
                body.configure(state="disabled")
                self._fit_height(body, 1, 80)
                continue

            code_no += 1
            frame = tk.Frame(parent, bg=CODE_BG)
            frame.pack(fill="x", pady=(2, 10))
            tk.Label(frame, text=f"代码 {code_no}", bg=CODE_BG, fg=MUTED,
                     font=self.f_tiny, anchor="w").pack(fill="x", padx=10, pady=(6, 0))
            body = tk.Text(frame, bg=CODE_BG, fg="#CFE0FF", bd=0, highlightthickness=0,
                           wrap="char", font=self.f_mono, padx=10, pady=6,
                           cursor="arrow", height=1)
            body.pack(fill="x")
            body.insert("1.0", content)
            body.configure(state="disabled")
            self._fit_height(body, 1, 18)

    # ================= 折叠 =================

    def _update_pill(self) -> None:
        cur = self._current()
        if cur:
            _, course, step = cur
            text = f"{self.step_index + 1}/{course.count} · {step.title}"
            self.pill_label.configure(text=text if len(text) <= 16 else text[:15] + "…")
            self.pill_next.configure(
                text="完成 ✓" if self.step_index >= course.count - 1 else "下一步 →")
        else:
            self.pill_label.configure(text="陪练")
            self.pill_next.configure(text="下一步 →")

    def _pill_next(self) -> None:
        cur = self._current()
        if not cur:
            return
        _, course, _ = cur
        if self.step_index >= course.count - 1:
            self._expand()
            self.next_step()
        else:
            self.next_step()

    def toggle_collapse(self) -> None:
        if self.collapsed:
            self._expand()
        else:
            self._collapse()

    def _collapse(self) -> None:
        if self.collapsed:
            return
        self.collapsed = True
        self._update_pill()
        self._expanded_pos = (self.root.winfo_x(), self.root.winfo_y())
        self.main.pack_forget()
        self.pill.pack(fill="both", expand=True)
        self.root.overrideredirect(True)
        self.root.update_idletasks()
        x = self._expanded_pos[0] + PANEL_W - PILL_W
        y = self._expanded_pos[1]
        self.root.geometry(f"{PILL_W}x{PILL_H}+{max(6, x)}+{max(6, y)}")
        self.root.attributes("-topmost", True)

    def _expand(self) -> None:
        if not self.collapsed:
            return
        x, y = getattr(self, "_expanded_pos", (self.root.winfo_x(), self.root.winfo_y()))
        self.collapsed = False
        self.root.overrideredirect(False)
        self.pill.pack_forget()
        self.main.pack(fill="both", expand=True)
        self.root.update_idletasks()
        h = self._content_height()
        self.root.geometry(f"{PANEL_W}x{h}+{max(6, x)}+{max(6, y)}")
        # overrideredirect 切回来之后，Canvas 里的卡片要手动触发一次重排，
        # 否则窗口是空的，得点一下才画出来（macOS + Tk 的老毛病）
        self.root.update_idletasks()
        self._fit_window()
        if self.view == "player":
            self._fit_card_scroll()
        self._redraw_card()
        self.root.after(40, self._refit_after_expand)
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.root.update()

    def _pill_press(self, event) -> None:
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _pill_drag(self, event) -> None:
        if not hasattr(self, "_drag"):
            return
        self.root.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    # ================= 窗口尺寸 =================

    def _content_height(self) -> int:
        self.root.update_idletasks()
        need = self.main.winfo_reqheight()
        return int(_clamp(need, 160, min(724, self.root.winfo_screenheight() - 90)))

    def _fit_window(self) -> None:
        if self.collapsed:
            return
        h = self._content_height()
        if abs(self.root.winfo_height() - h) > 3:
            self.root.geometry(f"{PANEL_W}x{h}+{self.root.winfo_x()}+{self.root.winfo_y()}")

    def _refit_after_expand(self) -> None:
        if self.collapsed:
            return
        self.root.update_idletasks()
        if self.view == "player":
            self._fit_card_scroll()
        self._fit_window()
        self._redraw_card()

    def _redraw_card(self) -> None:
        """强制卡片 Canvas 重新量一次宽高，展开后立刻显示内容。"""
        if not hasattr(self, "card_scroll"):
            return
        try:
            self.card_scroll.update_idletasks()
            width = self.card_scroll.winfo_width()
            height = self.card_scroll.winfo_height()
            if width > 1:
                self.card_scroll.event_generate("<Configure>", width=width, height=height)
            self.card_inner.event_generate("<Configure>")
        except tk.TclError:
            pass

    def _fit_card_scroll(self) -> None:
        """让步骤卡片在窗口高度上限内滚动，而不是把底栏顶出屏幕。"""
        if not hasattr(self, "card_scroll"):
            return
        self.card_inner.update_idletasks()
        need = self.card_inner.winfo_reqheight()

        # 先把画布压到 1px，量出「除卡片以外」的固定高度
        self.card_scroll.configure(height=1)
        self.root.update_idletasks()
        overhead = max(0, self.main.winfo_reqheight() - 1)

        cap = min(724, self.root.winfo_screenheight() - 90)
        max_h = max(160, cap - overhead - 12)
        target = min(max(need, 1), max_h)
        self.card_scroll.configure(height=target)

        if need > target + 2:
            if not self.card_bar.winfo_ismapped():
                self.card_bar.pack(side="right", fill="y")
        else:
            self.card_bar.pack_forget()
        self.root.update_idletasks()

    def _wheel_card(self, event) -> None:
        if self.view != "player" or self.collapsed:
            return
        # 只有指针在卡片区域里才滚，别抢首页/课程列表的滚轮
        x, y = self.root.winfo_pointerxy()
        x0 = self.card_scroll.winfo_rootx()
        y0 = self.card_scroll.winfo_rooty()
        x1 = x0 + self.card_scroll.winfo_width()
        y1 = y0 + self.card_scroll.winfo_height()
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            return
        delta = event.delta
        if abs(delta) > 10:  # Windows 的滚轮是 ±120
            delta //= 120
        self.card_scroll.yview_scroll(int(-1 * delta), "units")

    def _refit(self) -> None:
        cur = self._current()
        if cur:
            self._fit_height(self.body_text, 1, 40)
            if self.extra.winfo_ismapped():
                self._fit_height(self.extra_text, 1, 200)
            if self.output.winfo_ismapped():
                self._fit_height(self.output_text, 1, 40)
            self._fit_card_scroll()
        self._fit_window()

    # ================= 步骤媒体（图片 / GIF） =================

    def _hide_media(self) -> None:
        self._media_items = []
        self._media_frames = []
        self.media_canvas.pack_forget()
        self.media_bar.pack_forget()
        self.media_canvas.delete("all")

    def _show_media(self, course: library.Course, step: library.Step) -> None:
        self._hide_media()
        if not step.media:
            return
        self._media_items = [(m, (course.path.parent / m.src).resolve()) for m in step.media]
        self._media_index = 0
        self.media_canvas.pack()
        self.media_bar.pack(fill="x", pady=(3, 0))
        self._render_media()

    def _load_media_frames(self, path: Path, kind: str) -> list:
        # GIF 只取首帧：Tk 的 GIF 解码器处理不了「增量帧」，播起来会丢背景和文字。
        # 首帧是完整的，点一下用系统「预览」看动图。
        images = []
        if kind == "gif":
            try:
                images = [tk.PhotoImage(file=str(path), format="gif -index 0")]
            except tk.TclError:
                images = []
        if not images:
            try:
                images = [tk.PhotoImage(file=str(path))]
            except tk.TclError:
                return []
        width, height = images[0].width(), images[0].height()
        factor = max(1, int(round(max(width / PREVIEW_W, height / MEDIA_H))))
        return [img.subsample(factor, factor) for img in images]

    def _render_media(self) -> None:
        if not self._media_items:
            return
        media, path = self._media_items[self._media_index]
        self.media_canvas.delete("all")
        self._media_frames = []

        if not path.exists():
            self.media_canvas.create_text(PREVIEW_W / 2, MEDIA_H / 2 - 10,
                                          text="找不到这个媒体文件", fill=WARN, font=self.f_small)
            self.media_canvas.create_text(PREVIEW_W / 2, MEDIA_H / 2 + 10,
                                          text=media.src, fill=MUTED, font=self.f_tiny)
            self._update_media_bar(media)
            return

        frames = self._load_media_frames(path, media.type)
        if not frames:
            self.media_canvas.create_text(PREVIEW_W / 2, MEDIA_H / 2,
                                          text="这个文件读不出来", fill=WARN, font=self.f_small)
            self._update_media_bar(media)
            return

        self._media_frames = frames
        self._media_img_id = self.media_canvas.create_image(
            PREVIEW_W / 2, MEDIA_H / 2, image=frames[0])
        if media.type == "gif":
            self.media_canvas.create_rectangle(PREVIEW_W - 44, 8, PREVIEW_W - 8, 26,
                                               fill="#000000", outline="")
            self.media_canvas.create_text(PREVIEW_W - 26, 17, text="GIF", fill="#FFFFFF",
                                          font=self.f_tiny)
        self._update_media_bar(media)

    def _update_media_bar(self, media: library.Media) -> None:
        total = len(self._media_items)
        caption = media.caption or Path(media.src).name
        if media.type == "gif":
            caption += " · 点击播放"
        if total > 1:
            self.media_caption.configure(text=f"{self._media_index + 1}/{total} · {caption}")
            self.media_prev.pack(side="right")
            self.media_next.pack(side="right")
            self.media_prev.configure(fg=TEXT if total > 1 else MUTED)
        else:
            self.media_caption.configure(text=caption)
            self.media_prev.pack_forget()
            self.media_next.pack_forget()

    def _media_shift(self, delta: int) -> None:
        if len(self._media_items) <= 1:
            return
        self._media_index = (self._media_index + delta) % len(self._media_items)
        self._render_media()
        self._fit_window()

    def _open_media(self) -> None:
        if not self._media_items:
            return
        _, path = self._media_items[self._media_index]
        if path.exists():
            try:
                subprocess.Popen(["open", str(path)])
            except OSError:
                pass

    # ================= 截图预览 =================

    def _hide_preview(self) -> None:
        self.preview_wrap.pack_forget()
        self.preview_caption.pack_forget()
        self.preview.delete("all")
        self.preview_caption.configure(text="")

    def _show_preview(self, path: Path | None, rect, result) -> None:
        if not path or not Path(path).exists():
            return
        # 截图和步骤配图不同时占地方，窗口会太高
        self._hide_media()
        try:
            img = tk.PhotoImage(file=str(path))
        except tk.TclError:
            return
        factor = max(1, round(img.width() / PREVIEW_W))
        photo = img.subsample(factor, factor)
        self._photo = photo

        self.preview.delete("all")
        self.preview.configure(width=PREVIEW_W, height=PREVIEW_H)
        x0 = (PREVIEW_W - photo.width()) / 2
        y0 = (PREVIEW_H - photo.height()) / 2
        self.preview.create_image(x0, y0, image=photo, anchor="nw")

        if result and rect:
            rx, ry, rw, rh = rect
            sx = photo.width() / rw
            sy = photo.height() / rh
            px = x0 + (result["center"][0] - rx) * sx
            py = y0 + (result["center"][1] - ry) * sy
            bx, by, bw, bh = result["rect"]
            x1 = x0 + (bx - rx) * sx - 8
            y1 = y0 + (by - ry) * sy - 6
            x2 = x0 + (bx - rx + bw) * sx + 8
            y2 = y0 + (by - ry + bh) * sy + 6
            self.preview.create_rectangle(x1, y1, x2, y2, outline=RED, width=2, dash=(4, 2))
            ax = _clamp(px - 62, 12, PREVIEW_W - 12)
            ay = _clamp(py - 46, 12, PREVIEW_H - 12)
            self.preview.create_line(ax, ay, px, py - 4, fill=RED, width=3,
                                     arrow="last", arrowshape=(12, 14, 5))
            self.preview.create_oval(px - 4, py - 4, px + 4, py + 4, fill=RED, outline="")

        self.preview_wrap.pack(fill="x", padx=10, pady=(8, 0))
        self.preview_caption.pack(fill="x", padx=12, pady=(3, 0))
        self._fit_window()

    # ================= 定位 =================

    def locate_now(self) -> None:
        cur = self._current()
        if self.busy or not cur:
            return
        _, _, step = cur
        if not step.find and not step.point:
            self.status_lbl.configure(text="这一步不用点东西，照着文字敲就行", fg=MUTED)
            return
        self.busy = True
        self._gen += 1
        gen = self._gen
        self.status_lbl.configure(text="正在截屏识别…", fg=MUTED)
        self.pointer.hide()
        self._alpha_before = float(self.root.attributes("-alpha"))
        self.root.attributes("-alpha", 0.02)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.after(170, lambda: threading.Thread(
            target=self._work, args=(gen, step, sw, sh), daemon=True).start())

    def _work(self, gen: int, step: library.Step, sw: int, sh: int) -> None:
        try:
            cache = BASE / ".cache"
            cache.mkdir(exist_ok=True)
            full = cache / f"shot-{gen}.png"
            capture.grab(full, region=(0, 0, sw, sh))
            px_w, _ = capture.png_size(full)

            lines = ocr.recognize(full)
            result = None
            if step.find:
                result = locator.locate(lines, step.find, (sw, sh), scale=px_w / sw)
            if result is None and step.point:
                px, py = step.point
                cx, cy = px * sw, py * sh
                result = {
                    "found": True, "anchor": "手写坐标", "text": "（指定位置）",
                    "label": "（指定位置）", "score": 1.0,
                    "rect": (cx - 30, cy - 12, 60, 24), "center": (cx, cy),
                }

            preview_src, preview_rect = full, None
            if result:
                rw, rh = 380, 200
                rx = _clamp(result["center"][0] - rw / 2, 0, max(0, sw - rw))
                ry = _clamp(result["center"][1] - rh / 2, 0, max(0, sh - rh))
                zoom = cache / f"zoom-{gen}.png"
                try:
                    capture.grab(zoom, region=(rx, ry, rw, rh))
                    preview_src, preview_rect = zoom, (rx, ry, rw, rh)
                except capture.CaptureError:
                    pass

            preview = cache / f"preview-{gen}.png"
            if preview_rect:
                ok = capture.resize_png(preview_src, preview, width=PREVIEW_W * 2)
            else:
                ok = capture.resize_png(preview_src, preview, height=PREVIEW_H * 2)
            self.q.put(("done", gen, {
                "result": result,
                "lines": len(lines),
                "preview": preview if ok else None,
                "preview_rect": preview_rect,
                "step": step,
            }))
        except Exception as exc:  # noqa: BLE001
            self.q.put(("error", gen, str(exc)))

    def _apply(self, payload: dict) -> None:
        result = payload["result"]
        step: library.Step = payload["step"]
        self._show_preview(payload.get("preview"), payload.get("preview_rect"), result)

        if result:
            self.pointer.show(result["rect"], screen=result.get("screen") or
                              (self.root.winfo_screenwidth(), self.root.winfo_screenheight()))
            self.status_lbl.configure(
                text=f"已圈出「{result.get('label') or result['text']}」，红贴纸就是位置", fg=GREEN)
            self.preview_caption.configure(
                text=f"目标 · {result.get('label') or result['text']}    （识别到 {payload['lines']} 处文字）")
        elif step.find:
            if payload["lines"] < 5:
                self.status_lbl.configure(
                    text="几乎没识别到文字——多半是没给「屏幕录制」权限。"
                         "系统设置 › 隐私与安全性 › 屏幕录制 里勾上「陪练」，再重开。", fg=WARN)
            else:
                anchors = " / ".join(step.find)
                self.status_lbl.configure(
                    text=f"屏幕上没找到「{anchors}」。确认窗口在最前面，或点「AI」问一下。",
                    fg=WARN)
            self.preview_caption.configure(text=f"没定位到 · 整屏识别到 {payload['lines']} 处文字")
        else:
            self.status_lbl.configure(text="没定位到位置", fg=WARN)

    # ================= 手动标位置（图标按钮） =================

    def mark_position(self) -> None:
        """冻结屏幕，拖一个框记下位置，写回课程文件。"""
        cur = self._current()
        if not cur or self.busy:
            return
        self.busy = True
        self.pointer.hide()
        self._alpha_before = float(self.root.attributes("-alpha"))
        self.root.attributes("-alpha", 0.02)
        ai_alive = self._ai_alive()
        if ai_alive:
            self._ai_win.attributes("-alpha", 0.02)
        self.root.update()
        time.sleep(0.2)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        path = BASE / ".cache" / "mark.png"
        try:
            path.parent.mkdir(exist_ok=True)
            capture.grab(path, region=(0, 0, sw, sh))
        except Exception as exc:  # noqa: BLE001
            self.status_lbl.configure(text=f"截屏失败：{exc}", fg=WARN)
            return
        finally:
            self.root.attributes("-alpha", self._alpha_before or 1.0)
            if ai_alive:
                self._ai_win.attributes("-alpha", 1.0)
            self.busy = False
        self._show_marker(path, sw, sh)

    def _show_marker(self, path: Path, sw: int, sh: int) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.geometry(f"{sw}x{sh}+0+0")
        win.configure(bg="#000000")
        win.attributes("-topmost", True)
        canvas = tk.Canvas(win, width=sw, height=sh, bg="#000000",
                           highlightthickness=0, cursor="crosshair")
        canvas.pack()
        try:
            img = tk.PhotoImage(file=str(path))
        except tk.TclError:
            win.destroy()
            return
        factor = max(1, round(img.width() / sw))
        photo = img.subsample(factor, factor)
        self._mark_photo = photo
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.create_rectangle(0, 0, sw, 46, fill="#111318", outline="")
        canvas.create_text(18, 23, anchor="w", fill="#ECEDF0", font=self.f_small,
                           text="拖动框住要点的图标 · 松手保存 · Esc 取消")

        state = {"x": 0, "y": 0, "rect": None}

        def press(event) -> None:
            state["x"], state["y"] = event.x, event.y
            if state["rect"]:
                canvas.delete(state["rect"])
            state["rect"] = canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                    outline=RED, width=3)

        def drag(event) -> None:
            if state["rect"]:
                canvas.coords(state["rect"], state["x"], state["y"], event.x, event.y)

        def release(event) -> None:
            x1, y1 = min(state["x"], event.x), min(state["y"], event.y)
            x2, y2 = max(state["x"], event.x), max(state["y"], event.y)
            if x2 - x1 < 6 or y2 - y1 < 6:
                return
            win.destroy()
            self._apply_marked((x1 + x2) / 2, (y1 + y2) / 2)

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", release)
        win.bind("<Escape>", lambda _e: win.destroy())
        win.focus_force()

    def _apply_marked(self, cx: float, cy: float) -> None:
        cur = self._current()
        if not cur:
            return
        _, course, step = cur
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        point = (cx / sw, cy / sh)
        step.point = point
        saved = self._persist_point(course, self.step_index, point)
        self.pointer.show((cx - 24, cy - 10, 48, 20), screen=(sw, sh))
        if saved:
            self.status_lbl.configure(
                text="已记住这个位置，并写进课程文件——以后这步直接指这里", fg=GREEN)
        else:
            self.status_lbl.configure(
                text="已记住这个位置（课程文件不可写，只在本机生效）", fg=WARN)

    def _persist_point(self, course: library.Course, index: int,
                       point: tuple[float, float]) -> bool:
        try:
            data = json.loads(course.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        steps = data.get("steps")
        if not isinstance(steps, list) or not (0 <= index < len(steps)):
            return False
        steps[index]["point"] = [round(point[0], 4), round(point[1], 4)]
        try:
            course.path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            return False
        return True

    # ================= 给 AI 的背景 =================

    def build_context_markdown(self) -> str:
        """把「我在学什么、做到哪了、执行过什么」压成一段能直接粘给大模型的背景。"""
        cur = self._current()
        if not cur:
            return ""
        ws, course, step = cur
        lines = [
            "# 陪练课程背景（给 AI 的上下文）",
            "",
            "## 我在学什么",
            f"- 模块：{ws.name}",
            f"- 课程：{course.title}",
        ]
        if course.app_name:
            lines.append(f"- 软件：{course.app_name}")
        if course.pitch:
            lines.append(f"- 课程目标：{course.pitch}")
        if course.goals:
            lines.append("- 学完会：" + "；".join(course.goals[:3]))

        others = []
        for other in ws.courses:
            if other is course:
                continue
            saved = self.learning.get(ws.id, other.id) or {}
            if saved.get("done"):
                others.append(f"- 已完成：{other.title}")
            elif saved.get("step", 0) > 0:
                at = min(saved["step"] + 1, other.count)
                others.append(f"- 学到第 {at}/{other.count} 步：{other.title}")
        if others:
            lines += ["", "## 同模块的其他进度", *others[:6]]

        lines += ["", "## 我的进度", f"已完成 {self.step_index}/{course.count} 步："]
        if self.step_index == 0:
            lines.append("（还没开始第一步）")
        for i, done in enumerate(course.steps[:self.step_index], 1):
            tail = f"（{done.check}）" if done.check else ""
            lines.append(f"{i}. {done.title}{tail}")

        lines += ["", f"## 我现在卡在第 {self.step_index + 1} 步：{step.title}", step.say]
        if step.tip:
            lines.append(f"提示：{step.tip}")
        if step.find:
            lines.append("这一步要操作的位置：" + " / ".join(step.find))
        if step.check:
            lines.append(f"做完应该看到：{step.check}")
        if step.copy:
            lines.append(f"这步要执行的命令：`{step.copy}`")
        if step.code:
            lines += ["这步要执行的代码：", "```", step.code, "```"]

        commands: list[str] = []
        for i, done in enumerate(course.steps[:self.step_index], 1):
            if done.copy:
                commands.append(f"- 第 {i} 步命令：`{done.copy}`")
            if done.code:
                commands.append(f"- 第 {i} 步代码：\n```\n{done.code}\n```")
            if done.output:
                commands.append(f"- 第 {i} 步预期输出：\n```\n{done.output}\n```")
        if commands:
            lines += ["", "## 我执行过的命令 / 代码", *commands]

        lines += [
            "",
            "## 我遇到的问题",
            "（把报错信息或现象粘贴在这里）",
            "",
            "## 环境",
            f"- macOS {platform.mac_ver()[0]}",
        ]
        return "\n".join(lines)

    def show_context(self) -> None:
        if not self._current():
            return
        text = self.build_context_markdown()
        if not text:
            return
        win = tk.Toplevel(self.root)
        win.title("给 AI 的背景")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"460x580+{max(20, self.root.winfo_x() - 480)}+{max(30, self.root.winfo_y())}")

        tk.Label(win, text="把下面这段粘给大模型", bg=BG, fg=TEXT, font=self.f_title,
                 anchor="w").pack(fill="x", padx=18, pady=(14, 2))
        tk.Label(win, text="它包含你在学什么、做到哪了、执行过哪些命令，已经在剪贴板里。",
                 bg=BG, fg=MUTED, font=self.f_tiny, anchor="w").pack(fill="x", padx=18)

        body = tk.Text(win, bg=CODE_BG, fg="#D5D9E2", bd=0, highlightthickness=0,
                       wrap="char", padx=14, pady=12, font=self.f_small,
                       spacing1=2, spacing3=4, height=14)
        body.pack(fill="both", expand=True, padx=18, pady=(10, 10))
        body.insert("1.0", text)
        body.configure(state="disabled")

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 14))
        hint = tk.Label(bar, text="已复制到剪贴板", bg=BG, fg=GREEN, font=self.f_tiny)
        hint.pack(side="left")

        def copy() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            hint.configure(text="已复制 ✓")

        btn = self._btn(bar, "复制", copy, "primary")
        btn.pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())

        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    # ================= 读屏 / 帮助 =================

    def show_reader(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.pointer.hide()
        self.status_lbl.configure(text="正在读屏…", fg=MUTED)
        self._alpha_before = float(self.root.attributes("-alpha"))
        self.root.attributes("-alpha", 0.02)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.after(170, lambda: threading.Thread(
            target=self._reader_work, args=(sw, sh), daemon=True).start())

    def _reader_work(self, sw: int, sh: int) -> None:
        try:
            cache = BASE / ".cache"
            cache.mkdir(exist_ok=True)
            shot = cache / "read.png"
            capture.grab(shot, region=(0, 0, sw, sh))
            lines = ocr.recognize(shot)
            self.q.put(("read", self._gen, lines))
        except Exception as exc:  # noqa: BLE001
            self.q.put(("read", self._gen, str(exc)))

    def _show_read_window(self, lines: list[dict]) -> None:
        items = sorted(lines, key=lambda o: (round(float(o["y"]) * 60), float(o["x"])))
        win = tk.Toplevel(self.root)
        win.title("读屏 · 我认出了这些字")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"400x480+{max(20, self.root.winfo_x() - 420)}+{max(40, self.root.winfo_y())}")

        tk.Label(win, text="课程里的 find 就写这里的字。中英各写一份，谁在屏幕上都能认。",
                 bg=BG, fg=MUTED, font=self.f_small, wraplength=368,
                 justify="left", anchor="w").pack(fill="x", padx=14, pady=(12, 6))

        box = tk.Text(win, bg=CODE_BG, fg="#D7E3FF", font=self.f_mono, bd=0,
                      highlightthickness=0, wrap="none", padx=10, pady=8, height=14)
        box.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        for o in items:
            box.insert("end", f"{o['text']}\n")
        box.configure(state="disabled")

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        tk.Label(bar, text=f"{len(items)} 行 · Esc 关闭", bg=BG, fg=MUTED,
                 font=self.f_tiny).pack(side="left")

        def copy_all() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(o["text"] for o in items))
            btn.label.configure(text="已复制 ✓")

        btn = self._btn(bar, "复制全部", copy_all, "ghost")
        btn.pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        self.status_lbl.configure(text="")

    def show_help(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("帮助")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"460x560+{max(20, self.root.winfo_x() - 480)}+{max(40, self.root.winfo_y() - 60)}")
        text = tk.Text(win, bg=BG, fg="#D5D9E2", bd=0, highlightthickness=0, wrap="word",
                       padx=20, pady=18, font=self.f_small, spacing1=2, spacing3=6, height=14)
        text.pack(fill="both", expand=True)
        text.tag_configure("h", font=tkfont.Font(family="PingFang SC", size=13, weight="bold"),
                           foreground="#FFFFFF", spacing1=10)
        blocks = [
            ("h", "怎么加课\n"),
            ("", "workspaces/<模块名>/ 下放课程 json，一份文件就是一课；\n"
                 "加完点首页的「重新扫描」。格式见 docs/课程格式.md。\n"),
            ("h", "屏幕录制权限\n"),
            ("", "系统设置 › 隐私与安全性 › 屏幕录制，勾上「陪练」（或终端），然后重开。\n"),
            ("h", "中文版软件认不出来\n"),
            ("", "课程里的 find 要中英各写一份，例如 [\"New Project\", \"新建项目\"]。\n"
                 "不知道界面上叫什么，点首页「读屏工具」看它认出了哪些字。\n"),
            ("h", "学习进度\n"),
            ("", "走完最后一课会出现「返回列表 / 下一课」。\n"
                 "每门课学到第几步会自动记下（coach/.progress.json），关窗口前再存一次；\n"
                 "列表显示完成百分比（如「35% · 4/12」），下次打开自动跳回上次那一步。\n"
                 "想重来，在课程详情页点「从头开始」。\n"),
            ("h", "命令输出\n"),
            ("", "课程步骤里写 output，浮窗会在命令下面显示「应该看到」，\n"
                 "方便核对命令有没有跑对；它不会被「复制」按钮复制。\n"),
            ("h", "图标按钮 / 步骤配图\n"),
            ("", "没有文字的按钮：点右上角「◎」，拖框圈住图标，坐标会写进课程文件。\n"
                 "步骤配图：课程里写 media，浮窗展开时显示，点一下用系统预览看大图。\n"),
            ("h", "给 AI 的上下文\n"),
            ("", "播放时点右上角「上下文」（⌘B）：把「在学什么、做到哪步、执行过哪些命令」\n"
                 "压成一段 Markdown 并自动复制，粘给任何大模型当背景。\n"),
            ("h", "复制代码\n"),
            ("", "正文里的文件名/路径（点一下复制）、步骤里的「文件」按钮、代码块、\n"
                 "详解弹窗顶部固定的复制栏、AI 回答里的代码，都能一键复制；\n"
                 "现成代码面板还有「复制命令」。\n"),
            ("h", "AI 答疑\n"),
            ("", "播放时点右上角「AI」（⌘K）。会把当前步骤和截图发给 DeepSeek。\n"
                 "key 的放法：环境变量 DEEPSEEK_API_KEY、coach/config.json，\n"
                 "或桌面的「deepseek code」文件里写 sk- 开头的一行。\n"),
            ("h", "快捷键\n"),
            ("", "⌘F 搜索　⌘G 指给我看　⌘K 问 AI　⌘B 生成上下文　⌘→ / ⌘← 翻页\n"
                 "⌃⌥⌘H 折叠 / 展开（全局，IDEA 前面也能用）\n"),
            ("h", "文件读不进来的原因\n"),
        ]
        for tag, chunk in blocks:
            text.insert("end", chunk, tag)
        if self.problems:
            for p in self.problems:
                text.insert("end", f"· {p}\n")
        else:
            text.insert("end", "· 目前没有发现坏文件\n")
        text.configure(state="disabled")
        tk.Label(win, text="Esc 关闭", bg=BG, fg=MUTED, font=self.f_tiny).pack(pady=(0, 10))
        win.bind("<Escape>", lambda _e: win.destroy())

    # ================= AI 答疑 =================

    def _ai_context(self) -> str:
        cur = self._current()
        if not cur:
            return "（用户还没进入具体课程）"
        ws, course, step = cur
        lines = [
            f"模块：{ws.name}",
            f"课程：{course.title}",
            f"第 {self.step_index + 1}/{course.count} 步：{step.title}",
            f"这一步要做：{step.say}",
        ]
        if step.tip:
            lines.append(f"提示：{step.tip}")
        if step.find:
            lines.append("要点的文字：" + " / ".join(step.find))
        if step.copy or step.code:
            lines.append("命令：\n" + (step.code or step.copy))
        if step.output:
            lines.append("执行后应该看到：\n" + step.output)
        # 学员之前做过什么：课程地图 + 最近几步的命令/代码（限量，省 token）
        lines.append("课程路线（✓=已做过）：")
        for i, s in enumerate(course.steps):
            mark = "✓" if i < self.step_index else ("·" if i == self.step_index else " ")
            lines.append(f"  {mark} {i + 1}. {s.title}")
        done_code = []
        for s in course.steps[max(0, self.step_index - 4):self.step_index]:
            blob = s.code or s.copy or ""
            if blob.strip():
                done_code.append(f"- 第 {course.steps.index(s) + 1} 步《{s.title}》：\n{blob[:300]}")
        if done_code:
            lines.append("之前做过的步骤（代码/命令，最多 4 步）：")
            lines.extend(done_code)
        try:
            fb = (course.path.parent / "feedback" / f"{course.id}.md").read_text(encoding="utf-8")
            lines.append("学员在这门课上提过的问题/笔记：\n" + fb[-800:])
        except OSError:
            pass
        pf = profile.text(400)
        if pf:
            lines.append("学员画像：" + pf)
        return "\n".join(lines)

    def open_ai(self) -> None:
        if self._ai_win is not None and self._ai_win.winfo_exists():
            self._ai_win.lift()
            self._ai_win.focus_force()
            return
        cur = self._current()
        if not cur:
            return

        win = tk.Toplevel(self.root)
        win.title("问 AI · DeepSeek")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.geometry(f"430x560+{max(20, self.root.winfo_x() - 450)}+{max(30, self.root.winfo_y())}")
        self._ai_win = win

        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=14, pady=(12, 0))
        tk.Label(head, text="问 AI", bg=BG, fg=TEXT, font=self.f_title).pack(side="left")
        tk.Label(head, text=ai.model_name(), bg=BG, fg=MUTED, font=self.f_tiny).pack(
            side="left", padx=(8, 0))
        tk.Label(head, text="⌘↩ 发送", bg=BG, fg=MUTED, font=self.f_tiny).pack(side="right")

        cur_ws, cur_course, _ = self._current()
        ctx = tk.Label(win, text=f"已带上：{cur_course.title} · 第 {self.step_index + 1} 步",
                       bg=BG, fg=MUTED, font=self.f_tiny, anchor="w")
        ctx.pack(fill="x", padx=14, pady=(2, 6))

        self._ai_text = tk.Text(win, bg=CODE_BG, fg="#D5D9E2", bd=0, highlightthickness=0,
                                wrap="word", padx=12, pady=10, font=self.f_body,
                                spacing1=2, spacing3=6, height=10)
        self._ai_text.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self._ai_text.tag_configure("me", foreground="#9FC2FF",
                                    font=self.f_body_b, spacing1=10)
        self._ai_text.tag_configure("ai", foreground="#E6E9EF")
        self._ai_text.tag_configure("err", foreground=WARN)
        self._ai_text.tag_configure("code", font=self.f_mono, foreground="#9FC2FF",
                                    background="#2A3040")
        self._ai_text.bind("<Button-1>", self._ai_click)
        self._ai_text.configure(state="disabled")

        opts = tk.Frame(win, bg=BG)
        opts.pack(fill="x", padx=14)
        tk.Checkbutton(opts, text="带上截图（让 AI 看见屏幕）", variable=self._ai_shot_var,
                       bg=BG, fg=MUTED, font=self.f_tiny, selectcolor=CODE_BG,
                       activebackground=BG, activeforeground=TEXT,
                       highlightthickness=0, bd=0).pack(side="left")

        self._ai_status = tk.Label(win, text="", bg=BG, fg=MUTED, font=self.f_tiny, anchor="w")
        self._ai_status.pack(fill="x", padx=14, pady=(2, 0))

        bottom = tk.Frame(win, bg=BG)
        bottom.pack(fill="x", padx=14, pady=(4, 12))
        self._ai_input = tk.Text(bottom, bg=CARD, fg=TEXT, bd=0, highlightthickness=0,
                                 wrap="word", width=1, height=3, padx=10, pady=8,
                                 font=self.f_body, insertbackground=TEXT)
        self._ai_input.pack(side="left", fill="both", expand=True)
        send = self._btn(bottom, "发送", self._ai_send, "primary")
        send.pack(side="right", padx=(8, 0), fill="y")

        win.bind("<Command-Return>", lambda _e: self._ai_send())
        win.bind("<Command-k>", lambda _e: win.destroy())
        self._ai_input.bind("<Escape>", lambda _e: win.destroy())
        self._ai_input.focus_set()
        if not self._ai_history:
            self._ai_append("ai", "哪里卡住了？可以直接说「第 3 步的按钮找不到」，"
                                  "或者把报错贴给我。")
        win.after(120, lambda: self._ai_input.focus_force())

    def _ai_append(self, tag: str, text: str) -> None:
        if not self._ai_alive():
            return
        self._ai_text.configure(state="normal")
        prefix = {"me": "你\n", "ai": "AI\n", "err": "出错了\n"}.get(tag, "")
        if tag == "me" and not text:
            self._ai_text.configure(state="disabled")
            return
        if prefix:
            self._ai_text.insert("end", prefix, tag)
        # 回答里用 `反引号` 包起来的按键/命令，用等宽字体显示
        codes: list[str] = []
        for part in re.split(r"(`[^`]+`)", text):
            if part.startswith("`") and part.endswith("`") and len(part) > 2:
                codes.append(part[1:-1])
                self._ai_text.insert("end", part[1:-1], "code")
            else:
                self._ai_text.insert("end", part, tag)
        self._ai_text.insert("end", "\n", tag)
        if tag == "ai" and codes:
            payload = "\n".join(codes)
            self._ai_copy_seq = getattr(self, "_ai_copy_seq", 0) + 1
            name = f"copy{self._ai_copy_seq}"
            start = self._ai_text.index("end-1c")
            self._ai_text.insert("end", "⧉ 复制这段代码\n")
            self._ai_text.tag_add(name, start, "end-1c")
            self._ai_text.tag_configure(name, foreground="#9FC2FF", underline=True)
            self._ai_copy_payloads = getattr(self, "_ai_copy_payloads", {})
            self._ai_copy_payloads[name] = payload
        self._ai_text.configure(state="disabled")
        self._ai_text.see("end")

    def _ai_click(self, event) -> str | None:
        """点回答里的「复制这段代码」。"""
        if not self._ai_alive():
            return None
        try:
            index = self._ai_text.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return None
        for tag in self._ai_text.tag_names(index):
            payload = getattr(self, "_ai_copy_payloads", {}).get(tag)
            if payload:
                self._ai_copy(payload)
                return "break"
        return None

    def _ai_copy(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        if self._ai_alive():
            self._ai_status.configure(text="已复制代码 ✓")
            self.root.after(
                1500,
                lambda: self._ai_status.configure(text="") if self._ai_alive() else None)

    def _ai_send(self) -> None:
        if self._ai_busy or self._ai_win is None:
            return
        question = self._ai_input.get("1.0", "end-1c").strip()
        if not question:
            return
        self._ai_input.delete("1.0", "end")
        self._ai_append("me", question)
        self._ai_busy = True
        self._ai_status.configure(text="DeepSeek 正在看…")
        self._note_feedback(question)

        context = self._ai_context()
        request = f"当前进度：\n{context}\n\n我的问题：{question}"
        messages = [{"role": "system", "content": ai.SYSTEM_PROMPT}]
        messages.extend(self._ai_history)
        messages.append({"role": "user", "content": request})
        self._ai_history.append({"role": "user", "content": request})

        want_shot = bool(self._ai_shot_var.get()) and self.view == "player"
        # 截屏必须在主线程做（Tk 不是线程安全的），截完再交给后台请求
        shot = self._grab_for_ai() if want_shot else None
        if shot:
            self._ai_status.configure(text="截好屏了，DeepSeek 正在看…")
        threading.Thread(target=self._ai_worker, args=(messages, shot, question),
                         daemon=True).start()

    def _ai_worker(self, messages: list[dict], shot: Path | None, question: str) -> None:
        try:
            image = ai.to_data_uri(shot) if shot else None
            answer = ai.ask(messages, image=image)
            self.q.put(("ai", 0, {"ok": True, "answer": answer, "question": question}))
        except Exception as exc:  # noqa: BLE001
            self.q.put(("ai", 0, {"ok": False, "error": str(exc), "question": question}))

    def _grab_for_ai(self) -> Path | None:
        """截屏给 AI 看，避开浮窗自己。"""
        try:
            cache = BASE / ".cache"
            cache.mkdir(exist_ok=True)
            path = cache / "ai-shot.png"
            alpha = float(self.root.attributes("-alpha"))
            self._alpha_before = alpha
            self.root.attributes("-alpha", 0.02)
            if self._ai_win is not None:
                self._ai_win.attributes("-alpha", 0.02)
            self.root.update()
            time.sleep(0.2)
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            capture.grab(path, region=(0, 0, sw, sh))
            return path
        except Exception:  # noqa: BLE001
            return None
        finally:
            try:
                self.root.attributes("-alpha", self._alpha_before or 1.0)
                if self._ai_win is not None:
                    self._ai_win.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

    def _ai_alive(self) -> bool:
        try:
            return self._ai_win is not None and bool(self._ai_win.winfo_exists())
        except tk.TclError:
            return False

    def _ai_finish(self, payload: dict) -> None:
        self._ai_busy = False
        alive = self._ai_alive()
        if alive:
            self._ai_status.configure(text="")
        if payload["ok"]:
            self._ai_history.append({"role": "assistant", "content": payload["answer"]})
            if alive:
                self._ai_append("ai", payload["answer"])
        else:
            if self._ai_history and self._ai_history[-1].get("role") == "user":
                self._ai_history.pop()
            if alive:
                self._ai_append("err", payload["error"])

    # ================= 队列 / 启动 =================

    def _poll(self) -> None:
        try:
            if self._hotkey_flag:
                self._hotkey_flag = False
                self.toggle_collapse()
            while True:
                kind, gen, payload = self.q.get_nowait()
                if kind == "ai":
                    self._ai_finish(payload)
                    continue
                if kind == "gen_section":
                    self._gen_finish(payload)
                    continue
                if kind == "patch":
                    self._propose_finish(payload)
                    continue
                if kind == "apply":
                    self._apply_finish(payload)
                    continue
                if kind == "teacher":
                    self._teacher_finish(payload)
                    continue
                if kind == "check_edit":
                    self._check_edit_finish(payload)
                    continue
                if kind == "tools":
                    if payload:
                        self.home_status.configure(text=payload, fg=WARN)
                    continue
                if kind == "read":
                    if gen == self._gen:
                        self._restore_alpha()
                        self.busy = False
                        if isinstance(payload, str):
                            self.status_lbl.configure(text=payload, fg=WARN)
                        else:
                            self._show_read_window(payload)
                    continue
                if gen != self._gen:
                    continue
                self._restore_alpha()
                self.busy = False
                if kind == "done":
                    self._apply(payload)
                else:
                    self.status_lbl.configure(text=payload, fg=WARN)
        except queue.Empty:
            pass
        self.root.after(60, self._poll)

    def _restore_alpha(self) -> None:
        try:
            self.root.attributes("-alpha", self._alpha_before or 1.0)
        except tk.TclError:
            pass

    def reload_library(self) -> None:
        self.workspaces, self.problems = library.load_all()
        self.categories = library.group_by_category(self.workspaces)
        if self.view == "player":
            self.show_home()
        elif self.view == "courses":
            self.show_courses(min(self.ws_index, len(self.workspaces) - 1))
        else:
            self.show_home()
        self.home_status.configure(text="已重新扫描课程")

    def _sweep_cache(self) -> None:
        cache = BASE / ".cache"
        if not cache.exists():
            return
        cutoff = time.time() - 3600
        for f in cache.glob("*.png"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
            except OSError:
                pass

    def _build_tools(self) -> None:
        ok, err = ocr.ensure_built()
        if not ok:
            self.q.put(("tools", -1, f"文字识别工具没编译成功：{err[:120]}"))
        try:
            ai.api_key()
        except ai.AIError as exc:
            self.q.put(("tools", -1, f"AI 还没配置好：{exc}"))


def main() -> None:
    root = tk.Tk()
    CoachApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
