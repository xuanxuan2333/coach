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
        """Tk 测试放子进程：多 root 会让本进程的 Tcl 图片/定时器串掉。"""
        import subprocess
        import sys as _sys
        script = (
            "import os, sys, tkinter as tk\n"
            "os.environ['COACH_NO_PROGRESS'] = '1'\n"
            f"sys.path.insert(0, {str(REPO)!r})\n"
            "from core import notes, profile\n"
            "from pathlib import Path as P\n"
            f"notes.NOTES_PATH = P({str(self.tmp)!r})\n"
            f"profile.PROFILE_PATH = P({str(self.tmp.with_suffix('.profile.json'))!r})\n"
            "from app import CoachApp\n"
            "root = tk.Tk(); app = CoachApp(root)\n"
            "app.open_notes(); root.update()\n"
            "win = app._notes_win\n"
            "def find(w, pred):\n"
            "    for ch in w.winfo_children():\n"
            "        if pred(ch): return ch\n"
            "        r = find(ch, pred)\n"
            "        if r is not None: return r\n"
            "    return None\n"
            "entry = find(win, lambda w: isinstance(w, tk.Text) and str(w.cget('state')) == 'normal')\n"
            "entry.insert('1.0', '想学 CompletableFuture 的坑')\n"
            "btn = find(win, lambda w: isinstance(w, tk.Label) and w.cget('text') == '保存')\n"
            "btn.event_generate('<Button-1>'); root.update()\n"
            "assert '想学 CompletableFuture 的坑' in notes.read()\n"
            "root.destroy()\n"
            "print('OK')\n"
        )
        r = subprocess.run([_sys.executable, "-c", script], capture_output=True,
                           text=True, timeout=120)
        self.assertIn("OK", r.stdout, r.stderr)


if __name__ == "__main__":
    unittest.main()
