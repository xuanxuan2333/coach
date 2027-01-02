"""tokenize 的单元测试：纯标准库 unittest（课程约束不 pip install，替代 pytest）。"""

import unittest

from ragqa.tokenize import tokenize


class TokenizeTest(unittest.TestCase):
    def test_cjk_unigrams_and_bigrams(self):
        toks = tokenize("检索生成")
        self.assertIn("检", toks)
        self.assertIn("检索", toks)

    def test_bigrams_off(self):
        self.assertNotIn("检索", tokenize("检索生成", bigrams=False))

    def test_ascii_lower(self):
        self.assertIn("graphrag", tokenize("GraphRAG 系统"))


if __name__ == "__main__":
    unittest.main()
