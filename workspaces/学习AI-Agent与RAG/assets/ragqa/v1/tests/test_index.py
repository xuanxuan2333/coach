"""index 的单元测试：切块重叠、建索引、检索命中金文档。"""

import unittest

from ragqa.index import Index, split_chunks


class IndexTest(unittest.TestCase):
    def test_split_chunks_overlap(self):
        text = "x" * 300
        chunks = split_chunks(text, max_chars=200, overlap=40)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(chunks[0]), 200)

    def test_build_and_search(self):
        idx = Index("corpus")
        self.assertGreater(idx.build(), 0)
        hits = idx.search("RAG 的三个核心阶段是什么？", k=3)
        self.assertTrue(any("rag基础" in h["id"] for h in hits))


if __name__ == "__main__":
    unittest.main()
