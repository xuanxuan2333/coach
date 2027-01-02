"""词面重排：候选块与问题的词面重叠度越高越靠前，与向量分加权融合。

真实 rerank 用 cross-encoder 逐对打分，精度高但慢且要模型；
词法重排零依赖、毫秒级，线上常拿它做粗排后的兜底。
"""

from ragqa.tokenize import tokenize


def overlap_score(question: str, chunk: str) -> float:
    """问题词元在块里命中的比例。除以块长，短块不吃亏。"""
    q = set(tokenize(question))
    c = tokenize(chunk)
    if not c:
        return 0.0
    return sum(1 for t in c if t in q) / len(c)


def rerank(question: str, hits: list[dict], w: float = 0.4) -> list[dict]:
    """score = (1-w)*向量分 + w*词面重叠分，原地重排。w 越大越信词面。"""
    for h in hits:
        h["score"] = round(
            (1 - w) * h["score"] + w * overlap_score(question, h["text"]), 4
        )
    hits.sort(key=lambda h: h["score"], reverse=True)
    return hits
