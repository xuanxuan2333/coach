"""Agentic RAG：改写 -> 路由 -> 多跳工具调用 -> 重试降级 -> 全链路 trace。

没有 LLM 也能跑：决策层用规则模拟「模型选工具」，但控制流
（循环、终止条件、重试、日志）和真实 Agent 完全一样。
"""

import json
import re
import time

from ragqa.index import Index
from ragqa.retrievers import bi_search
from ragqa.rerank import rerank
from ragqa.graph import build_graph, local_query, global_query
from ragqa import llm

SYNONYMS = {
    "RAG": ["检索增强生成"],
    "检索增强生成": ["RAG"],
    "GraphRAG": ["知识图谱"],
    "知识图谱": ["GraphRAG"],
    "LLM": ["大模型"],
    "大模型": ["LLM"],
    "重排": ["rerank", "重排序"],
    "rerank": ["重排"],
}

ROUTES = [
    ("graph_global", ["主题", "全局", "风险", "概览", "有哪些", "盘点"]),
    ("graph_local", ["实体", "关系", "图谱", "GraphRAG", "社区", "邻居"]),
    ("search_docs", []),   # 兜底：默认向量检索
]

TRACE_PATH = "agent_trace.jsonl"


def rewrite(question: str) -> tuple[str, list[str]]:
    """查询改写：同义词扩展 + 对比题拆子问题。返回 (改写后, 子问题列表)。"""
    q = question
    for k, vs in SYNONYMS.items():
        if k in q:
            q = q.replace(k, vs[0])
            break
    parts = [p.strip() for p in re.split(r"[和、，,]|以及|对比|比较|区别", question)]
    subs = [p for p in parts if len(p) >= 2]
    return q, subs or [question]


def route(question: str) -> str:
    """路由：按关键词把问题分给 graph_global / graph_local / search_docs。"""
    for tool, keys in ROUTES:
        if any(k in question for k in keys):
            return tool
    return "search_docs"


def make_tools(idx, graph):
    """工具白名单。真实系统里每个工具对应一次 function call。"""
    nodes, edges = graph

    def search_docs(q: str, k: int = 5):
        return bi_search(idx, q, k)

    def graph_local(q: str, k: int = 5):
        line, hits = local_query(idx, nodes, edges, q, k=k)
        return [{"id": "graph-local", "doc": "图谱局部", "score": 0.6, "text": line}] + hits

    def graph_global(q: str, k: int = 3):
        return global_query(idx, nodes, edges, q, k=k)

    def read_doc(chunk_id: str):
        for ch in idx.chunks:
            if ch["id"] == chunk_id:
                return [{"id": chunk_id, "doc": ch["doc"], "score": 1.0, "text": ch["text"]}]
        return []

    return {"search_docs": search_docs, "graph_local": graph_local,
            "graph_global": graph_global, "read_doc": read_doc}


def trace(step: int, tool: str, args: str, status: str, ms: int) -> None:
    """每步写一行 JSONL。没有 trace 的 Agent 等于黑盒。"""
    with open(TRACE_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(
            {"step": step, "tool": tool, "args": args, "status": status, "ms": ms},
            ensure_ascii=False,
        ) + "\n")


def call_with_retry(toolbox, name: str, arg: str, retries: int = 1) -> list[dict]:
    """工具调用 + 重试：失败或空结果最多再试 retries 次。"""
    for _ in range(retries + 1):
        try:
            out = toolbox[name](arg)
            if out:
                return out
        except Exception:
            pass
    return []


def merge_evidence(question: str, pieces: list[list[dict]]) -> list[dict]:
    """合并各步证据：按 id 去重，再用词面重排统一排序。"""
    seen: dict[str, dict] = {}
    hits: list[dict] = []
    for piece in pieces:
        for h in piece:
            if h["id"] not in seen:
                seen[h["id"]] = h
                hits.append(h)
    return rerank(question, hits) if hits else []


def run(question: str, idx, graph, max_steps: int = 4, retries: int = 1) -> dict:
    """Agent 主循环。max_steps 是硬上限：没有它，坏 Agent 会无限循环。"""
    started = time.time()
    _, subs = rewrite(question)
    tool = route(question)
    toolbox = make_tools(idx, graph)
    evidence: list[list[dict]] = []
    steps: list[dict] = []

    for i, q in enumerate(subs[:max_steps], 1):
        t0 = time.time()
        out = call_with_retry(toolbox, tool, q, retries)
        ms = int((time.time() - t0) * 1000)
        if not out:                              # 降级：失败就退回全库向量
            out = toolbox["search_docs"](q, k=3)
            trace(i, "search_docs(fallback)", q, "fallback", ms)
            steps.append({"step": i, "tool": f"{tool}->fallback", "q": q,
                          "ok": bool(out), "ms": ms})
        else:
            trace(i, tool, q, "ok", ms)
            steps.append({"step": i, "tool": tool, "q": q, "ok": True, "ms": ms})
        evidence.append(out)

    hits = merge_evidence(question, evidence)
    total_ms = int((time.time() - started) * 1000)
    if not hits:
        return {"answer": "资料中没有找到相关内容，拒绝编造。",
                "steps": steps, "hits": [], "ms": total_ms}
    return {"answer": llm.answer(question, hits), "steps": steps,
            "hits": hits, "ms": total_ms}


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Agentic RAG：改写、路由、多跳、容错")
    ap.add_argument("question")
    ap.add_argument("--max-steps", type=int, default=4)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    idx, nodes, edges = build_graph("corpus")
    result = run(args.question, idx, (nodes, edges), max_steps=args.max_steps)
    if args.verbose:
        for s in result["steps"]:
            print(f"  step{s['step']} {s['tool']} {s['ms']}ms  q={s['q'][:24]}")
    print(result["answer"])
    if result["hits"]:
        print("\n来源：")
        for h in result["hits"][:5]:
            print(f"  {h['score']} {h['id']} 《{h['doc']}》")


if __name__ == "__main__":
    main()
