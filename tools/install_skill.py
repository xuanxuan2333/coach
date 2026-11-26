#!/usr/bin/env python3
"""把「课程作者」技能装到 ~/.dsh/skills，供 DSH 会话用 skill 工具加载。

    python3 tools/install_skill.py

装的是一个软链，指向仓库里的 skills/coach-course-author；
改了文档不用重装。SKILL.md 引用的是 docs/agent/ 下的文件。
"""

from __future__ import annotations

import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "skills" / "coach-course-author"
SKILL_HOME = Path.home() / ".dsh" / "skills"
DST = SKILL_HOME / SRC.name


def main() -> int:
    if not (SRC / "SKILL.md").exists():
        print(f"找不到技能目录：{SRC}")
        return 1

    SKILL_HOME.mkdir(parents=True, exist_ok=True)
    if DST.is_symlink() or DST.is_file():
        DST.unlink()
    elif DST.exists():
        print(f"{DST} 已经是一个真实目录，先手动挪走再安装。")
        return 1

    os.symlink(SRC, DST, target_is_directory=True)
    print(f"✓ 已安装：{DST}")
    print(f"  → {SRC}")
    print()
    print("新开一个会话，用 skill 工具加载 coach-course-author 就能用。")
    print("（当前已开的会话可能还看不到，重启 Desktop 或新会话即可。）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
