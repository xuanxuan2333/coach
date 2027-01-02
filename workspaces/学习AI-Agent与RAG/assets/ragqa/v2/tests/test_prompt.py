"""prompt 的单元测试：编号引用 + 多轮历史拼装。"""

import unittest

from ragqa.prompt import build_messages

HITS = [{"doc": "RAG 基础", "text": "索引、检索、生成三阶段。"}]


class PromptTest(unittest.TestCase):
    def test_numbered_context(self):
        msgs = build_messages("什么是 RAG？", HITS)
        self.assertIn("[1]", msgs[1]["content"])

    def test_history_in_prompt(self):
        hist = [
            {"role": "user", "content": "第一轮问题"},
            {"role": "assistant", "content": "第一轮答案"},
        ]
        msgs = build_messages("追问", HITS, history=hist)
        self.assertIn("【历史对话】", msgs[1]["content"])
        self.assertIn("第一轮问题", msgs[1]["content"])


if __name__ == "__main__":
    unittest.main()
