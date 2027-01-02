"""agent 的单元测试：改写、路由、重试、端到端。"""

import os
import unittest

from ragqa.agent import call_with_retry, rewrite, route, run
from ragqa.graph import build_graph


class AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx, cls.nodes, cls.edges = build_graph("corpus")

    def test_rewrite_splits(self):
        _, subs = rewrite("RAG 和 GraphRAG 有什么区别？")
        self.assertEqual(len(subs), 2)

    def test_route(self):
        self.assertEqual(route("实体和关系怎么抽？"), "graph_local")
        self.assertEqual(route("这批资料有哪些主题？"), "graph_global")
        self.assertEqual(route("RAG 是什么？"), "search_docs")

    def test_retry_falls_back(self):
        def boom(q):
            raise RuntimeError("boom")
        out = call_with_retry({"boom": boom}, "boom", "q", retries=1)
        self.assertEqual(out, [])

    def test_run_answers(self):
        try:
            os.remove("agent_trace.jsonl")
        except FileNotFoundError:
            pass
        result = run("RAG 的三个核心阶段是什么？",
                     self.idx, (self.nodes, self.edges))
        self.assertTrue(result["answer"])
        self.assertTrue(os.path.exists("agent_trace.jsonl"))


if __name__ == "__main__":
    unittest.main()
