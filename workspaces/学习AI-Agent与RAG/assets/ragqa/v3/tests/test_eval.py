"""eval 指标的单元测试：Hit@k / 关键词召回 / MRR 的边界。"""

import unittest

from ragqa.eval import hit_at_k, key_recall, mrr


class EvalTest(unittest.TestCase):
    def test_hit(self):
        hits = [{"id": "01-rag基础#000"}]
        self.assertTrue(hit_at_k(hits, "01-rag基础", k=5))
        self.assertFalse(hit_at_k(hits, "02-分块与向量", k=5))

    def test_mrr(self):
        hits = [{"id": "x#0"}, {"id": "01-rag基础#1"}]
        self.assertAlmostEqual(mrr(hits, "01-rag基础", k=5), 0.5)

    def test_key_recall(self):
        hits = [{"text": "索引和检索都很重要"}]
        self.assertAlmostEqual(key_recall(hits, ["索引", "生成"], k=5), 0.5)


if __name__ == "__main__":
    unittest.main()
