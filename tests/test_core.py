"""核心逻辑测试：文字定位、课程加载、AI key 查找。不依赖 GUI，不联网。

跑：python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import ai, library, locator, progress  # noqa: E402


def line(text, x, y, w=100, h=20, conf=0.9):
    return {"text": text, "conf": conf, "x": x, "y": y,
            "w": w / 1470, "h": h / 956}


class LocatorTest(unittest.TestCase):
    def setUp(self):
        self.lines = [
            line("File", 0.05, 0.02),
            line("New Project", 0.40, 0.30, w=160),
            line("新建项目", 0.40, 0.36, w=120),
            line("Open", 0.40, 0.25),
            line("④ 新会话", 0.10, 0.17, w=120),
        ]

    def test_finds_english_anchor(self):
        r = locator.locate(self.lines, ["New Project"], (1470, 956))
        self.assertIsNotNone(r)
        self.assertEqual(r["text"], "New Project")

    def test_finds_chinese_anchor(self):
        r = locator.locate(self.lines, ["新建项目"], (1470, 956))
        self.assertIsNotNone(r)
        self.assertEqual(r["text"], "新建项目")

    def test_label_strips_icon(self):
        r = locator.locate(self.lines, ["新会话"], (1470, 956))
        self.assertEqual(r["label"], "新会话")

    def test_priority_order(self):
        r = locator.locate(self.lines, ["Open", "New Project"], (1470, 956))
        self.assertEqual(r["text"], "Open")

    def test_missing_returns_none(self):
        self.assertIsNone(locator.locate(self.lines, ["蓝色独角兽"], (1470, 956)))

    def test_rect_in_points(self):
        r = locator.locate(self.lines, ["New Project"], (1470, 956))
        x, y, _w, _h = r["rect"]
        self.assertAlmostEqual(x, 0.40 * 1470, places=1)
        self.assertAlmostEqual(y, 0.30 * 956, places=1)

    def test_norm_and_score(self):
        self.assertEqual(locator.norm("New Project ▸"), "newproject")
        self.assertEqual(locator.score("newproject", "newproject"), 1.0)
        self.assertGreater(locator.score("newproject", "newprojectcreate"), 0.8)


class LibraryTest(unittest.TestCase):
    def test_builtin_workspaces_load(self):
        workspaces, problems = library.load_all()
        self.assertEqual(problems, [])
        self.assertTrue(workspaces, "仓库里至少应该有一个课程模块")
        names = {w.name for w in workspaces}
        for ws in workspaces:
            self.assertTrue(ws.courses, f"{ws.name} 没有课程")
            for course in ws.courses:
                self.assertIs(course.workspace, ws)
                self.assertGreaterEqual(course.count, 1)
        # 外部课程仓库在本机是软链；干净克隆里没有也正常，有就要能加载
        for name in ("学习 Unity3D", "学习 Blender"):
            link = Path(__file__).resolve().parent.parent / "workspaces" / name
            if link.exists():
                self.assertIn(name, names)

    def test_parse_course_rejects_bad_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.json"
            p.write_text(json.dumps({"title": "x", "steps": []}), encoding="utf-8")
            with self.assertRaises(library.CourseError):
                library.parse_course(p)

    def test_parse_course_rejects_bad_find(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.json"
            p.write_text(json.dumps({"steps": [{"title": "a", "say": "b", "find": {"x": 1}}]}),
                         encoding="utf-8")
            with self.assertRaises(library.CourseError):
                library.parse_course(p)

    def test_media_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text(json.dumps({
                "title": "带图的课",
                "steps": [
                    {"title": "a", "say": "b",
                     "media": [{"type": "gif", "src": "assets/x.gif", "caption": "动图"},
                               "assets/y.png"]},
                    {"title": "c", "say": "d", "image": "assets/z.png"},
                ],
            }, ensure_ascii=False), encoding="utf-8")
            course = library.parse_course(p)
            self.assertEqual(len(course.steps[0].media), 2)
            self.assertEqual(course.steps[0].media[0].type, "gif")
            self.assertEqual(course.steps[0].media[1].type, "image")
            self.assertEqual(course.steps[1].media[0].src, "assets/z.png")

    def test_output_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text(json.dumps({
                "steps": [{"title": "跑命令", "say": "复制命令",
                           "code": "python -V", "output": "Python 3.12.4"}],
            }, ensure_ascii=False), encoding="utf-8")
            course = library.parse_course(p)
            self.assertEqual(course.steps[0].output, "Python 3.12.4")

    def test_output_must_be_string(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text(json.dumps({
                "steps": [{"title": "a", "say": "b", "output": 123}],
            }), encoding="utf-8")
            with self.assertRaises(library.CourseError):
                library.parse_course(p)

    def test_media_bad_type_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            p.write_text(json.dumps({
                "steps": [{"title": "a", "say": "b",
                           "media": [{"type": "video", "src": "x.mp4"}]}],
            }), encoding="utf-8")
            with self.assertRaises(library.CourseError):
                library.parse_course(p)

    def _make_workspace(self, root: Path, name: str, category: str, order: int,
                        courses: list[tuple[str, str, list[str]]]) -> None:
        d = root / name
        d.mkdir()
        (d / "_workspace.json").write_text(json.dumps(
            {"name": name, "category": category, "order": order}, ensure_ascii=False),
            encoding="utf-8")
        for i, (cid, title, tags) in enumerate(courses):
            (d / f"{i + 1:02d}-{cid}.json").write_text(json.dumps(
                {"id": cid, "title": title, "tags": tags,
                 "steps": [{"title": "s", "say": "t"}]}, ensure_ascii=False),
                encoding="utf-8")

    def test_category_grouping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_categories.json").write_text(json.dumps(
                {"甲类": {"emoji": "🎮", "order": 1}, "乙类": {"emoji": "🤖", "order": 2}},
                ensure_ascii=False), encoding="utf-8")
            self._make_workspace(root, "A", "乙类", 5, [("a1", "A 的课", [])])
            self._make_workspace(root, "B", "甲类", 9, [("b1", "B 的课", [])])
            self._make_workspace(root, "C", "", 1, [("c1", "C 的课", [])])

            workspaces, problems = library.load_all(root)
            self.assertEqual(problems, [])
            cats = library.group_by_category(workspaces, root)
            self.assertEqual([c[0] for c in cats], ["甲类", "乙类", "未分类"])
            self.assertEqual(cats[0][1], "🎮")
            self.assertEqual([w.name for w in cats[0][2]], ["B"])

    def test_search_ranking_and_filtering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_workspace(root, "Blender", "游戏引擎", 1, [
                ("mat", "认识材质", ["材质"]),
                ("cube", "第一个立方体", ["建模"]),
            ])
            self._make_workspace(root, "Unity3D", "游戏引擎", 2, [
                ("ui", "UI 基础：HUD 与锚点", ["UI"]),
            ])
            workspaces, _ = library.load_all(root)
            hits = library.search(workspaces, "材质")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0][1].id, "mat")
            # 模块名也能搜到，但排在课程名命中之后
            hits = library.search(workspaces, "unity")
            self.assertEqual(hits[0][0].name, "Unity3D")
            self.assertEqual(library.search(workspaces, "  "), [])

    def test_step_scaffold(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / "m"
            d.mkdir()
            (d / "_workspace.json").write_text(json.dumps({"name": "m"}), encoding="utf-8")
            (d / "01.json").write_text(json.dumps({
                "id": "c", "title": "课",
                "steps": [{"title": "s", "say": "t", "scaffold": "scripts/a.sh"}],
            }, ensure_ascii=False), encoding="utf-8")
            workspaces, problems = library.load_all(root)
            self.assertEqual(problems, [])
            self.assertEqual(workspaces[0].courses[0].steps[0].scaffold, "scripts/a.sh")

    def test_workspace_meta_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "B").mkdir()
            (root / "B" / "_workspace.json").write_text(
                json.dumps({"name": "乙模块", "emoji": "🎯", "order": 1}), encoding="utf-8")
            (root / "A").mkdir()
            (root / "A" / "01.json").write_text(
                json.dumps({"id": "a1", "title": "课程一",
                            "steps": [{"title": "s", "say": "t"}]}), encoding="utf-8")
            workspaces, problems = library.load_all(root)
            self.assertEqual(problems, [])
            self.assertEqual([w.name for w in workspaces], ["乙模块", "A"])
            self.assertEqual(workspaces[0].emoji, "🎯")
            self.assertEqual(workspaces[1].courses[0].title, "课程一")


class AITest(unittest.TestCase):
    def test_key_from_env(self):
        import os
        old = os.environ.get("DEEPSEEK_API_KEY")
        os.environ["DEEPSEEK_API_KEY"] = "sk-test"
        try:
            self.assertEqual(ai.api_key(), "sk-test")
        finally:
            if old is None:
                os.environ.pop("DEEPSEEK_API_KEY", None)
            else:
                os.environ["DEEPSEEK_API_KEY"] = old

    def test_system_prompt_mentions_bilingual(self):
        self.assertIn("中英", ai.SYSTEM_PROMPT)


class ProgressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / ".progress.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_resume(self):
        p = progress.Progress(self.path)
        p.save_step("ws", "course", 3, 8)
        got = p.get("ws", "course")
        self.assertEqual(got["step"], 3)
        self.assertFalse(got["done"])
        # 新实例从磁盘读，模拟重启
        p2 = progress.Progress(self.path)
        self.assertEqual(p2.get("ws", "course")["step"], 3)

    def test_done_survives_step_update(self):
        p = progress.Progress(self.path)
        p.mark_done("ws", "course", 7, 8)
        p.save_step("ws", "course", 0, 8)
        self.assertTrue(p.get("ws", "course")["done"])

    def test_reset(self):
        p = progress.Progress(self.path)
        p.save_step("ws", "course", 2, 5)
        p.reset("ws", "course")
        self.assertEqual(p.get("ws", "course"), {})

    def test_corrupt_file_is_ignored(self):
        self.path.write_text("{not json", encoding="utf-8")
        p = progress.Progress(self.path)
        self.assertEqual(p.get("ws", "course"), {})
        p.save_step("ws", "course", 1, 2)
        self.assertEqual(p.get("ws", "course")["step"], 1)

    def test_percent(self):
        p = progress.Progress(self.path)
        p.save_step("ws", "course", 3, 10)
        self.assertEqual(p.percent("ws", "course", 10), 30)
        p.mark_done("ws", "course", 9, 10)
        self.assertEqual(p.percent("ws", "course", 10), 100)
        p.reset("ws", "course")
        self.assertEqual(p.percent("ws", "course", 10), 0)

    def test_completed_count(self):
        p = progress.Progress(self.path)
        p.mark_done("ws", "a", 0, 3)
        p.mark_done("ws", "c", 0, 3)
        p.save_step("ws", "b", 1, 3)
        self.assertEqual(p.completed("ws", ["a", "b", "c"]), 2)

if __name__ == "__main__":
    unittest.main()

