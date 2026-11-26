"""学习进度：记住每门课学到第几步。

存 `coach/.progress.json`，纯标准库、无 Tk 依赖，方便单测。
文件损坏、目录不可写都只是「这次不记」，不能影响启动。
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DEFAULT_PATH = BASE / ".progress.json"


class Progress:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else DEFAULT_PATH
        self._data: dict | None = None

    # ---------- 读写 ----------
    def _load(self) -> dict:
        if self._data is not None:
            return self._data
        data: dict = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except (OSError, ValueError):
            data = {}
        courses = data.get("courses")
        self._data = {"version": 1,
                      "courses": courses if isinstance(courses, dict) else {}}
        return self._data

    def _flush(self) -> None:
        if os.environ.get("COACH_NO_PROGRESS"):
            return
        data = self._load()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".progress-", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, self.path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        except OSError:
            # 只读目录 / 权限问题：内存里仍然有效，不影响这次学习。
            pass

    @staticmethod
    def _key(ws_id: str, course_id: str) -> str:
        return f"{ws_id}/{course_id}"

    # ---------- 查询 ----------
    def get(self, ws_id: str, course_id: str) -> dict:
        item = self._load()["courses"].get(self._key(ws_id, course_id))
        if not isinstance(item, dict):
            return {}
        try:
            step = int(item.get("step") or 0)
        except (TypeError, ValueError):
            step = 0
        return {"step": max(0, step), "done": bool(item.get("done")),
                "updated_at": str(item.get("updated_at") or "")}

    def completed(self, ws_id: str, course_ids: list[str]) -> int:
        return sum(1 for cid in course_ids if self.get(ws_id, cid).get("done"))

    def percent(self, ws_id: str, course_id: str, count: int) -> int:
        """这门课完成到百分之多少（按步数算，学完记 100）。"""
        saved = self.get(ws_id, course_id)
        if saved.get("done"):
            return 100
        count = max(1, int(count))
        step = min(max(0, saved.get("step", 0)), count)
        return int(round(step / count * 100))

    # ---------- 写入 ----------
    def save_step(self, ws_id: str, course_id: str, step: int, count: int,
                  done: bool | None = None) -> None:
        data = self._load()
        key = self._key(ws_id, course_id)
        old = data["courses"].get(key) if isinstance(data["courses"].get(key), dict) else {}
        entry = {
            "step": max(0, int(step)),
            "count": max(1, int(count)),
            "done": bool(old.get("done")) if done is None else bool(done),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        data["courses"][key] = entry
        self._flush()

    def mark_done(self, ws_id: str, course_id: str, step: int, count: int) -> None:
        self.save_step(ws_id, course_id, step, count, done=True)

    def reset(self, ws_id: str, course_id: str) -> None:
        data = self._load()
        data["courses"].pop(self._key(ws_id, course_id), None)
        self._flush()

    def reset_all(self) -> None:
        self._data = {"version": 1, "courses": {}}
        self._flush()
