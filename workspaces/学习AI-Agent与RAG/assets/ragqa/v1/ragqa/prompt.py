"""把检索结果拼成带编号引用的 prompt。编号是答案可审计的关键。"""

SYSTEM = "你是知识库问答助手。只依据【资料】回答，资料没有就说不知道，并标注引用编号 [n]。"


def build_messages(question: str, hits: list[dict]) -> list[dict]:
    """检索结果 -> chat messages。上下文每块编号 [1]..[k]，答案里的引用靠这个编号。"""
    context = "\n\n".join(
        f"[{i+1}] 《{h['doc']}》\n{h['text']}" for i, h in enumerate(hits)
    )
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"【资料】\n{context}\n\n【问题】\n{question}"},
    ]


def render(messages: list[dict]) -> str:
    """把 messages 渲染成人类可读文本，调试 prompt 时用。"""
    return "\n".join(f"--- {m['role']} ---\n{m['content']}" for m in messages)
