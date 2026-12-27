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


class _TkTestCase(unittest.TestCase):
    """共享一个 Tk root：同一进程里反复建 root 会让 PhotoImage 失效。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.root.destroy()
        except tk.TclError:
            pass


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


if __name__ == "__main__":
    unittest.main()
