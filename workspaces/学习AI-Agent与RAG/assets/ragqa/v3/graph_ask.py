#!/usr/bin/env python3
"""图谱问答：python3 graph_ask.py "问题" --mode local|global

实体关系是规则抽取的（词表+同句共现），查询形状和真实 GraphRAG 一致。
"""

import argparse

from ragqa.graph import build_graph, local_query, global_query


def main() -> None:
    ap = argparse.ArgumentParser(description="最小 GraphRAG 查询（规则抽取，零 LLM）")
    ap.add_argument("question")
    ap.add_argument("--mode", default="local", help="local / global")
    args = ap.parse_args()

    idx, nodes, edges = build_graph("corpus")
    print(f"图谱：{len(nodes)} 实体 · {len(edges)} 关系")
    if args.mode == "local":
        line, hits = local_query(idx, nodes, edges, args.question)
        print(f"【图谱局部】{line}")
        print("\n【相关片段】")
        for h in hits[:3]:
            print(f"  {h['score']} {h['id']} 《{h['doc']}》")
            print(f"  {h['text'][:80]}")
    else:
        hits = global_query(idx, nodes, edges, args.question)
        print("【社区摘要】")
        for h in hits:
            print(f"  {h['score']} {h['id']}")
            print(f"  {h['text'][:100]}")


if __name__ == "__main__":
    main()
