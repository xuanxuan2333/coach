"""学员画像：喜好 / 兴趣 / 短板，供所有 AI 生成和引导参考。

存 coach/profile.json（个人数据，.gitignore 已排除）。
记录来源：随手记里的「喜欢/不喜欢/感兴趣」、心血来潮的主题、
以及以后可以加的自动统计。生成课程、现场提案、问老师时都会带上画像。
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PROFILE_PATH = BASE / "profile.json"

DEFAULT = {
    "version": 1,
    "likes": [],        # 喜欢的学习方式/内容
    "dislikes": [],     # 不喜欢的（以后避开）
    "interests": [],    # 最近感兴趣的主题
    "weak": [],         # 自己觉得薄弱的地方
    "pace": "正常",     # 节奏：慢一点 / 正常 / 快一点
}

_KINDS = ("likes", "dislikes", "interests", "weak")
_LABELS = {"likes": "喜欢", "dislikes": "不喜欢",
           "interests": "最近感兴趣", "weak": "薄弱点"}


def load() -> dict:
    try:
        data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**DEFAULT, **data}
    except (OSError, ValueError):
        pass
    return dict(DEFAULT)


def save(profile: dict) -> None:
    PROFILE_PATH.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def record(kind: str, text: str) -> None:
    """记一条偏好（去重，每类最多留 8 条）。"""
    if kind not in _KINDS:
        return
    text = " ".join(text.split())
    if not text:
        return
    p = load()
    lst = list(p.get(kind) or [])
    if text not in lst:
        lst.append(text)
        p[kind] = lst[-8:]
        save(p)


def text(max_chars: int = 800) -> str:
    """画像的紧凑文本（喂给 AI 提示词）。"""
    p = load()
    parts = []
    for key in _KINDS:
        items = p.get(key) or []
        if items:
            parts.append(f"{_LABELS[key]}：" + "、".join(items[:6]))
    if p.get("pace") and p["pace"] != "正常":
        parts.append(f"节奏：{p['pace']}")
    out = "；".join(parts)
    return out[:max_chars]
