"""core/notes.py 的测试：随手记的写入与读取。"""

from __future__ import annotations

import tempfile
import unittest
import os
from pathlib import Path

from core import notes

REPO = Path(__file__).resolve().parent.parent


class NotesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._orig = notes.NOTES_PATH
        self.tmp = Path(tempfile.mkdtemp()) / "notes.md"
        notes.NOTES_PATH = self.tmp

    def tearDown(self) -> None:
        notes.NOTES_PATH = self._orig

    def test_append_and_read_roundtrip(self) -> None:
        notes.append("我想学 Redis 持久化", "《Redis 基本操作》第 2 步")
        text = notes.read()
        self.assertIn("我想学 Redis 持久化", text)
        self.assertIn("《Redis 基本操作》第 2 步", text)
        self.assertTrue(text.startswith("## "))

    def test_read_empty_when_missing(self) -> None:
        self.assertEqual(notes.read(), "")

    def test_read_truncates_to_recent(self) -> None:
        for i in range(5):
            notes.append(f"第 {i} 条")
        short = notes.read(max_chars=100)
        self.assertLessEqual(len(short), 100)
        self.assertIn("第 4 条", short)  # 最新的在尾部，截断后仍在

    def test_app_dialog_saves_note(self) -> None:
        os.environ["COACH_NO_PROGRESS"] = "1"
        import sys
        import tkinter as tk
        sys.path.insert(0, str(REPO))
        from app import CoachApp

        root = tk.Tk()
        app = CoachApp(root)
        notes.NOTES_PATH = self.tmp
        app.open_notes()
        root.update()
        win = app._notes_win

        def find(w, pred):
            for ch in w.winfo_children():
                if pred(ch):
                    return ch
                r = find(ch, pred)
                if r is not None:
                    return r
            return None

        entry = find(win, lambda w: isinstance(w, tk.Text) and str(w.cget("state")) == "normal")
        self.assertIsNotNone(entry)
        entry.insert("1.0", "想学 CompletableFuture 的坑")
        btn = find(win, lambda w: isinstance(w, tk.Label) and w.cget("text") == "保存")
        self.assertIsNotNone(btn)
        btn.event_generate("<Button-1>")
        root.update()
        self.assertIn("想学 CompletableFuture 的坑", self.tmp.read_text(encoding="utf-8"))
        root.destroy()


if __name__ == "__main__":
    unittest.main()
