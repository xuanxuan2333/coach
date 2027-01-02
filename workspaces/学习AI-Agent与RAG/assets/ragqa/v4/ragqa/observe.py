"""可观测性：把 agent_trace.jsonl 聚合成统计表。没有 trace 的 Agent 是黑盒。"""

import json
from collections import Counter


def report(path: str = "agent_trace.jsonl") -> dict:
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    tools = Counter(r["tool"] for r in rows)
    status = Counter(r["status"] for r in rows)
    steps = Counter(r["step"] for r in rows)
    avg_ms = round(sum(r["ms"] for r in rows) / len(rows))
    return {
        "calls": len(rows),
        "by_tool": dict(tools),
        "by_status": dict(status),
        "max_step": max(steps) if steps else 0,
        "avg_ms": avg_ms,
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="trace 聚合报告")
    ap.add_argument("--path", default="agent_trace.jsonl")
    args = ap.parse_args()
    r = report(args.path)
    print(f"工具调用 {r['calls']} 次 · 平均 {r['avg_ms']}ms · 最深 {r['max_step']} 步")
    print("按工具：", r["by_tool"])
    print("按状态：", r["by_status"])


if __name__ == "__main__":
    main()
