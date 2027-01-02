"""多 Agent 协作：规划器-执行器-评审器，共享状态 + 编排循环 + 评估对比。

三个角色是普通函数，共享一个 state dict（黑板模式）：
planner 出计划，executor 按计划调工具，reviewer 按 rubric 打分给意见，
orchestrator 把三者串成「计划-执行-评审-修订」循环。
"""

import time

from ragqa.index import Index
from ragqa.retrievers import bi_search
from ragqa import llm

RUBRIC = [
    ("覆盖度", "每个章节都有实质内容（>=30 字）"),
    ("引用", "每个结论都带 [来源] 标注"),
    ("诚实", "没查到就说没查到，不编造"),
]

TASK_SECTIONS = ["检索评估", "生成质量", "可观测性", "安全与成本"]


def make_tools(idx):
    """工具白名单：多 Agent 里执行器只许调用这些工具。"""

    def search_docs(q: str, k: int = 3):
        return bi_search(idx, q, k)

    return {"search_docs": search_docs}


def planner(task: str) -> list[dict]:
    """规划器：把任务拆成「逐节检索 + 起草」的计划。真实系统这里是 LLM 出 JSON 计划。"""
    plan = [{"id": i, "action": "search",
             "query": f"{task} {sec}", "section": sec}
            for i, sec in enumerate(TASK_SECTIONS, 1)]
    plan.append({"id": len(plan) + 1, "action": "draft"})
    return plan


def executor(plan: list[dict], state: dict, toolbox: dict) -> str:
    """执行器：按计划调用工具，证据写进共享 state，最后起草。"""
    state["evidence"] = {}
    for step in plan:
        if step["action"] == "search":
            state["evidence"][step["section"]] = toolbox["search_docs"](step["query"], k=2)
    parts = []
    for sec, hits in state["evidence"].items():
        if hits:
            body = "；".join(h["text"][:60] for h in hits)
            parts.append(f"## {sec}\n{body} [来源: {hits[0]['id']}]")
        else:
            parts.append(f"## {sec}\n没有查到相关资料，不编造。")
    state["draft"] = "\n\n".join(parts)
    return state["draft"]


def reviewer(state: dict) -> tuple[int, list[str]]:
    """评审器：按 rubric 打分 + 给修改意见。真实系统是 LLM 当评委，rubric 是提示词。"""
    parts = state["draft"].split("\n\n")
    score, comments = 100, []
    weak = [sec for sec, hits in state["evidence"].items() if not hits]
    if any(len(p) < 30 for p in parts):
        score -= 30
        comments.append(f"覆盖度不足：{RUBRIC[0][1]}")
    if any(("来源" not in p) and ("没有查到" not in p) for p in parts):
        score -= 30
        comments.append(f"引用缺失：{RUBRIC[1][1]}")
    if weak:
        score -= 40
        comments.append(f"诚实性：{len(weak)} 节没查到资料（{RUBRIC[2][1]}）")
    state["score"] = score
    state["comments"] = comments
    state["weak"] = weak
    return score, comments


def revise(state: dict, toolbox: dict) -> None:
    """修订：给没查到资料的章节换更宽的查询词再搜一轮。"""
    for sec in state["weak"]:
        state["evidence"][sec] = toolbox["search_docs"](f"{sec} 要点", k=2)


def orchestrator(task: str, idx, max_rounds: int = 2) -> dict:
    """编排循环：plan -> execute -> review -> revise，最多 max_rounds 轮。

    终止条件有两个：分数达标，或轮数用尽——多 Agent 系统必须有的硬约束。
    """
    toolbox = make_tools(idx)
    state: dict = {"task": task, "plan": planner(task)}
    rounds = []
    for r in range(1, max_rounds + 1):
        executor(state["plan"], state, toolbox)
        score, comments = reviewer(state)
        rounds.append({"round": r, "score": score,
                       "comments": comments, "weak": list(state["weak"])})
        if score >= 70:
            break
        revise(state, toolbox)
    state["rounds"] = rounds
    return state


def single_answer(task: str, idx) -> str:
    """基线：单 Agent（固定流水线）做同一任务，用来对比。"""
    hits = bi_search(idx, task, k=4)
    return llm.answer(task, hits) if hits else "资料中没有找到相关内容，拒绝编造。"


def grade_answer(text: str) -> tuple[int, list[str]]:
    """同一把尺子给两路输出打分，避免「我觉得多 Agent 好」的主观结论。"""
    score, comments = 100, []
    if len(text) < 60:
        score -= 40
        comments.append("覆盖度：内容过短")
    if "来源" not in text and "没有查到" not in text:
        score -= 30
        comments.append("引用：无来源标注")
    return score, comments


def benchmark(task: str, idx) -> dict:
    """同一任务：单 Agent vs 多 Agent，比分数也比特成本（毫秒）。"""
    t0 = time.time()
    state = orchestrator(task, idx)
    multi_ms = int((time.time() - t0) * 1000)
    t0 = time.time()
    single = single_answer(task, idx)
    single_ms = int((time.time() - t0) * 1000)
    ms, mc = grade_answer(state["draft"])
    ss, sc = grade_answer(single)
    return {
        "multi": {"score": ms, "comments": mc, "ms": multi_ms,
                  "rounds": len(state["rounds"])},
        "single": {"score": ss, "comments": sc, "ms": single_ms},
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="多 Agent：规划-执行-评审（纯标准库）")
    ap.add_argument("--task", default="RAG 系统上线前自查报告")
    ap.add_argument("--bench", action="store_true", help="对比单 Agent 与多 Agent")
    args = ap.parse_args()

    idx = Index("corpus")
    idx.build()
    if args.bench:
        b = benchmark(args.task, idx)
        print("任务：", args.task)
        print(f"多 Agent：{b['multi']['score']} 分（{b['multi']['ms']}ms，{b['multi']['rounds']} 轮）")
        print(f"单 Agent：{b['single']['score']} 分（{b['single']['ms']}ms）")
        if b["multi"]["comments"]:
            print("多 Agent 意见：", b["multi"]["comments"])
        if b["single"]["comments"]:
            print("单 Agent 意见：", b["single"]["comments"])
        return

    state = orchestrator(args.task, idx)
    print(f"最终评审分：{state['score']}")
    for r in state["rounds"]:
        print(f"  第 {r['round']} 轮 {r['score']} 分 意见：{r['comments'] or '无'}")
    print("\n===== 报告草稿 =====")
    print(state["draft"])


if __name__ == "__main__":
    main()
