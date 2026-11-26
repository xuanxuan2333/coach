#!/usr/bin/env python3
"""UI 冒烟测试：把所有课程的每一步都渲染一遍，检查有没有异常。

会真的弹窗（几秒钟），所以不放进 unittest 里自动跑。

    python3 scripts/smoke_ui.py

退出码 0 = 全部通过；1 = 有步骤渲染异常或窗口尺寸不合理。
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["COACH_NO_PROGRESS"] = "1"  # 冒烟测试不写学习进度

from app import CoachApp, PANEL_W, PILL_H, PILL_W  # noqa: E402


def main() -> int:
    root = tk.Tk()
    problems: list[str] = []
    steps = 0

    try:
        app = CoachApp(root)
        root.update()

        for i, ws in enumerate(app.workspaces):
            app.show_courses(i)
            root.update()
            for j, course in enumerate(ws.courses):
                app.show_player(j)
                root.update()
                app._refit()
                root.update()
                for k in range(course.count):
                    app.step_index = k
                    app.render_step()
                    root.update()
                    app._refit()
                    root.update()
                    steps += 1

                    h = root.winfo_height()
                    if not (160 <= h <= 724):
                        problems.append(f"{course.title} 第 {k + 1} 步：窗口高度异常 {h}px")
                    if app.body_text.winfo_width() < 200:
                        problems.append(f"{course.title} 第 {k + 1} 步：正文宽度异常")
                    if app.main.winfo_reqheight() > root.winfo_height() + 2:
                        problems.append(
                            f"{course.title} 第 {k + 1} 步：内容比窗口高"
                            f"（要 {app.main.winfo_reqheight()}，窗口 {root.winfo_height()}）")

        # 折叠 / 展开
        app.show_player(0, 0)
        root.update()
        app.toggle_collapse()
        root.update()
        size = (root.winfo_width(), root.winfo_height())
        if size != (PILL_W, PILL_H):
            problems.append(f"折叠后尺寸应为 {PILL_W}x{PILL_H}，实际 {size}")
        app.toggle_collapse()
        root.update()
        if root.winfo_width() != PANEL_W or root.winfo_height() < 200:
            problems.append(f"展开后尺寸异常：{root.winfo_width()}x{root.winfo_height()}")

        # AI 面板（不联网，只测渲染）
        app.open_ai()
        root.update()
        app._ai_append("ai", "按 `Command + T` 打开新标签。")
        root.update()

    except Exception:  # noqa: BLE001
        problems.append("渲染时抛异常：\n" + traceback.format_exc())
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass

    print(f"渲染了 {steps} 个步骤")
    if problems:
        print(f"✗ {len(problems)} 个问题：")
        for p in problems:
            print("  -", p)
        return 1
    print("✓ UI 冒烟测试通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
