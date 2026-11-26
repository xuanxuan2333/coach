#!/usr/bin/env python3
"""新建一个模块（工作区）。

    python3 tools/new_workspace.py 学习Figma --emoji 🎨 --desc "界面设计与原型"

会在 workspaces/ 下建好目录和 _workspace.json，然后把课程 json 丢进去就行。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
WORKSPACES = BASE / "workspaces"


def main() -> int:
    parser = argparse.ArgumentParser(description="新建一个模块（工作区）")
    parser.add_argument("name", help="模块名，例如 学习Figma")
    parser.add_argument("--emoji", default="📚", help="列表里的图标，默认 📚")
    parser.add_argument("--desc", default="", help="一句话描述")
    parser.add_argument("--order", type=int, default=None, help="排序，默认排在最后")
    parser.add_argument("--category", default="未分类",
                        help="所属大类（首页按大类分组），默认「未分类」")
    args = parser.parse_args()

    name = args.name.strip()
    if not name or "/" in name or name.startswith("."):
        print("模块名不合法（不能带斜杠、不能以点开头）", file=sys.stderr)
        return 1

    directory = WORKSPACES / name
    if directory.exists():
        print(f"「{name}」已经存在了：{directory}", file=sys.stderr)
        return 1

    WORKSPACES.mkdir(exist_ok=True)
    order = args.order
    if order is None:
        existing = []
        for meta in WORKSPACES.glob("*/_workspace.json"):
            try:
                existing.append(int(json.loads(meta.read_text(encoding="utf-8")).get("order", 0)))
            except (ValueError, OSError, json.JSONDecodeError):
                pass
        order = (max(existing) if existing else 0) + 1

    directory.mkdir(parents=True)
    (directory / "_workspace.json").write_text(
        json.dumps({"name": name, "emoji": args.emoji, "desc": args.desc,
                    "order": order, "category": args.category},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"✓ 建好了：{directory}")
    print(f"  下一步：把课程 json 放进这个目录（格式见 docs/课程格式.md，模板见 docs/模板课程.json）")
    print(f"  然后打开陪练，点首页的「重新扫描」")
    print(f"  自检：python3 tools/check_courses.py workspaces/{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
