"""检索评估：Hit@k / 关键词召回 / MRR，一套评测集管三种检索器。

指标定义（面试常考）：
- Hit@k：top-k 里有没有金文档的块（找得到）
- 关键词召回：问题要点词在 top-k 文本里的出现比例（找到要点没）
- MRR：金文档第一次出现排名的倒数均值（找得多靠前）
"""

import json
from pathlib import Path

from ragqa.index import Index
from ragqa.retrievers import uni_search, bi_search, hybrid_search
from ragqa.rerank import rerank

SEARCHERS = {"uni": uni_search, "bi": bi_search, "hybrid": hybrid_search}


def hit_at_k(hits: list[dict], golden_doc: str, k: int = 5) -> bool:
    return any(h["id"].startswith(golden_doc) for h in hits[:k])


def key_recall(hits: list[dict], keys: list[str], k: int = 5) -> float:
    text = "".join(h["text"] for h in hits[:k])
    return sum(1 for key in keys if key in text) / len(keys)


def mrr(hits: list[dict], golden_doc: str, k: int = 5) -> float:
    for i, h in enumerate(hits[:k], 1):
        if h["id"].startswith(golden_doc):
            return 1.0 / i
    return 0.0


def evaluate(idx, questions, mode: str = "bi", use_rerank: bool = False, k: int = 5) -> dict:
    """一次评测。返回总指标和逐题明细。"""
    searcher = SEARCHERS[mode]
    h_avg = r_avg = m_avg = 0.0
    rows = []
    for item in questions:
        hits = searcher(idx, item["q"], k=k)
        if use_rerank:
            hits = rerank(item["q"], hits)
        h = hit_at_k(hits, item["doc"], k)
        r = key_recall(hits, item["keys"], k)
        m = mrr(hits, item["doc"], k)
        rows.append((item["q"], h, r, m))
        h_avg += h
        r_avg += r
        m_avg += m
    n = len(questions) or 1
    return {
        "mode": mode + ("+rerank" if use_rerank else ""),
        "hit": round(h_avg / n, 3),
        "key_recall": round(r_avg / n, 3),
        "mrr": round(m_avg / n, 3),
        "rows": rows,
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="检索评估（不调 LLM，零成本）")
    ap.add_argument("--mode", default="bi", help="uni / bi / hybrid")
    ap.add_argument("--rerank", action="store_true")
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()

    idx = Index("corpus")
    idx.build()
    questions = json.loads(
        Path("data/eval_set.json").read_text(encoding="utf-8")
    )["questions"]
    result = evaluate(idx, questions, args.mode, args.rerank, args.k)
    print(f"模式 {result['mode']} · {len(questions)} 题")
    print(f"Hit@{args.k}     {result['hit']}")
    print(f"关键词召回     {result['key_recall']}")
    print(f"MRR            {result['mrr']}")
    for q, h, r, m in result["rows"]:
        print(f"  {'✓' if h else '✗'} {q[:26]}  hit={int(h)} recall={r:.2f} mrr={m:.2f}")


if __name__ == "__main__":
    main()
