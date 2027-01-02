"""prompt 的单元测试：编号引用。"""

import unittest

from ragqa.prompt import build_messages

HITS = [{"doc": "RAG 基础", "text": "索引、检索、生成三阶段。"}]


class PromptTest(unittest.TestCase):
    def test_numbered_context(self):
        msgs = build_messages("什么是 RAG？", HITS)
        self.assertIn("[1]", msgs[1]["content"])


if __name__ == "__main__":
    unittest.main()
