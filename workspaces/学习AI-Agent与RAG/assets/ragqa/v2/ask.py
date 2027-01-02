#!/usr/bin/env python3
"""问知识库：python3 ask.py "问题" [--k 5] [--prompt-only]

--prompt-only 只打印组装的 prompt，不生成答案——调试检索和 prompt 的利器。
"""

import argparse

from ragqa.index import Index
from ragqa.prompt import build_messages, render
from ragqa import llm


def main() -> None:
    ap = argparse.ArgumentParser(description="最小 RAG 问答（纯标准库，零依赖）")
    ap.add_argument("question")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--prompt-only", action="store_true",
                    help="只打印组装的 prompt，不生成答案")
    args = ap.parse_args()

    idx = Index("corpus")
    n = idx.build()
    hits = idx.search(args.question, k=args.k)
    print(f"索引 {n} 块 · 检索到 {len(hits)} 块：")
    for i, h in enumerate(hits, 1):
        print(f"  [{i}] {h['score']:.4f} {h['id']} 《{h['doc']}》")

    messages = build_messages(args.question, hits)
    if args.prompt_only:
        print("\n" + render(messages))
        return

    print("\n【答案】")
    print(llm.answer(args.question, hits))


if __name__ == "__main__":
    main()
