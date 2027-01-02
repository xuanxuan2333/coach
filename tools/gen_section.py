#!/usr/bin/env python3
"""生成「下一节」课程内容：DeepSeek 写课 → 结构校验 → 代码跑过 → 落盘。

课程表里的 {todo} 项点「生成今天这节」时，陪练 App 会在后台调用本脚本；
也可以在终端单独用：

    python3 tools/gen_section.py --todo "Java 集合与泛型…" \\
        --into 学习Java核心 --course java-collections --emoji ☕ --category 编程基础
    python3 tools/gen_section.py --ws 学习SpringAI --course idea-springai-07-polish  # 追加下一节
    python3 tools/gen_section.py --propose --into 模块 --course 课程 --at N --note "…"  # 分析笔记
    python3 tools/gen_section.py --apply --plan 方案.json      # 按学员批准落盘
    python3 tools/gen_section.py --mock ...        # 离线测试：不发网络，用内置样例

流程：
  1. 读已有课程 + 课程地图（<course>.map.md）+ 学员反馈（feedback/<course>.md）；
  2. 调 DeepSeek 生成本节 3~5 步（纯 JSON）；
  3. 对每个代码步在沙盒里编译/运行，把真实输出写进 output；
  4. library.parse_course 校验结构，通过才落盘；
  5. 写 verification-<course>.md、更新课程地图。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from core import ai, library, notes, profile  # noqa: E402

STEP_KEYS = ("title", "say", "tip", "warn", "check", "find", "point",
             "code", "file", "output", "detail", "celebrate", "exercise", "diff",
             "stage", "scaffold", "media", "image", "gif")

SYSTEM_PROMPT = (
    "你是「陪练 Coach」的课程写手，为求职冲刺的学员生成**一节**实操课"
    "（3~8 步，干货多可以更多，但每步必须有实质内容）。"
    "规则：\n"
    "0. 学员是 10 年经验的 Java 后端程序员：**跳过基础语法**，默认他会写代码；"
    "直接讲架构、原理、选型、生产实践、源码级机制和坑。代码示例用进阶写法，"
    "但仍要自包含、能独立编译运行。\n"
    "1. 案例驱动：每节围绕一个具体小目标（一个小功能/一个小作品），不念菜单；"
    "第 1 步先做出来，后面逐步改进。\n"
    "2. 设计精妙、不啰嗦不重复：一步只做一件事，每步至少引入一个新知识点/新操作，"
    "不与前面步骤重复；解释精炼，细节放 detail 供展开；编程课每加一个功能就运行一次、"
    "看一眼效果，不攒到最后。\n"
    "3. code 必须是**完整、自包含、能独立编译运行**的片段（含入口），只用标准库，"
    "不依赖 Maven/Spring/npm install；Java 用 javac 手动编译的写法。"
    "我会在沙盒里真实编译运行你的 code，把真实输出写进 output——所以你不要编 output。\n"
    "4. 每 3~4 步插一个练习步（exercise:true）：题目是前面功能的变体，"
    "check 写验收标准，detail 写参考答案，2~5 分钟能做完。\n"
    "5. 每个代码步后面跟一个「读代码」步：title 含「读代码」，say 指明看哪几行、"
    "为什么看它；detail 讲四件事：逐行做什么 / 这个 API 签名参数返回值怎么用 / "
    "还能怎么用（变体）/ 什么时候用（场景+坑）；check 出一道理解题。\n"
    "6. 修改已有代码用 diff:true：+ 新增 / - 删除 / 空格开头是上下文行（必须带 ≥2 行，"
    "让学员知道加在哪），并写 file 字段（目标文件路径，学员改完可以让 AI 对照检验）。\n"
    "7. 字段只许用：title/say/tip/find/code/output/detail/celebrate/exercise/diff/"
    "stage/check。title、say 必填；say 是给学员看的动作指令，说清楚「做什么、"
    "做完应该看到什么」。\n"
    "8. 中文文案，语气鼓励、带点幽默；本节结束给一次 celebrate。\n"
    "9. 不引入超出本节目标的新知识。\n"
    "10. 重复性操作：连续 ≥3 步同类操作时，这几步标 bulk:true，并在第一步写 bulk_tip"
    "（一句话说明这几步在做什么，学员可一键跳过快速进入下一步）。"
    "练习步和读代码步不能标 bulk。\n\n"
    "11. 每节教工程习惯（比知识点重要）：功能拆解、跑一遍看输出、单元测试跑绿、"
    "自己查文档练习、一个功能一个 commit、复盘踩坑——用真实场景承载，不说教。\n\n"
    "10. 学员的随手笔记/反馈要优先参考：与本主题相关的点，调整本节重心、"
    "把它做成案例或练习；相关但超纲的排进 rest_map；无关的忽略。\n\n"
    "输出：**只输出 JSON**，不要 markdown 代码块、不要任何解释文字，结构：\n"
    '{"pitch": "一句话开场悬念", "title": "本节标题", '
    '"steps": [ {...} ], "rest_map": ["后续小节标题", ...]}'
)

PATCH_SYSTEM_PROMPT = (
    "你是「陪练 Coach」的一对一老师。学员正在上课，当场提了一个问题/想法，"
    "你要给出**两部分**：\n"
    "1) patch：当场补课 2~4 步，插到他当前这一步后面。第一步直接回应疑问"
    "（给一个最小可运行示例）；中间补变体示例或原理对比；最后必须给一个练习步"
    "（exercise:true，check 写验收标准，detail 写参考答案）。"
    "如果一句话就能讲清且不需要练习，patch 可以为空数组。\n"
    "2) proposal：判断这条反馈是否需要**重构课程后续内容**。如果需要："
    "把当前这一步之后的所有剩余步骤整体换成新的 new_tail（2~8 步，必须含练习"
    "和结尾 celebrate），并给出更新后的课程地图 rest_map；"
    "summary 用一两句话说明「我打算把后面的课改成什么、为什么」，供学员决策；"
    "reason 简短说明依据。如果不需要大改，proposal 为 null。\n"
    "其他规则：代码自包含、能独立编译运行（我会沙盒实测，所以不要编 output）；"
    "学员是 10 年经验的 Java 后端，跳过基础语法直接讲原理和坑；中文文案，"
    "语气像真人老师；不啰嗦不重复，重复操作标 bulk:true 并写 bulk_tip。\n\n"
    "只输出 JSON，不要 markdown 代码块：\n"
    '{"patch": [...], "proposal": {"summary": "...", "reason": "...", '
    '"new_tail": [...], "rest_map": [...]} 或 null}'
)


def strip_json(text: str) -> str:
    """从模型回答里挖出 JSON：容忍 ```json 围栏和前后废话。"""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ai.AIError("模型没给出 JSON，重试一次")
    return text[start:end + 1]


def sniff_lang(code: str) -> str:
    c = code.strip()
    first = c.splitlines()[0] if c else ""
    if re.search(r"public\s+class|import\s+java\.|public\s+static\s+void\s+main|System\.out\.", c):
        return "java"
    if first.startswith("#!") and ("bash" in first or "sh" in first):
        return "sh"
    if re.search(r"\b(SELECT|INSERT\s+INTO|CREATE\s+TABLE|UPDATE\s+\w+\s+SET)\b", c, re.I) \
            and ";" in c and "console.log" not in c:
        return "sql"
    if re.search(r"\bdef\s+\w+\s*\(|if\s+__name__\s*==|^import\s+[\w.]+\s*$|^from\s+\w+\s+import",
                 c, re.M) or "print(" in c:
        return "python"
    if re.search(r"\b(const|let|var|function)\b|console\.log|=>\s*\{", c):
        return "js"
    return "unknown"


def _run(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        return r.returncode, out.strip()
    except subprocess.TimeoutExpired:
        return 124, f"（超时 {timeout}s）"
    except FileNotFoundError:
        return 127, f"（找不到命令：{cmd[0]}）"


def verify_code(code: str, workdir: Path) -> tuple[str, str]:
    """在沙盒里跑一段代码，返回 (结论, 真实输出)。"""
    lang = sniff_lang(code)
    out = ""
    if lang == "python":
        (workdir / "main.py").write_text(code, encoding="utf-8")
        rc, msg = _run([sys.executable, "-m", "py_compile", "main.py"], workdir, 30)
        if rc != 0:
            return f"编译失败：{msg[:200]}", ""
        rc, out = _run([sys.executable, "main.py"], workdir, 60)
        return ("运行成功" if rc == 0 else f"运行退出码 {rc}"), out
    if lang == "java":
        main_cls = None
        for m in re.finditer(r"public\s+class\s+(\w+)", code):
            main_cls = m.group(1)
            break
        fname = (main_cls or "Main") + ".java"
        (workdir / fname).write_text(code, encoding="utf-8")
        if shutil.which("javac") is None:
            return "跳过：本机没有 javac", ""
        rc, msg = _run(["javac", fname], workdir, 60)
        if rc != 0:
            return f"编译失败：{msg[:200]}", ""
        for cls in sorted({m.group(1) for m in re.finditer(r"class\s+(\w+)", code)}):
            rc, out = _run(["java", cls], workdir, 60)
            if rc == 0:
                return "运行成功", out
        return "编译通过（没有可运行的 main，未执行）", out
    if lang == "js":
        (workdir / "main.js").write_text(code, encoding="utf-8")
        if shutil.which("node") is None:
            return "跳过：本机没有 node", ""
        rc, msg = _run(["node", "--check", "main.js"], workdir, 30)
        if rc != 0:
            return f"语法检查失败：{msg[:200]}", ""
        rc, out = _run(["node", "main.js"], workdir, 60)
        return ("运行成功" if rc == 0 else f"运行退出码 {rc}"), out
    if lang == "sh":
        (workdir / "run.sh").write_text(code, encoding="utf-8")
        rc, msg = _run(["bash", "-n", "run.sh"], workdir, 30)
        if rc != 0:
            return f"语法检查失败：{msg[:200]}", ""
        rc, out = _run(["bash", "run.sh"], workdir, 60)
        return ("运行成功" if rc == 0 else f"运行退出码 {rc}"), out
    if lang == "sql":
        return "未执行：本机没有对应数据库，进 IDE/客户端验证", ""
    return "未运行：无法自动判定语言", ""


def read_feedback(module_dir: Path, course_id: str) -> str:
    p = module_dir / "feedback" / f"{course_id}.md"
    try:
        text = p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return text[-3000:] if len(text) > 3000 else text


def read_map(module_dir: Path, course_id: str) -> str:
    p = module_dir / f"{course_id}.map.md"
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def load_existing(module_dir: Path, course_id: str) -> tuple[Path | None, dict | None]:
    """找到已有课程文件（按 id 匹配）。"""
    if not module_dir.exists():
        return None, None
    for f in sorted(module_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("id") == course_id:
            return f, data
    return None, None


def build_user_prompt(topic: str, existing: list[str], map_text: str,
                      feedback: str, notes_text: str, section_no: int,
                      profile_text: str = "") -> str:
    """拼给模型的用户消息（纯函数，方便单测）。"""
    user = (
        f"主题：{topic}\n"
        f"学员：10 年经验 Java 后端，2026-02 求职 AI Agent 工程师 / Java 后端架构师，"
        f"每天 1~2 小时，不教基础语法。\n"
        f"已有章节：{chr(10).join(existing) if existing else '（新课，这是第 1 节）'}\n"
        f"课程地图（后续计划）：\n{map_text or '（还没有）'}\n"
        f"学员反馈（生成时必须参考）：\n{feedback or '（还没有反馈）'}\n"
        f"学员的随手笔记（想学的东西/想法，优先参考）：\n{notes_text or '（还没有笔记）'}\n"
        f"学员画像（喜好/兴趣/短板，按它调整讲法和例子）：\n{profile_text or '（还没有画像）'}\n"
        f"本次生成：第 {section_no} 节，3~8 步（干货多就多写，不设上限，"
        f"但每一步必须有实质内容）。只输出 JSON。"
    )
    return user


def ask_model(topic: str, existing: list[str], map_text: str, feedback: str,
              notes_text: str, section_no: int, max_tokens: int,
              profile_text: str = "") -> dict:
    user = build_user_prompt(topic, existing, map_text, feedback, notes_text,
                             section_no, profile_text)
    reply = ai.ask([{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user}],
                   timeout=300, max_tokens=max_tokens)
    data = json.loads(strip_json(reply))
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise ai.AIError("模型输出的 JSON 结构不对（缺 steps 数组）")
    return data


def clean_steps(raw_steps: list) -> list[dict]:
    steps = []
    for raw in raw_steps:
        if not isinstance(raw, dict):
            continue
        step = {k: raw[k] for k in STEP_KEYS if k in raw and raw[k] not in (None, "", [])}
        if isinstance(raw.get("find"), str):
            step["find"] = [raw["find"]]
        steps.append(step)
    return steps


def verify_steps(steps: list[dict], sandbox: Path) -> list[str]:
    """沙盒实测代码步，真实输出写进 output；返回验证记录行。"""
    log = []
    for i, step in enumerate(steps, 1):
        code = str(step.get("code") or "").strip()
        if not code or step.get("diff") or step.get("exercise"):
            continue
        verdict, real_out = verify_code(code, sandbox)
        log.append(f"### 第 {i} 步《{step.get('title', '')}》\n"
                   f"- 语言：{sniff_lang(code)}\n- 结论：{verdict}\n")
        if real_out:
            step["output"] = real_out[:500] + ("…" if len(real_out) > 500 else "")
            log.append(f"- 真实输出：\n```\n{step['output']}\n```\n")
    return log


def generate(args) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.course):
        return {"ok": False, "error": "课程 id 只能含字母/数字/-/_"}
    if "/" in args.into or ".." in args.into:
        return {"ok": False, "error": "模块目录名不合法"}
    module_dir = REPO / "workspaces" / args.into
    module_dir.mkdir(parents=True, exist_ok=True)
    course_path, existing = load_existing(module_dir, args.course)
    topic = args.todo or (existing or {}).get("title") or args.course

    feedback = read_feedback(module_dir, args.course)
    map_text = read_map(module_dir, args.course)
    notes_text = notes.read()
    existing_titles = []
    if existing:
        for s in (existing.get("steps") or []):
            t = (s or {}).get("title")
            if t:
                existing_titles.append(t)
    section_no = len(existing_titles) + 1

    if args.mock:
        section = {
            "pitch": "三行代码，教 AI 自己数数。",
            "title": "第一个会自己跑的脚本",
            "steps": [
                {"title": "写一个会数数的脚本", "say": "把这段代码存成 main.py 跑一遍，"
                 "应该看到 1 到 3 各一行。",
                 "code": "for i in range(1, 4):\n    print(f\"第 {i} 次：你好，陪练\")"},
                {"title": "读代码：range 和 f 字符串", "say": "先别跑。看 for 和 range 这 3 行，"
                 "重点是 range(1,4) 为什么到 3 为止。",
                 "code": "for i in range(1, 4):\n    print(f\"第 {i} 次：你好，陪练\")",
                 "detail": "## 逐行读\n- 第 1 行：`range(1, 4)` 生成 1、2、3，不含 4。"
                 "\n\n## 这个 API 怎么用\n`range(start, stop)` 左闭右开。"
                 "\n\n## 还能怎么用\n`range(4)`、`range(0, 10, 2)`。"
                 "\n\n## 什么时候用\n循环固定次数时用，遍历列表优先 `for x in xs`。",
                 "check": "说出 range(1, 4) 会输出哪几个数"},
                {"title": "轮到你了：倒着数", "exercise": True,
                 "say": "把上面的脚本改成从 3 数到 1，输出「发射！」结尾。",
                 "check": "输出 3、2、1、发射！四行",
                 "detail": "## 参考答案\n```python\nfor i in range(3, 0, -1):\n    print(i)\nprint(\"发射！\")\n```\n\n## 为什么\nrange 第三个数是步长，-1 就是倒着走。"},
            ],
            "rest_map": ["用函数重构", "读文件并统计行数"],
        }
    else:
        section = ask_model(topic, existing_titles, map_text, feedback, notes_text,
                            section_no, args.max_tokens, profile.text())

    steps = clean_steps(section.get("steps") or [])
    if not steps:
        return {"ok": False, "error": "模型没生成任何步骤"}
    rest_map = [str(x) for x in (section.get("rest_map") or []) if str(x).strip()]
    pitch = str(section.get("pitch") or "").strip()

    # ---- 代码沙盒验证：把真实输出写进 output ----
    sandbox = module_dir / ".gen-sandbox"
    if sandbox.exists():
        shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True, exist_ok=True)
    verify_log = verify_steps(steps, sandbox)

    # ---- 组装课程并校验结构 ----
    if existing:
        new_course = dict(existing)
        new_course["steps"] = list(existing.get("steps") or []) + steps
    else:
        new_course = {
            "id": args.course,
            "title": topic,
            "format_version": 2,
            "pitch": pitch,
            "steps": steps,
        }
    check_file = module_dir / ".__gen-check.json"
    check_file.write_text(json.dumps(new_course, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    try:
        library.parse_course(check_file)
    except library.CourseError as exc:
        check_file.unlink(missing_ok=True)
        shutil.rmtree(sandbox, ignore_errors=True)
        return {"ok": False, "error": f"生成的内容没过校验：{exc}"}
    check_file.unlink(missing_ok=True)

    # ---- 落盘 ----
    if course_path is None:
        nums = [int(f.stem.split("-")[0]) for f in module_dir.glob("*.json")
                if not f.name.startswith("_") and f.stem.split("-")[0].isdigit()]
        nn = max(nums, default=0) + 1
        course_path = module_dir / f"{nn:02d}-{args.course}.json"
    course_path.write_text(json.dumps(new_course, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    if existing is None:
        _ensure_workspace_meta(module_dir, args)

    # 课程地图 + 验证记录
    map_lines = [f"# {topic}", ""]
    for t in existing_titles + [str(section.get("title") or f"第 {section_no} 节")]:
        map_lines.append(f"- {t}")
    if rest_map:
        map_lines.append("")
        map_lines.append("## 待生成")
        map_lines.extend(f"- {t}" for t in rest_map)
    (module_dir / f"{args.course}.map.md").write_text(
        "\n".join(map_lines) + "\n", encoding="utf-8")
    ver = (module_dir / f"verification-{args.course}.md")
    header = (f"# 验证记录 · {topic}\n\n"
              f"生成时间：{time.strftime('%Y-%m-%d %H:%M')}\n"
              f"生成方式：{'mock 离线样例' if args.mock else 'DeepSeek 生成 + 沙盒实测'}\n\n")
    ver.write_text(header + "\n".join(verify_log) + "\n", encoding="utf-8")
    shutil.rmtree(sandbox, ignore_errors=True)

    return {
        "ok": True,
        "course": str(course_path.relative_to(REPO)),
        "added": len(steps),
        "ran": sum(1 for v in verify_log if v.startswith("###")),
        "msg": f"《{new_course.get('title')}》第 {section_no} 节生成好了"
               f"（{len(steps)} 步，代码已实测）",
    }


def _ensure_workspace_meta(module_dir: Path, args) -> None:
    meta = module_dir / "_workspace.json"
    if meta.exists():
        return
    others = [f for f in (REPO / "workspaces").glob("*/_workspace.json")]
    max_order = 0
    for f in others:
        try:
            max_order = max(max_order, int((json.loads(f.read_text(encoding="utf-8")) or {}).get("order") or 0))
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    meta.write_text(json.dumps({
        "name": args.into,
        "emoji": args.emoji or "📚",
        "desc": args.desc or f"{args.todo} 的实操课",
        "order": max_order + 1,
        "category": args.category or "编程基础",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_patch_prompt(course_title: str, cur_title: str, cur_say: str,
                       note_text: str, profile_text: str = "") -> str:
    """拼「现场补课」的用户消息（纯函数，方便单测）。"""
    return (
        f"课程：《{course_title}》\n"
        f"学员当前这一步：《{cur_title}》\n"
        f"这一步的内容：{cur_say[:400]}\n\n"
        f"学员当场提出的问题/想法：\n{note_text}\n\n"
        f"学员画像（按它调整讲法和例子）：{profile_text or '（还没有画像）'}\n\n"
        f"请在他当前这一步**后面**补 2~4 步小灶。只输出 JSON。"
    )


def ask_patch(course_title: str, cur_title: str, cur_say: str, note_text: str,
              max_tokens: int) -> dict:
    """旧接口，保留兼容（新流程用 propose()）。"""
    data = json.loads(strip_json(ai.ask(
        [{"role": "system", "content": PATCH_SYSTEM_PROMPT},
         {"role": "user", "content": build_patch_prompt(
             course_title, cur_title, cur_say, note_text)}],
        timeout=300, max_tokens=max_tokens)))
    return data


MOCK_PATCH_STEPS = [
    {"title": "补：为什么 range 不含 4", "say": "看这段代码，重点看边界。",
     "code": "print(list(range(1, 4)))\nprint(list(range(4)))",
     "celebrate": ""},
    {"title": "练习：边界自查", "exercise": True,
     "say": "写出 range(0, 5) 和 range(5) 的结果，再猜 list(range(2, 2)) 是什么。",
     "check": "能说出左闭右开，空区间是 []",
     "detail": "## 参考答案\n[0,1,2,3,4] 与 [0,1,2,3,4] 一样；range(2,2) 是空区间。\n\n## 为什么\n左闭右开，起点=终点就是空。"},
]


MOCK_PROPOSAL = {
    "summary": "把后面剩余步骤整体换成函数式重构和边界练习，更贴合你想多练的方向",
    "reason": "学员想多练 range 边界与函数",
    "new_tail": [
        {"title": "重构：抽一个倒计数函数", "say": "把倒着数抽成函数 count_down(n)，跑一遍。",
         "code": "def count_down(n):\n    for i in range(n, 0, -1):\n        print(i)\n    print(\"发射！\")\n\ncount_down(3)"},
        {"title": "练习：count_down(0) 会怎样", "exercise": True,
         "say": "跑 count_down(0) 和 count_down(1)，说出结果和为什么。",
         "check": "能说出 range(n, 0, -1) 在 n<=0 时为空",
         "detail": "## 参考答案\ncount_down(0)：range(0, 0, -1) 为空，只打印「发射！」。\n\n## 为什么\n起点=终点即空区间。"},
        {"title": "收尾：边界自查清单", "say": "把 range 的边界规则写进自己的笔记。",
         "celebrate": "🎉 边界问题再也难不倒你"},
    ],
    "rest_map": ["错误处理", "文件读写"],
}


def _validate_merged(module_dir: Path, merged: dict) -> str | None:
    """校验合并后的课程，返回错误文本（None = 通过）。"""
    check_file = module_dir / ".__gen-check.json"
    check_file.write_text(json.dumps(merged, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    try:
        library.parse_course(check_file)
        return None
    except library.CourseError as exc:
        return str(exc)
    finally:
        check_file.unlink(missing_ok=True)


def _verify_sandbox(module_dir: Path, steps: list[dict]) -> list[str]:
    sandbox = module_dir / ".gen-sandbox"
    if sandbox.exists():
        shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True, exist_ok=True)
    return verify_steps(steps, sandbox)


def propose(args) -> dict:
    """分析学员笔记：返回当场补课 patch + 可选的重构提案，不落盘。"""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.course):
        return {"ok": False, "error": "课程 id 只能含字母/数字/-/_"}
    if "/" in args.into or ".." in args.into:
        return {"ok": False, "error": "模块目录名不合法"}
    note_text = str(args.note or "").strip()
    if not note_text:
        return {"ok": False, "error": "缺 --note 学员的笔记内容"}
    module_dir = REPO / "workspaces" / args.into
    course_path, existing = load_existing(module_dir, args.course)
    if existing is None or course_path is None:
        return {"ok": False, "error": f"没找到课程 {args.course}（要先有课程文件）"}
    steps = list(existing.get("steps") or [])
    if not steps:
        return {"ok": False, "error": "这门课还没有步骤"}
    at = max(1, min(int(args.at or 1), len(steps) + 1))
    cur = steps[at - 1] if at - 1 < len(steps) else {}

    if args.mock:
        patch_steps = [dict(s) for s in MOCK_PATCH_STEPS]
        proposal = None if "不需要重构" in note_text else json.loads(json.dumps(MOCK_PROPOSAL))
    else:
        data = json.loads(strip_json(ai.ask(
            [{"role": "system", "content": PATCH_SYSTEM_PROMPT},
             {"role": "user", "content": build_patch_prompt(
                 str(existing.get("title") or ""), str(cur.get("title") or ""),
                 str(cur.get("say") or ""), note_text, profile.text())}],
            timeout=300, max_tokens=args.max_tokens)))
        patch_steps = clean_steps(data.get("patch") or [])
        proposal = data.get("proposal")
        if not isinstance(proposal, dict) or not isinstance(proposal.get("new_tail"), list):
            proposal = None
        else:
            proposal["new_tail"] = clean_steps(proposal["new_tail"])

    tail = (proposal or {}).get("new_tail") or []
    if not patch_steps and not tail:
        return {"ok": False, "error": "模型没给出任何内容，重试一次"}

    _verify_sandbox(module_dir, patch_steps)
    _verify_sandbox(module_dir, tail)
    shutil.rmtree(module_dir / ".gen-sandbox", ignore_errors=True)

    # 校验「补课后」的课程；再校验「补课+重构」的课程
    merged = list(steps)
    merged[at:at] = patch_steps
    if patch_steps:
        err = _validate_merged(module_dir, dict(existing, steps=merged))
        if err:
            return {"ok": False, "error": f"补课内容没过校验：{err}"}
    note = ""
    if proposal:
        cut = at + len(patch_steps)
        merged_tail = list(merged[:cut]) + tail
        err = _validate_merged(module_dir, dict(existing, steps=merged_tail))
        if err:
            proposal = None
            note = "（重构提案没过校验，已丢弃，只保留补课）"

    msg = f"补课 {len(patch_steps)} 步" + (f" + 重构提案（替换 {len(tail)} 步）" if proposal else "")
    return {
        "ok": True,
        "course": str(course_path.relative_to(REPO)),
        "patch": patch_steps,
        "patch_at": at,
        "proposal": proposal,
        "msg": msg + note,
    }


def apply_plan(args) -> dict:
    """按学员批准的方案落盘：补课 +（可选）重构后续内容。"""
    plan_path = Path(args.plan)
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": f"读不了方案文件：{exc}"}
    if not isinstance(plan, dict):
        return {"ok": False, "error": "方案文件格式不对"}
    into = str(plan.get("into") or "")
    course_id = str(plan.get("course") or "")
    if "/" in into or ".." in into or not re.fullmatch(r"[A-Za-z0-9_-]+", course_id):
        return {"ok": False, "error": "方案里的模块/课程 id 不合法"}
    module_dir = REPO / "workspaces" / into
    course_path, existing = load_existing(module_dir, course_id)
    if existing is None or course_path is None:
        return {"ok": False, "error": f"没找到课程 {course_id}"}
    steps = list(existing.get("steps") or [])
    patch_steps = [s for s in (plan.get("patch") or []) if isinstance(s, dict)]
    patch_at = max(1, min(int(plan.get("patch_at") or 1), len(steps) + 1))
    proposal = plan.get("proposal")
    tail = []
    rest_map = []
    if isinstance(proposal, dict):
        tail = [s for s in (proposal.get("new_tail") or []) if isinstance(s, dict)]
        rest_map = [str(x) for x in (proposal.get("rest_map") or []) if str(x).strip()]

    merged = list(steps)
    merged[patch_at:patch_at] = patch_steps
    replaced = 0
    if tail:
        cut = patch_at + len(patch_steps)
        merged = merged[:cut] + tail
        replaced = len(tail)

    err = _validate_merged(module_dir, dict(existing, steps=merged))
    if err:
        return {"ok": False, "error": f"方案没过校验：{err}"}

    new_course = dict(existing)
    new_course["steps"] = merged
    course_path.write_text(json.dumps(new_course, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")

    # 验证记录
    ver = module_dir / f"verification-{course_id}.md"
    lines = [f"\n## 现场补课/重构 · {time.strftime('%Y-%m-%d %H:%M')}",
             f"学员当场提出：{str(plan.get('note') or '')[:200]}"]
    if patch_steps:
        lines.append(f"补课 {len(patch_steps)} 步（插在第 {patch_at} 步之后）")
    if tail:
        lines.append(f"重构：第 {patch_at + len(patch_steps)} 步之后整体替换为 {len(tail)} 步"
                     f"（{str((proposal or {}).get('summary') or '')[:120]}）")
    try:
        with open(ver, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass

    # 课程地图
    if rest_map:
        kept_titles = [str((s or {}).get("title") or "") for s in merged]
        map_lines = [f"# {new_course.get('title')}", ""]
        map_lines.extend(f"- {t}" for t in kept_titles)
        map_lines.append("")
        map_lines.append("## 待生成")
        map_lines.extend(f"- {t}" for t in rest_map)
        (module_dir / f"{course_id}.map.md").write_text(
            "\n".join(map_lines) + "\n", encoding="utf-8")

    msg = (f"已补 {len(patch_steps)} 步" if patch_steps else "")
    if tail:
        msg += ("，并" if msg else "已") + f"按你的确认重写了后面 {replaced} 步"
    return {"ok": True, "course": str(course_path.relative_to(REPO)),
            "added": len(patch_steps), "replaced": replaced, "msg": msg}


def main() -> int:
    ap = argparse.ArgumentParser(description="生成下一节课程（DeepSeek 写课 + 沙盒实测 + 落盘）")
    ap.add_argument("--todo", default="", help="主题（新建课程时给）")
    ap.add_argument("--into", default="", help="目标模块目录名（workspaces/ 下）")
    ap.add_argument("--course", default="", help="课程 id（apply 模式从方案文件里读，可省略）")
    ap.add_argument("--emoji", default="", help="新模块的图标")
    ap.add_argument("--desc", default="", help="新模块的简介")
    ap.add_argument("--category", default="", help="新模块的大类")
    ap.add_argument("--max-tokens", type=int, default=4000, help="模型输出上限")
    ap.add_argument("--mock", action="store_true", help="离线测试：不发网络")
    ap.add_argument("--propose", action="store_true", help="分析学员笔记：返回补课+重构提案（不落盘）")
    ap.add_argument("--apply", action="store_true", help="按学员批准的方案落盘")
    ap.add_argument("--plan", default="", help="apply 模式：学员批准的方案 JSON 文件")
    ap.add_argument("--at", type=int, default=1, help="补课插入位置（0 起的步序号，插到它前面；当前步为 k 时传 k+1）")
    ap.add_argument("--note", default="", help="学员当场提出的问题/想法")
    args = ap.parse_args()

    if not args.into and not args.apply:
        print(json.dumps({"ok": False, "error": "缺 --into 模块目录"}, ensure_ascii=False))
        return 2
    if not args.course and not args.apply:
        print(json.dumps({"ok": False, "error": "缺 --course 课程 id"}, ensure_ascii=False))
        return 2
    try:
        if args.propose:
            result = propose(args)
        elif args.apply:
            result = apply_plan(args)
        else:
            result = generate(args)
    except ai.AIError as exc:
        result = {"ok": False, "error": str(exc)}
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
