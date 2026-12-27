"""学员随手记：想学的东西、卡点、想法。

总笔记存 coach/notes.md（个人数据，.gitignore 里已排除）。
「生成今天这节」（tools/gen_section.py）会把总笔记和课程 feedback
一起喂给模型，让课程重心跟着学员的想法走。
"""

from __future__ import annotations

import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
NOTES_PATH = BASE / "notes.md"


def append(text: str, context: str = "") -> None:
    """追加一条笔记（带时间戳和可选上下文）。"""
    stamp = time.strftime("%Y-%m-%d %H:%M")
    header = f"## {stamp}" + (f" · {context}" if context else "")
    NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(NOTES_PATH, "a", encoding="utf-8") as fh:
        fh.write(f"\n{header}\n{text.strip()}\n")


def read(max_chars: int = 4000) -> str:
    """读最近的笔记（截尾部，最新的在最后）。"""
    try:
        text = NOTES_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return text[-max_chars:] if len(text) > max_chars else text
