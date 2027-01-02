"""retrievers 的单元测试：三种检索器都返回结果，RRF 分数有界。"""

import unittest

from ragqa.index import Index
from ragqa.retrievers import bi_search, hybrid_search, uni_search


class RetrieversTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = Index("corpus")
        cls.idx.build()

    def test_all_return_hits(self):
        for fn in (uni_search, bi_search, hybrid_search):
            hits = fn(self.idx, "RAG 的三个核心阶段", k=5)
            self.assertEqual(len(hits), 5)
            self.assertTrue(all("score" in h for h in hits))

    def test_hybrid_scores_bounded(self):
        # RRF 上界：两路都是第 1 名时 1/61 + 1/61；留 1e-4 余量给 round 进位
        hits = hybrid_search(self.idx, "重排", k=3)
        for h in hits:
            self.assertLessEqual(h["score"], 2 / 61 + 1e-4)


if __name__ == "__main__":
    unittest.main()
