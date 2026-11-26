"""屏幕上那个「点这里」的小红贴纸。

不用透明穿透窗口（macOS 上会挡住鼠标点击），而是把贴纸放在目标旁边
一手指的距离，箭头指向目标——看得见、点得到。
"""

from __future__ import annotations

import tkinter as tk

RED = "#FF3B30"
RED_SOFT = "#FF6B5F"
WHITE = "#FFFFFF"

W, H = 116, 40
GAP = 16


class Pointer:
    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.top: tk.Toplevel | None = None
        self._jobs: list[str] = []

    # ---------- 对外 ----------

    def show(self, rect: tuple[float, float, float, float],
             screen: tuple[int, int] | None = None,
             label: str = "点这里") -> None:
        self.hide()
        x, y, w, h = rect
        cx, cy = x + w / 2, y + h / 2
        sw, sh = screen or (self.root.winfo_screenwidth(), self.root.winfo_screenheight())

        side, wx, wy = self._place(cx, cy, sw, sh)
        wx = max(4, min(wx, sw - W - 4))
        wy = max(4, min(wy, sh - H - 4))

        top = tk.Toplevel(self.root)
        top.withdraw()
        top.overrideredirect(True)
        top.geometry(f"{W}x{H}+{int(wx)}+{int(wy)}")
        top.configure(bg=RED)

        cv = tk.Canvas(top, width=W, height=H, bg=RED, highlightthickness=0)
        cv.pack()

        self._draw(cv, side, label)
        top.deiconify()
        # 关键：先让窗口真正建出来（update_idletasks），再置顶。
        # 顺序反了的话 macOS 上会躲在别的 App 窗口后面。
        top.update_idletasks()
        top.attributes("-topmost", True)
        top.lift()
        self._fade_in(top)
        self.top = top

        # 15 秒后自己消失，不挡你看屏幕
        self._jobs.append(self.root.after(15000, self.hide))

    def hide(self) -> None:
        for job in self._jobs:
            try:
                self.root.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass
        self._jobs.clear()
        if self.top is not None:
            try:
                self.top.destroy()
            except Exception:  # noqa: BLE001
                pass
            self.top = None

    # ---------- 内部 ----------

    def _place(self, cx: float, cy: float, sw: int, sh: int):
        if cx - GAP - W > 0:
            return "right", cx - GAP - W, cy - H / 2
        if cx + GAP + W < sw:
            return "left", cx + GAP, cy - H / 2
        if cy - GAP - H > 0:
            return "down", cx - W / 2, cy - GAP - H
        return "up", cx - W / 2, cy + GAP

    def _draw(self, cv: tk.Canvas, side: str, label: str) -> None:
        # 上下边缘的浅色描边，让贴纸在浅色/深色界面上都看得清
        cv.create_line(0, 1, W, 1, fill=RED_SOFT)
        cv.create_line(0, H - 1, W, H - 1, fill="#D92D22")

        if side == "right":      # 贴纸在目标左侧，箭头朝右
            cv.create_polygon(W - 20, 9, W - 2, H / 2, W - 20, H - 9, fill=WHITE, outline="")
            cv.create_text((W - 20) / 2 - 2, H / 2, text=label, fill=WHITE,
                           font=("PingFang SC", 13, "bold"))
        elif side == "left":     # 贴纸在目标右侧，箭头朝左
            cv.create_polygon(20, 9, 2, H / 2, 20, H - 9, fill=WHITE, outline="")
            cv.create_text(20 + (W - 20) / 2 + 2, H / 2, text=label, fill=WHITE,
                           font=("PingFang SC", 13, "bold"))
        elif side == "down":     # 贴纸在目标上方，箭头朝下
            cv.create_polygon(W / 2 - 11, H - 20, W / 2, H - 2, W / 2 + 11, H - 20,
                              fill=WHITE, outline="")
            cv.create_text(W / 2, (H - 20) / 2, text=label, fill=WHITE,
                           font=("PingFang SC", 13, "bold"))
        else:                    # 贴纸在目标下方，箭头朝上
            cv.create_polygon(W / 2 - 11, 20, W / 2, 2, W / 2 + 11, 20,
                              fill=WHITE, outline="")
            cv.create_text(W / 2, 20 + (H - 20) / 2, text=label, fill=WHITE,
                           font=("PingFang SC", 13, "bold"))

    def _fade_in(self, top: tk.Toplevel) -> None:
        steps = [0.25, 0.55, 0.8, 0.95]

        def step(i: int = 0) -> None:
            if self.top is not top:
                return
            try:
                top.attributes("-alpha", steps[i])
            except Exception:  # noqa: BLE001
                return
            if i + 1 < len(steps):
                self._jobs.append(self.root.after(35, lambda: step(i + 1)))

        step()
