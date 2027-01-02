"""embed 的单元测试：确定性、归一化、相似度上界。"""

import unittest

from ragqa.embed import DIM, cosine, embed


class EmbedTest(unittest.TestCase):
    def test_same_text_similarity_one(self):
        v = embed(["检索", "增强", "生成"])
        self.assertAlmostEqual(cosine(v, v), 1.0, places=6)

    def test_normalized(self):
        v = embed(["a", "b", "c"])
        self.assertAlmostEqual(sum(x * x for x in v), 1.0, places=6)

    def test_deterministic(self):
        self.assertEqual(embed(["检", "索"]), embed(["检", "索"]))

    def test_dim(self):
        self.assertEqual(len(embed(["x"])), DIM)


if __name__ == "__main__":
    unittest.main()
