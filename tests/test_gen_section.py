"""tools/gen_section.py 的离线测试（--mock，不发网络）。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MODULE = REPO / "workspaces" / "单元测试生成模块"
COURSE = "ut-gen-course"
sys.path.insert(0, str(REPO))


def run_gen(*extra: str) -> tuple[int, dict]:
    cmd = [sys.executable, str(REPO / "tools" / "gen_section.py"),
           "--mock", "--into", MODULE.name, "--course", COURSE,
           "--emoji", "🧪", "--category", "编程基础", *extra]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    try:
        payload = json.loads(r.stdout.strip())
    except json.JSONDecodeError:
        payload = {"ok": False, "error": r.stdout + r.stderr}
    return r.returncode, payload


class GenSectionTest(unittest.TestCase):
    def setUp(self) -> None:
        shutil.rmtree(MODULE, ignore_errors=True)

    def tearDown(self) -> None:
        shutil.rmtree(MODULE, ignore_errors=True)

    def test_mock_generates_valid_course(self) -> None:
        code, payload = run_gen("--todo", "测试课：写个会数数的脚本")
        self.assertEqual(code, 0, payload)
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["added"], 3)

        course_file = next(f for f in MODULE.glob("*.json")
                           if not f.name.startswith("_"))
        # 结构能被 library 解析
        from core import library
        course = library.parse_course(course_file)
        self.assertEqual(course.id, COURSE)
        self.assertEqual(course.count, 3)

        # 代码真的跑过：真实输出写进了 output
        data = json.loads(course_file.read_text(encoding="utf-8"))
        code_step = next(s for s in data["steps"] if s.get("code") and not s.get("exercise"))
        self.assertIn("你好，陪练", code_step.get("output", ""))

        # 模块元数据 / 课程地图 / 验证记录
        self.assertTrue((MODULE / "_workspace.json").exists())
        meta = json.loads((MODULE / "_workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["category"], "编程基础")
        self.assertTrue((MODULE / f"{COURSE}.map.md").exists())
        ver = (MODULE / f"verification-{COURSE}.md").read_text(encoding="utf-8")
        self.assertIn("运行成功", ver)

    def test_second_section_appends(self) -> None:
        run_gen("--todo", "测试课：写个会数数的脚本")
        code, payload = run_gen("--todo", "测试课：写个会数数的脚本")
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["added"], 3)
        course_file = next(f for f in MODULE.glob("*.json")
                           if not f.name.startswith("_"))
        data = json.loads(course_file.read_text(encoding="utf-8"))
        self.assertEqual(len(data["steps"]), 6)  # 第一节 3 步 + 第二节 3 步

    def test_feedback_file_is_read(self) -> None:
        fb = MODULE / "feedback" / f"{COURSE}.md"
        fb.parent.mkdir(parents=True)
        fb.write_text("## 2026-01-01 12:00 · 第 1 步\nrange 没看懂第三个参数\n",
                      encoding="utf-8")
        code, payload = run_gen("--todo", "测试课：写个会数数的脚本")
        self.assertEqual(code, 0, payload)  # 能带上反馈生成，不报错

    def test_user_prompt_includes_notes(self) -> None:
        from tools import gen_section
        prompt = gen_section.build_user_prompt(
            "Redis 缓存", ["第 1 节"], "", "看不懂 hash", "想学持久化 RDB/AOF", 2,
            "喜欢：案例驱动")
        self.assertIn("第 2 节", prompt)
        self.assertIn("想学持久化 RDB/AOF", prompt)
        self.assertIn("看不懂 hash", prompt)
        self.assertIn("喜欢：案例驱动", prompt)

    def test_global_notes_are_read_during_generation(self) -> None:
        import argparse
        from tools import gen_section
        tmp = Path(tempfile.mkdtemp()) / "notes.md"
        tmp.write_text("## 2026-01-01 09:00\n想多练事务和索引\n", encoding="utf-8")
        orig = gen_section.notes.NOTES_PATH
        gen_section.notes.NOTES_PATH = tmp
        try:
            args = argparse.Namespace(
                into=MODULE.name, course=COURSE, todo="测试课：写个会数数的脚本",
                emoji="🧪", category="编程基础", desc="", mock=True, max_tokens=8000)
            result = gen_section.generate(args)
            self.assertTrue(result.get("ok"), result)  # 生成流程会读全局笔记且不崩
        finally:
            gen_section.notes.NOTES_PATH = orig

    def test_patch_inserts_after_current_step(self) -> None:
        run_gen("--todo", "测试课：写个会数数的脚本")
        code, payload = run_gen("--propose", "--at", "2",
                                "--note", "range 的第三个参数没看懂，想多练")
        self.assertEqual(code, 0, payload)
        self.assertEqual(len(payload["patch"]), 2)
        self.assertTrue(payload.get("proposal"))
        # propose 不落盘：课程文件保持 3 步
        course_file = next(f for f in MODULE.glob("*.json")
                           if not f.name.startswith("_"))
        data = json.loads(course_file.read_text(encoding="utf-8"))
        self.assertEqual(len(data["steps"]), 3)

        # 按批准方案 apply：3 步 → 2 补课 + 3 重构尾巴 = 7 步
        plan = {"into": MODULE.name, "course": COURSE, "patch": payload["patch"],
                "patch_at": payload["patch_at"], "proposal": payload["proposal"],
                "note": "range 没看懂"}
        plan_file = MODULE.parent / "ut-apply-plan.json"
        plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        try:
            code2, payload2 = run_gen("--apply", "--plan", str(plan_file))
        finally:
            plan_file.unlink(missing_ok=True)
        self.assertEqual(code2, 0, payload2)
        self.assertEqual(payload2["added"], 2)
        self.assertEqual(payload2["replaced"], 3)
        data = json.loads(course_file.read_text(encoding="utf-8"))
        titles = [s["title"] for s in data["steps"]]
        self.assertEqual(len(data["steps"]), 7)
        self.assertTrue(data["steps"][2]["title"].startswith("补"), data["steps"][2])
        self.assertIn("重构：抽一个倒计数函数", titles)
        self.assertTrue(data["steps"][5].get("exercise"))  # 新尾巴里的练习步
        ver = (MODULE / f"verification-{COURSE}.md").read_text(encoding="utf-8")
        self.assertIn("补课", ver)
        self.assertIn("重构", ver)
        m = (MODULE / f"{COURSE}.map.md").read_text(encoding="utf-8")
        self.assertIn("待生成", m)

    def test_propose_without_restructure(self) -> None:
        run_gen("--todo", "测试课：写个会数数的脚本")
        code, payload = run_gen("--propose", "--at", "2", "--note", "不需要重构")
        self.assertEqual(code, 0, payload)
        self.assertIsNone(payload.get("proposal"))
        self.assertEqual(len(payload["patch"]), 2)

    def test_patch_prompt_includes_note_and_current_step(self) -> None:
        from tools import gen_section
        prompt = gen_section.build_patch_prompt(
            "Redis 高级", "缓存一致性", "先改 DB 再删缓存", "删缓存失败怎么办？")
        self.assertIn("删缓存失败怎么办？", prompt)
        self.assertIn("缓存一致性", prompt)
        self.assertIn("《Redis 高级》", prompt)

    def test_bad_course_id_fails_cleanly(self) -> None:
        code, payload = run_gen("--course", "bad/id!")
        self.assertNotEqual(code, 0)
        self.assertFalse(payload.get("ok"))


if __name__ == "__main__":
    unittest.main()
