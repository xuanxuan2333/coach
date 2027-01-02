"""最小 GraphRAG：规则抽实体和关系，连通分量当社区，支持局部/全局查询。

真实系统四步：LLM 抽实体 -> 关系抽取 -> Leiden 社区发现 -> 社区摘要。
这里每步对应一个简化：词表+正则抽实体、同句共现算关系、BFS 找连通分量、
社区摘要取高频实体和代表块。形状一样，机制可见。
"""

import re
from collections import Counter, defaultdict, deque

from ragqa.index import Index
from ragqa.retrievers import bi_search
from ragqa.tokenize import tokenize

ENTITY_WORDS = [
    "RAG", "GraphRAG", "Agentic RAG", "BM25", "RRF", "LLM", "Agent", "embedding",
    "向量检索", "混合检索", "稀疏检索", "稠密检索", "索引", "检索", "生成", "分块",
    "切片", "重排", "评测", "知识图谱", "实体", "关系", "社区", "社区发现", "社区摘要",
    "工具调用", "查询改写", "路由", "多跳", "重试", "trace", "可观测", "幻觉",
    "忠实度", "正确率", "拒答", "微调", "Hit@k", "MRR", "关键词召回", "local search",
    "global search", "Leiden",
]

CAMEL = re.compile(r"\b[A-Z][a-z]+[A-Z][A-Za-z]*\b")   # GraphRAG、RetrievalAugmented
ALLCAPS = re.compile(r"\b[A-Z]{3,}[0-9]*\b")           # RAG、BM25、RRF；3+ 字母滤掉 XX/YY 噪声


def extract(text: str) -> set[str]:
    """规则抽实体：词表 + 驼峰/全大写技术词。真实系统这里是一次 LLM 调用。"""
    ents = {w for w in ENTITY_WORDS if w in text}
    ents.update(CAMEL.findall(text))
    ents.update(ALLCAPS.findall(text))
    return ents


def build_graph(corpus_dir: str):
    """返回 (idx, nodes, edges)。节点=实体出现次数；边=同句共现次数。"""
    idx = Index(corpus_dir)
    idx.build()
    nodes: Counter = Counter()
    edges: Counter = Counter()
    for ch in idx.chunks:
        for sent in re.split(r"[。！？\n]", ch["text"]):
            ents = sorted(extract(sent))
            nodes.update(ents)
            for i in range(len(ents)):
                for j in range(i + 1, len(ents)):
                    a, b = sorted((ents[i], ents[j]))
                    if a != b:
                        edges[(a, b)] += 1
    return idx, nodes, edges


def find_communities(edges) -> list[list[str]]:
    """BFS 连通分量当社区。真实系统用 Leiden，这里社区发现是 O(V+E)。"""
    adj = defaultdict(set)
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    seen: set[str] = set()
    communities: list[list[str]] = []
    for node in adj:
        if node in seen:
            continue
        comp = []
        q = deque([node])
        seen.add(node)
        while q:
            x = q.popleft()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    q.append(y)
        communities.append(sorted(comp))
    return communities


def local_query(idx, nodes, edges, question: str, k: int = 5):
    """局部查询：问题实体 -> 一跳邻居 -> 相关块。回答「XX 和 YY 什么关系」。"""
    q_ents = extract(question)
    neighbors: set[str] = set()
    rel_lines: list[str] = []
    for (a, b), w in edges.items():
        if a in q_ents and b not in q_ents:
            neighbors.add(b)
        if b in q_ents and a not in q_ents:
            neighbors.add(a)
        if a in q_ents and b in q_ents:
            rel_lines.append(f"{a} -- {b}（共现 {w} 次）")
    context = q_ents | neighbors
    hits = bi_search(idx, question, k=k)
    graph_line = (
        f"实体：{'、'.join(sorted(context)) or '（未命中）'}；"
        f"直接关系：{'；'.join(rel_lines) or '无'}"
    )
    return graph_line, hits


def global_query(idx, nodes, edges, question: str, k: int = 3) -> list[dict]:
    """全局查询：每个社区给一段「摘要」（高频实体+代表块），按问题相关度取前 k。"""
    q_tokens = set(tokenize(question))
    summaries = []
    for ci, members in enumerate(find_communities(edges)):
        top = sorted(members, key=nodes.get, reverse=True)[:3]
        best = max(idx.chunks, key=lambda ch: sum(ch["text"].count(e) for e in top))
        text = f"社区{ci} 主题实体：{'、'.join(top)}｜代表块：{best['text'][:100]}"
        score = sum(1 for t in q_tokens if t in text) / (len(q_tokens) or 1)
        summaries.append({
            "id": f"community-{ci:02d}", "doc": "图谱社区摘要",
            "score": round(score, 4), "text": text,
        })
    summaries.sort(key=lambda h: h["score"], reverse=True)
    return summaries[:k]
