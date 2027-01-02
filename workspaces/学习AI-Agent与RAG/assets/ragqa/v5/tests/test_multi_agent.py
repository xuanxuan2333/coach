"""multi_agent 的单元测试：计划形状、评审打分、编排收敛、对比评估。"""

import unittest

from ragqa.index import Index
from ragqa.multi_agent import (
    TASK_SECTIONS,
    benchmark,
    executor,
    make_tools,
    orchestrator,
    planner,
    reviewer,
)


class MultiAgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = Index("corpus")
        cls.idx.build()

    def test_planner_shape(self):
        plan = planner("RAG 上线报告")
        self.assertEqual(len(plan), len(TASK_SECTIONS) + 1)
        self.assertEqual(plan[-1]["action"], "draft")

    def test_executor_draft(self):
        state = {}
        executor(planner("RAG 上线报告"), state, make_tools(self.idx))
        for sec in TASK_SECTIONS:
            self.assertIn(f"## {sec}", state["draft"])

    def test_reviewer_scores(self):
        state = {"draft": "## A\n没有查到相关资料，不编造。", "evidence": {"A": []}}
        score, comments = reviewer(state)
        self.assertLess(score, 100)
        self.assertTrue(comments)

    def test_orchestrator_converges(self):
        state = orchestrator("RAG 系统上线前自查报告", self.idx, max_rounds=2)
        self.assertGreaterEqual(state["score"], 70)
        self.assertLessEqual(len(state["rounds"]), 2)

    def test_benchmark(self):
        b = benchmark("RAG 系统上线前自查报告", self.idx)
        self.assertIn("multi", b)
        self.assertIn("single", b)


if __name__ == "__main__":
    unittest.main()
