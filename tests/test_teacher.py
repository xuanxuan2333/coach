"""「对老师说」自然语言入口 + bulk 重复步骤跳过的测试（离线）。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app import CoachApp  # noqa: E402

# 整个测试进程共用一个 Tk root：中途销毁 root 会让 Aqua 的共享事件队列
# 在 dispatch 残留 after 时出错，卡死后面的 update()。
_ROOT = tk.Tk()
_ROOT.withdraw()


class _TkTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = _ROOT


class TeacherChatTest(_TkTestCase):
    def setUp(self) -> None:
        self.app = CoachApp(self.root)

    def test_random_request_goes_to_teacher(self) -> None:
        res = self.app._classify_teacher_input("随便给我上课")
        self.assertEqual(res["kind"], "teacher")

    def test_plan_todo_match(self) -> None:
        res = self.app._classify_teacher_input("我想学 Redis 高级")
        self.assertEqual(res["kind"], "todo")
        self.assertEqual(res["item"]["course"], "redis-advanced")

    def test_existing_course_match(self) -> None:
        res = self.app._classify_teacher_input("我想学 LangChain")
        self.assertEqual(res["kind"], "course")
        self.assertEqual(res["ws"].name, "学习 LangChain")

    def test_unknown_topic_offers_generate(self) -> None:
        res = self.app._classify_teacher_input("我想学星际飞船引擎调参")
        self.assertEqual(res["kind"], "generate")
        self.assertIn("星际飞船", res["topic"])


class BulkSkipTest(_TkTestCase):
    def setUp(self) -> None:
        os.environ["COACH_NO_PROGRESS"] = "1"  # 不写真实进度
        self.tmp = Path(tempfile.mkdtemp())
        mod = self.tmp / "测试bulk模块"
        mod.mkdir()
        (mod / "_workspace.json").write_text(
            json.dumps({"name": "测试bulk模块", "emoji": "🧪"}, ensure_ascii=False),
            encoding="utf-8")
        course = {"id": "bulk-test", "title": "重复操作课", "format_version": 2,
                  "steps": [
                      {"title": "第一步：学会一招", "say": "做一遍"},
                      {"title": "重复 1", "say": "同样操作", "bulk": True,
                       "bulk_tip": "给另外三个按钮绑定同样的事件"},
                      {"title": "重复 2", "say": "同样操作", "bulk": True},
                      {"title": "重复 3", "say": "同样操作", "bulk": True},
                      {"title": "收尾", "say": "检查一遍"},
                  ]}
        (mod / "01-bulk.json").write_text(
            json.dumps(course, ensure_ascii=False), encoding="utf-8")
        from core import library
        ws_list, problems = library.load_all(self.tmp)
        self.ws = ws_list[0]
        self.assertEqual(problems, [])
        self.app = CoachApp(self.root)
        self.app.workspaces = [self.ws]
        self.app.categories = library.group_by_category([self.ws])
        self.app.ws_index = 0

    def tearDown(self) -> None:
        os.environ.pop("COACH_NO_PROGRESS", None)

    def test_bulk_run_and_skip(self) -> None:
        course = self.ws.courses[0]
        self.assertEqual(course.steps[1].bulk, True)
        self.assertEqual(course.steps[1].bulk_tip, "给另外三个按钮绑定同样的事件")
        self.assertEqual(course.steps[4].bulk, False)

        self.app.show_player(0, step=1)
        self.root.update()
        self.assertTrue(self.app.bulk_box.winfo_ismapped())
        self.assertEqual(self.app._bulk_run(), 3)
        self.app._skip_bulk()
        self.root.update()
        self.assertEqual(self.app.step_index, 4)  # 跳过 3 步，直接到收尾
        self.assertEqual(self.app._current()[2].title, "收尾")

    def test_bulk_parse_via_library(self) -> None:
        from core import library
        course = library.parse_course(self.ws.courses[0].path)
        self.assertTrue(course.steps[2].bulk)
        self.assertEqual(course.steps[0].bulk, False)


class DiffCheckTest(_TkTestCase):
    """diff 定位 + 「检验我的修改」流程（mock AI）。"""

    def setUp(self) -> None:
        os.environ["COACH_NO_PROGRESS"] = "1"
        self.tmp = Path(tempfile.mkdtemp())
        self.file = self.tmp / "app.py"
        self.file.write_text("def greet():\n    return \"hi\"\n", encoding="utf-8")
        mod = self.tmp / "测试diff模块"
        mod.mkdir()
        (mod / "_workspace.json").write_text(
            json.dumps({"name": "测试diff模块", "emoji": "🧪"}, ensure_ascii=False),
            encoding="utf-8")
        course = {"id": "diff-test", "title": "改代码课", "format_version": 2,
                  "steps": [
                      {"title": "先看一眼", "say": "看一下 greet"},
                      {"title": "给 greet 加感叹号", "say": "改 greet 的返回值",
                       "diff": True, "file": str(self.file),
                       "code": "  def greet():\n-    return \"hi\"\n+    return \"hi!\"\n"},
                  ]}
        (mod / "01-diff.json").write_text(
            json.dumps(course, ensure_ascii=False), encoding="utf-8")
        from core import library
        ws_list, problems = library.load_all(self.tmp)
        self.ws = ws_list[0]
        self.app = CoachApp(self.root)
        self.app.workspaces = [self.ws]
        self.app.categories = library.group_by_category([self.ws])
        self.app.ws_index = 0

    def tearDown(self) -> None:
        os.environ.pop("COACH_NO_PROGRESS", None)

    def test_snippet_locates_anchor(self) -> None:
        content = "\n".join(f"line {i}" for i in range(80)) + "\nMARKER_HERE\n" + "tail\n"
        out = CoachApp._diff_snippet("  MARKER_HERE\n+ x\n", content)
        self.assertIn("MARKER_HERE", out)
        self.assertIn("tail", out)

    def test_snippet_missing_anchor_truncates_head(self) -> None:
        content = "x" * 8000
        out = CoachApp._diff_snippet("  nowhere\n+ y\n", content)
        self.assertEqual(len(out), 6000)

    def test_library_parses_file_field(self) -> None:
        from core import library
        course = library.parse_course(self.ws.courses[0].path)
        self.assertEqual(course.steps[1].file, str(self.file))
        self.assertTrue(course.steps[1].diff)

    def test_diff_legend_appears_once(self) -> None:
        self.app.show_player(0, step=1)
        self.root.update()
        content = self.app.extra_text.get("1.0", "end-1c")
        self.assertEqual(content.count("＋ 新增"), 1)  # 图例只出现一次
        self.assertIn('return "hi!"', content)
        self.assertIn("改文件", self.app.extra_title.cget("text"))

    def test_check_edit_flow(self) -> None:
        from core import ai as aimod
        real_ask = aimod.ask
        aimod.ask = lambda messages, image=None, timeout=120, max_tokens=1200: "改对了 🎉 没漏"
        try:
            self.app.show_player(0, step=1)
            self.root.update()
            self.app._check_edit()
            self.root.update()
            self.assertTrue(self.app._check_busy)
            import time
            deadline = time.time() + 20
            while self.app._check_busy and time.time() < deadline:
                self.root.update()
                time.sleep(0.05)
            self.root.update()
            win = getattr(self.app, "_check_win", None)
            self.assertTrue(win is not None and win.winfo_exists())
            texts = []

            def walk(w):
                for ch in w.winfo_children():
                    if isinstance(ch, tk.Text):
                        texts.append(ch.get("1.0", "end-1c"))
                    walk(ch)
            walk(win)
            self.assertTrue(any("改对了" in t for t in texts))
        finally:
            aimod.ask = real_ask


if __name__ == "__main__":
    unittest.main()
