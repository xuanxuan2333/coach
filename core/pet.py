"""浮窗里的桌宠：蓝色大肥鱼。

默认用 `assets/pet/pet.png`（社区二创「鲸鱼娘 / 蓝色大肥鱼」的非官方同人图，
原图来自 TreapGoGo/deepseek-whale-girl，仅作个人使用）；
如果这张图不在（干净克隆里没提交），就现场用 Canvas 画一条小蓝鲸——不依赖第三方库。

`Pet.canvas` 是可以直接 pack 的 Canvas；点它会回调 `on_click`。
"""

from __future__ import annotations

import math
import random
import tkinter as tk
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PET_IMAGE = BASE / "assets" / "pet" / "pet.png"


class Pet:
    def __init__(self, parent: tk.Misc, size: int = 36, bg: str = "#141519",
                 on_click=None) -> None:
        self.size = size
        self.canvas = tk.Canvas(parent, width=size, height=size, bg=bg,
                                highlightthickness=0, bd=0, cursor="pointinghand")
        self._phase = 0.0
        self._blink = 0
        self._next_blink = random.randint(30, 70)
        self._happy = 0
        self._photo = self._load_photo()
        if on_click is not None:
            self.canvas.bind("<Button-1>", lambda _e: on_click())
        self._tick()

    def _load_photo(self):
        # 预渲染好的小图（避免 Tk 的 subsample 把 256px 硬砍成糊图）
        exact = PET_IMAGE.with_name(f"pet-{self.size}.png")
        path = exact if exact.exists() else PET_IMAGE
        if not path.exists():
            return None
        try:
            # 显式 master：多窗口/多 root 时图片才不会串到别的 Tcl 解释器里
            photo = tk.PhotoImage(master=self.canvas, file=str(path))
            if photo.width() > self.size:
                factor = max(1, round(max(photo.width(), photo.height()) / self.size))
                photo = photo.subsample(factor, factor)
            return photo
        except tk.TclError:
            return None

    def cheer(self, frames: int = 26) -> None:
        """开心一下（里程碑 / 课程结束）。"""
        self._happy = frames

    # ---------- 动画 ----------

    def _tick(self) -> None:
        try:
            if not self.canvas.winfo_exists():
                return
        except tk.TclError:
            return
        self._phase += 0.22
        if self._happy > 0:
            self._happy -= 1
        if self._blink > 0:
            self._blink -= 1
        else:
            self._next_blink -= 1
            if self._next_blink <= 0:
                self._blink = 2
                self._next_blink = random.randint(35, 80)
        self._draw()
        try:
            self.canvas.after(110, self._tick)
        except tk.TclError:
            pass

    def _draw(self) -> None:
        self.canvas.delete("all")
        if self._photo is not None:
            if self._happy > 0:
                offset = -abs(int(round(math.sin(self._phase * 2) * 2)))
            else:
                offset = int(round(math.sin(self._phase) * 1.2))
            self.canvas.create_image(self.size // 2, self.size // 2 + offset,
                                     image=self._photo)
            return
        self._draw_whale()

    def _draw_whale(self) -> None:
        c = self.canvas
        k = self.size / 100.0
        if self._happy > 0:
            bob = -abs(math.sin(self._phase * 2)) * 4
        else:
            bob = math.sin(self._phase) * 2

        def X(v: float) -> float:
            return v * k

        def Y(v: float) -> float:
            return (v + bob) * k

        # 尾巴
        c.create_polygon(X(72), Y(50), X(96), Y(34), X(93), Y(52), X(72), Y(62),
                         fill="#2F7DD6", outline="", smooth=True)
        # 身体 + 肚子
        c.create_oval(X(6), Y(28), X(80), Y(86), fill="#4A9BF0", outline="")
        c.create_oval(X(18), Y(58), X(74), Y(84), fill="#CFEBFF", outline="")
        # 鳍
        c.create_polygon(X(30), Y(70), X(22), Y(88), X(48), Y(82),
                         fill="#2F7DD6", outline="", smooth=True)
        # 眼睛（会眨）
        if self._blink > 0:
            c.create_line(X(27), Y(52), X(41), Y(52), fill="#12345A",
                          width=max(1, k * 2))
            c.create_line(X(49), Y(52), X(63), Y(52), fill="#12345A",
                          width=max(1, k * 2))
        else:
            for ex in (34, 56):
                c.create_oval(X(ex - 7), Y(44), X(ex + 7), Y(60),
                              fill="#FFFFFF", outline="")
                c.create_oval(X(ex - 4), Y(48), X(ex + 4), Y(58),
                              fill="#12345A", outline="")
                c.create_oval(X(ex - 1), Y(49), X(ex + 2), Y(52),
                              fill="#FFFFFF", outline="")
        # 腮红
        c.create_oval(X(13), Y(58), X(25), Y(64), fill="#FFB7C9", outline="")
        c.create_oval(X(63), Y(58), X(75), Y(64), fill="#FFB7C9", outline="")
        # 嘴
        if self._happy > 0:
            c.create_oval(X(38), Y(62), X(52), Y(74), fill="#FF7B9C", outline="")
        else:
            c.create_arc(X(36), Y(58), X(54), Y(72), start=200, extent=140,
                         style="arc", outline="#12345A", width=max(1, k * 2))
        # 喷水
        for dx, dy in ((44, 10), (34, 14), (54, 14)):
            c.create_oval(X(dx), Y(dy), X(dx + 6), Y(dy + 6),
                          fill="#A9D9FF", outline="")
        # 开心时的小星星
        if self._happy > 0:
            for sx, sy in ((80, 18), (16, 22), (88, 72)):
                c.create_oval(X(sx - 2), Y(sy - 2), X(sx + 2), Y(sy + 2),
                              fill="#FFF2A8", outline="")
