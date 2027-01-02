"""graph 的单元测试：实体抽取、建图、社区发现。"""

import unittest

from ragqa.graph import build_graph, extract, find_communities


class GraphTest(unittest.TestCase):
    def test_extract(self):
        ents = extract("GraphRAG 用知识图谱做社区发现，BM25 是关键词检索。")
        for e in ("GraphRAG", "BM25", "知识图谱", "社区发现"):
            self.assertIn(e, ents)

    def test_build(self):
        idx, nodes, edges = build_graph("corpus")
        self.assertGreater(len(nodes), 10)
        self.assertGreater(len(edges), 5)

    def test_communities(self):
        _, _, edges = build_graph("corpus")
        coms = find_communities(edges)
        self.assertGreaterEqual(len(coms), 1)


if __name__ == "__main__":
    unittest.main()
