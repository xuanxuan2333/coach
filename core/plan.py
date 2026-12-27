"""求职冲刺课程表：plan.json

课程表是「阶段性主题 → 每门课」的清单，指向 workspaces/ 里已有的课程；
还没写的主题用 {"todo": "..."} 占位（点一下会复制「让 AI 生成这课」的指令）。

完成度不单独存：直接用 core/progress.py 里每门课的 done/step 算。
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PLAN_PATH = BASE / "plan.json"

DEFAULT: dict = {
    "version": 1,
    "goal": "",
    "minutes_per_day": 120,
    "stages": [],
}


def load() -> dict:
    try:
        data = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            merged = {**DEFAULT, **data}
            if not isinstance(merged.get("stages"), list):
                merged["stages"] = []
            return merged
    except (OSError, ValueError):
        pass
    return DEFAULT


def stages() -> list[dict]:
    return load().get("stages") or []


def goal() -> str:
    return str(load().get("goal") or "")


def minutes_per_day() -> int:
    try:
        return int(load().get("minutes_per_day") or 120)
    except (TypeError, ValueError):
        return 120
