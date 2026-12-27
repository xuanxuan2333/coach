# 验证记录

日期：2026-12-02
机器：macOS，Claude Code 2.1.236，Node v21.7.3，npm 10.5.0，Python 3.12（conda）

课程里的命令都在本机跑过。插件安装类命令放在隔离的 `HOME=/tmp/cc-skill-test` 里跑，
避免动到真实的 `~/.claude`；课程里的 `output` 是这些命令的真实输出（少数做了截断）。

## 插件与技能

| 命令 | 结果 |
|---|---|
| `claude plugin marketplace add anthropics/skills` | `✔ Successfully added marketplace: anthropic-agent-skills` |
| `claude plugin install document-skills@anthropic-agent-skills` | 成功，`details` 显示 4 个技能（docx/pdf/pptx/xlsx），Always-on ~759 tok |
| `claude plugin install example-skills@anthropic-agent-skills` | 成功，12 个技能（含 frontend-design），Always-on ~939 tok |
| `claude plugin marketplace add obra/superpowers` | `✔ Successfully added marketplace: superpowers-dev` |
| `claude plugin install superpowers@superpowers-dev` | 成功，15 个技能，Always-on ~706 tok |
| `claude plugin marketplace add JimLiu/baoyu-skills` | `✔ Successfully added marketplace: baoyu-skills` |
| `claude plugin install baoyu-skills@baoyu-skills` | 成功，22 个技能，Always-on ~2,261 tok |
| `claude plugin disable example-skills` / `enable` | 成功，状态在 disabled / enabled 之间切换 |
| 重复 `install` 同一个插件 | 输出 `already installed`，不报错 |

## 文档课依赖

```bash
python3 -m venv .venv
.venv/bin/pip install openpyxl pypdf reportlab
.venv/bin/python -c "import openpyxl, pypdf; print(openpyxl.__version__, pypdf.__version__)"
# 3.1.5 7.2.0
```

```bash
npm install docx
node -e "const d=require('docx'); console.log(Object.keys(d).length)"
# 333
```

> 本机没有 LibreOffice。02 课的 PDF 用 `reportlab` 直接生成、`pypdf` 合并，
> 不依赖 Word 转 PDF，所以不需要 LibreOffice。

## 选型课用到的仓库

```bash
git clone --depth 1 https://github.com/obra/superpowers.git
git clone --depth 1 https://github.com/JimLiu/baoyu-skills.git
git -C superpowers log -1 --format='%cs | %s'
# 2026-11-03 | Release v7.0.2: brainstorming tuning, harness bootstrap fixes, SDD helper fixes (#2657)
git -C baoyu-skills log -1 --format='%cs | %s'
# 2026-11-19 | feat(baoyu-podcast-summary): add podcast and interview summary skill
```

`grep` 审计命令在 `superpowers/skills/brainstorming` 上能命中本地服务、
`.last-token`、`127.0.0.1` 等内容；在 `baoyu-format-markdown` 上能命中
`bun/npx` 依赖。课程里的输出是这些真实结果的摘录。

## 课程校验

```bash
python3 tools/check_courses.py workspaces/学习Skills
# ✓ 1 个工作区 / 6 门课 / 68 步，没有错误（6 个警告）

python3 -m unittest discover -s tests
# Ran 26 tests ... OK

python3 scripts/smoke_ui.py
# 渲染了 669 个步骤
# ✓ UI 冒烟测试通过
```

6 个警告都是收尾步「纯讲解、不需要指路」，符合预期。

## 端到端跑过两次

用真实 `claude -p` 跑了两条，环境是隔离 HOME + 本机 DeepSeek 兼容接口（`deepseek-v4-pro`）：

1. **01 课的核心动作**：提示词「用 frontend-design 技能写 index.html：一个标题、一句介绍、三个链接」。
   第一次长回复在「Connection lost mid-response」处断了，没有落文件；把要求压短后重跑成功，
   生成了 2.9KB 的 `index.html`。所以 01 课第 8 步加了一句断流提示。
2. **04 课的个人技能**：把课程里那份完整的 `SKILL.md` 放进 `~/.claude/skills/weekly-report/`，
   新会话里只说「帮我写这周周报：……」——它自动用了技能，输出正好三段
   「本周完成 / 问题与风险 / 下周计划」，并主动说明「未提供项目名，我没有编造」。

## 没有覆盖的部分

- **真实模型输出**：课程写的是提示词和验收标准，没有把 Claude 的回答固定成 `output`；
  不同模型（尤其 DeepSeek 兼容接口）措辞会不一样，验收看 `check`，不要逐字对。
- **`~/.claude/skills/` 的自动加载**：已验证目录结构和个人技能写法，但「新会话是否自动触发」
  依赖运行时；课程里给了 `/weekly-report` 显式调用和改 `description` 两条兜底。
- **宝玉技能包的脚本**：`baoyu-format-markdown` 需要 `bun` 或 `npx`；本机没装 bun，
  课程里给了「不用脚本、按 SKILL.md 手工排版」的兜底。
- **npm 全局缓存**：本机 `~/.npm` 里有 2024 年留下的 root 归属日志，但 `_cacache` 可写；
  如果 Word 步骤报 EPERM，课程里给了 `npm config set cache ~/.npm-cache` 的绕过方式。
