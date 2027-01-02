"""server 的集成测试：真起一个服务线程，用 urllib 当客户端打它。"""

import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

import ragqa.server as server_mod
from ragqa.index import Index


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server_mod.INDEX = Index("corpus")
        server_mod.INDEX.build()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server_mod.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def get(self, path):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}{path}", timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")

    def post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")

    def test_health(self):
        status, body = self.get("/health")
        self.assertEqual(status, 200)
        self.assertIn("chunks", body)

    def test_chat_stream(self):
        status, body = self.post(
            "/chat",
            {"messages": [{"role": "user", "content": "RAG 的三个核心阶段是什么？"}]},
        )
        self.assertEqual(status, 200)
        self.assertIn("data:", body)
        self.assertIn("data: [DONE]", body)

    def test_chat_two_turns(self):
        sid = "test-session-1"
        self.post("/chat", {"session_id": sid,
                            "messages": [{"role": "user", "content": "RAG 是什么？"}]})
        status, body = self.post(
            "/chat",
            {"session_id": sid,
             "messages": [{"role": "user", "content": "它的三个阶段呢？"}]},
        )
        self.assertEqual(status, 200)
        self.assertIn("data: [DONE]", body)


if __name__ == "__main__":
    unittest.main()
