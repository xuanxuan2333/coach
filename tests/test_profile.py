"""core/profile.py 的测试：学员画像的写入 / 去重 / 紧凑文本。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import profile


class ProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self._orig = profile.PROFILE_PATH
        profile.PROFILE_PATH = Path(tempfile.mkdtemp()) / "profile.json"

    def tearDown(self) -> None:
        profile.PROFILE_PATH = self._orig

    def test_record_and_text(self) -> None:
        profile.record("likes", "案例驱动")
        profile.record("interests", "Kafka 幂等")
        out = profile.text()
        self.assertIn("喜欢：案例驱动", out)
        self.assertIn("最近感兴趣：Kafka 幂等", out)

    def test_dedup_and_cap(self) -> None:
        for i in range(10):
            profile.record("weak", f"点{i}")
        profile.record("weak", "点1")
        p = profile.load()
        self.assertEqual(len(p["weak"]), 8)  # 上限 8 条
        self.assertIn("点9", p["weak"])       # 保留最新

    def test_unknown_kind_ignored(self) -> None:
        profile.record("bogus", "x")
        self.assertEqual(profile.load()["likes"], [])


if __name__ == "__main__":
    unittest.main()
