"""把教程里写的「文字锚点」匹配到截图识别结果上，算出该指哪儿。"""

from __future__ import annotations

import difflib
import re
import unicodedata

MIN_SCORE = 0.72

# 界面上常见的装饰字符，匹配前去掉
_JUNK = re.compile(r"[\s\u00a0\u200b·•・\-—–|｜]+")
# 界面上文字前面的图标占位符，展示时去掉
_LEADING = re.compile(r"^[^\w\u4e00-\u9fff]+")
_KEEP = re.compile(r"[^0-9a-z\u4e00-\u9fff+.#/]")


def norm(text: str) -> str:
    """归一化：全角转半角、转小写、去空格和装饰符号。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = _JUNK.sub("", text)
    return _KEEP.sub("", text)


def _is_word(ch: str) -> bool:
    if ch.isascii():
        return ch.isalnum()
    return "\u4e00" <= ch <= "\u9fff" or ch.isalpha()


def clean(text: str) -> str:
    """去掉 OCR 结果开头的图标符号，例如「④ 新会话」-> 「新会话」。"""
    raw = (text or "").strip()
    i = 0
    while i < len(raw) and not _is_word(raw[i]):
        i += 1
    out = raw[i:].strip()
    return out or raw


def score(anchor: str, line: str) -> float:
    """0~1，越大越像。anchor / line 都应该是 norm() 过的。"""
    if not anchor or not line:
        return 0.0
    if anchor == line:
        return 1.0
    if anchor in line:
        # 「New Project」匹配到「newproject▸」这种，多出来的字越多扣分越多
        extra = len(line) - len(anchor)
        return max(0.62, 0.96 - 0.015 * extra)
    if len(anchor) >= 3 and line in anchor:
        return 0.58
    ratio = difflib.SequenceMatcher(None, anchor, line).ratio()
    return ratio * 0.88 if ratio >= 0.80 else 0.0


def locate(lines: list[dict], anchors: list[str], screen: tuple[int, int],
           scale: float = 2.0) -> dict | None:
    """在一屏文字里找锚点。

    lines: ocr.recognize() 的结果（归一化坐标）
    anchors: 按优先级排列的文字，例如 ["New Project", "新建项目"]
    screen: 屏幕尺寸，单位「点」
    scale: 截图像素 / 点（Retina 是 2）
    """
    if not lines or not anchors:
        return None
    sw, sh = screen
    best = None
    for prio, anchor in enumerate(anchors):
        a = norm(anchor)
        if not a:
            continue
        for line in lines:
            b = norm(line.get("text", ""))
            s = score(a, b)
            if s < MIN_SCORE:
                continue
            x = float(line["x"]) * sw
            y = float(line["y"]) * sh
            w = float(line["w"]) * sw
            h = float(line["h"]) * sh
            cand = {
                "found": True,
                "anchor": anchor,
                "text": line.get("text", ""),
                "label": clean(line.get("text", "")),
                "score": round(s, 3),
                "prio": prio,
                "conf": line.get("conf", 0.0),
                "rect": (x, y, w, h),
                "center": (x + w / 2, y + h / 2),
                "line": line,
            }
            # 分数优先；同分时选优先级高（锚点列表里靠前）的
            if best is None or (cand["score"], -cand["prio"]) > (best["score"], -best["prio"]):
                best = cand
    if not best:
        return None
    best["screen"] = (sw, sh)
    best["scale"] = scale
    return best


def clickable(lines: list[dict], limit: int = 40) -> list[dict]:
    """把一屏里像「能点的东西」的文字按从上到下、从左到右排出来。"""
    items = [ln for ln in lines if norm(ln.get("text", ""))]
    items.sort(key=lambda ln: (round(ln["y"] * 40), ln["x"]))
    out = []
    seen = set()
    for ln in items:
        key = norm(ln["text"])
        if key in seen or len(key) < 2:
            continue
        seen.add(key)
        out.append(ln)
    return out[:limit]
