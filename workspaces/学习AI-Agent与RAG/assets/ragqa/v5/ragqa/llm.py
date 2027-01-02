"""生成答案：配置了 DEEPSEEK_API_KEY 就走 API，没有就用本地摘录降级。

降级不是偷懒：让「索引-检索-拼 prompt」链路在没有外网/密钥时也能端到端验证，
这是真实项目联调前的标准做法（stub 替身）。
"""

import json
import os
import urllib.request

from ragqa.prompt import build_messages


def api_answer(messages: list[dict], key: str) -> str:
    """真实调用 DeepSeek chat completions。urllib 即可，不需要 requests。"""
    req = urllib.request.Request(
        "https://api.deepseek.com/v1/chat/completions",
        data=json.dumps(
            {"model": "deepseek-chat", "messages": messages,
             "stream": False, "temperature": 0.3}
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())["choices"][0]["message"]["content"]


def local_answer(question: str, hits: list[dict]) -> str:
    """无 key 降级：摘录得分最高块的前两句，并明确标注这是摘录不是生成。"""
    top = hits[0]
    sentences = [s.strip() for s in top["text"].split("。") if s.strip()]
    return "".join(sentences[:2]) + "。（本地降级：未配置 API key，以上为检索原文摘录）"


def answer(question: str, hits: list[dict], history: list[dict] | None = None) -> str:
    """生成入口：有 key 走 API（失败也降级），无 key 摘录降级。history 会带进 prompt。"""
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    messages = build_messages(question, hits, history)
    if key:
        try:
            return api_answer(messages, key)
        except Exception as exc:                       # 网络失败也降级，不让服务挂
            return local_answer(question, hits) + f"（API 调用失败：{exc.__class__.__name__}）"
    return local_answer(question, hits)
