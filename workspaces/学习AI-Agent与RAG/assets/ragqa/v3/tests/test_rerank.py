"""rerank 的单元测试：重叠分有界、重排能改顺序。"""

import unittest

from ragqa.rerank import overlap_score, rerank


class RerankTest(unittest.TestCase):
    def test_overlap_range(self):
        s = overlap_score("检索 生成", "检索和生成是核心")
        self.assertGreater(s, 0)
        self.assertLessEqual(s, 1)

    def test_rerank_rescores(self):
        hits = [
            {"score": 0.5, "id": "a", "doc": "d", "text": "完全无关的内容内容"},
            {"score": 0.4, "id": "b", "doc": "d", "text": "检索 检索 检索"},
        ]
        out = rerank("检索", hits, w=1.0)
        self.assertEqual(out[0]["id"], "b")


if __name__ == "__main__":
    unittest.main()
