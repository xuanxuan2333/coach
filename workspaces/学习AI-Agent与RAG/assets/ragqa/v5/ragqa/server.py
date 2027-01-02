"""把 RAG 包成 HTTP 服务：标准库 http.server，零 pip 依赖。

路由表只有三行，和 FastAPI 同构（path -> handler -> service），
只是 FastAPI 帮你做了路由、JSON 解析、流式；这里手写一遍，看得见每一层。
"""

import json
import logging
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from ragqa.index import Index
from ragqa import llm

log = logging.getLogger("ragqa.server")
INDEX = None                      # 全局索引：进程启动时建一次，所有请求共用
SESSIONS = {}                     # session_id -> [{"role","content"}] 多轮历史
STARTED = time.time()


def stream_chunks(text: str, size: int = 12, delay: float = 0.03):
    """把完整答案切成小片逐块产出；真实系统这里是模型逐 token 的流。"""
    for i in range(0, len(text), size):
        yield text[i:i + size]
        time.sleep(delay)


class Handler(BaseHTTPRequestHandler):
    """一个连接一个实例；ThreadingHTTPServer 给每个请求一个线程。"""

    def log_message(self, fmt, *args):       # 关掉默认 stderr 噪音，日志走 logging
        pass

    def do_GET(self):
        if urlparse(self.path).path == "/health":
            self._json(200, {"ok": True, "chunks": len(INDEX.chunks)})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path == "/chat":
            self._chat()
        else:
            self._json(404, {"error": "not found"})

    def _chat(self):
        rid = uuid.uuid4().hex[:8]           # 请求 id：日志和排查全链路的钥匙
        body = json.loads(self._read_body())
        sid = body.get("session_id") or rid
        question = str(body["messages"][-1]["content"])
        hits = INDEX.search(question, k=5)

        history = SESSIONS.setdefault(sid, [])
        history.append({"role": "user", "content": question})
        prev = history[:-1]                  # 本轮之前的对话，随 prompt 发给模型
        text = llm.answer(question, hits, history=prev)
        log.info("chat rid=%s sid=%s q=%r top=%s", rid, sid, question[:30], hits[0]["id"])

        # 流式：chunked + SSE 风格事件，前端能边收边显示
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Request-Id", rid)
        self.end_headers()
        for piece in stream_chunks(text):
            data = json.dumps({"delta": piece}, ensure_ascii=False)
            self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        history.append({"role": "assistant", "content": text})

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) or b"{}"

    def _json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main(port: int = 8765) -> None:
    global INDEX
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.FileHandler("server.log", encoding="utf-8"),   # 落盘，可回查
            logging.StreamHandler(),                               # 终端，可盯
        ],
    )
    INDEX = Index("corpus")
    log.info("build index: %d chunks", INDEX.build())
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    log.info("listen http://127.0.0.1:%d (Ctrl+C 退出)", port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log.info("bye")


if __name__ == "__main__":
    main()
