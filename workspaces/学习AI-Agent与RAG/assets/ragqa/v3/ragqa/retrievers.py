"""三种检索器 + RRF 混合。

真实系统的 dense/sparse 两路由 bge 向量和 BM25 扮演；这里用两种词袋模拟：
uni 只看单字（词面匹配，像 BM25 抓关键词），bi 带二元组（沾上下文，像稠密）。
RRF（倒数排名融合）的公式是真实的，换掉两路实现也不变。
"""

from ragqa.tokenize import tokenize
from ragqa.embed import embed, cosine

_cache: dict[bool, list[list[float]]] = {}


def _vecs(idx, bigrams: bool) -> list[list[float]]:
    """按需构建向量矩阵并缓存：uni / bi 两套只算一次。"""
    if bigrams not in _cache:
        _cache[bigrams] = [
            embed(tokenize(ch["text"], bigrams=bigrams)) for ch in idx.chunks
        ]
    return _cache[bigrams]


def _rank(idx, question: str, k: int, bigrams: bool) -> list[dict]:
    q = embed(tokenize(question, bigrams=bigrams))
    vecs = _vecs(idx, bigrams)
    scored = sorted(
        ((cosine(q, v), i) for i, v in enumerate(vecs)),
        key=lambda t: t[0],
        reverse=True,
    )
    return [{"score": round(s, 4), **idx.chunks[i]} for s, i in scored[:k]]


def uni_search(idx, question: str, k: int = 5) -> list[dict]:
    """单字词袋：只认词面，类似稀疏检索。"""
    return _rank(idx, question, k, bigrams=False)


def bi_search(idx, question: str, k: int = 5) -> list[dict]:
    """单字+二元组词袋：带一点上下文，类似稠密检索。"""
    return _rank(idx, question, k, bigrams=True)


def hybrid_search(idx, question: str, k: int = 5) -> list[dict]:
    """RRF 混合：两路各取 top-10，按 1/(60+rank) 求和重排，取前 k。"""
    a = uni_search(idx, question, k=10)
    b = bi_search(idx, question, k=10)
    scores: dict[str, float] = {}
    for rank, h in enumerate(a):
        scores[h["id"]] = scores.get(h["id"], 0.0) + 1 / (60 + rank + 1)
    for rank, h in enumerate(b):
        scores[h["id"]] = scores.get(h["id"], 0.0) + 1 / (60 + rank + 1)
    by_id = {h["id"]: h for h in b + a}
    ranked = sorted(scores, key=scores.get, reverse=True)[:k]
    return [{**by_id[i], "score": round(scores[i], 4)} for i in ranked]
