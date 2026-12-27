# 学习 Spring AI（IDEA 版）

配套参考实现：`~/Documents/AI/dongshou/spring-ai-idea-lab`
你会在课程里自己建一个新项目：`~/Documents/AI/dongshou/spring-ai-idea`。

手动版从 **IntelliJ IDEA 的 New Project** 开始，不打开任何现成项目：
建 Maven 项目 → 写 pom/配置 → 写 Java 文件 → 运行 → 每次只加一个能力，加完立刻跑一遍。
全量版则把完整项目复制过来，直接体验功能，不显示源码。

## 两条路线

| 路线 | 课程 | 做完你会得到 | 步数 | 依赖 |
| --- | --- | --- | --- | --- |
| 全量复制 | [全量复制版：直接跑完整项目](00-全量复制版-直接跑完整项目.json) | 复制全部文件，逐个体验 7 个功能 | 10 | 无 |
| 手动 | [IDEA 建项目：跑通第一次对话](01-IDEA建项目与第一次对话.json) | 空项目 → `/api/chat` 能回答 | 14 | 无 |
| 手动 | [流式输出：让回答一个字一个字出来](02-流式输出与聊天页面.json) | SSE + 自己的聊天页 | 8 | 01 |
| 手动 | [多轮记忆：让它记住你](03-多轮记忆.json) | 同一 session 记得你，换 session 失忆 | 11 | 01 |
| 手动 | [工具调用：让它会查、会算](04-工具调用.json) | 一次问完计算 + 进度 | 8 | 03 |
| 手动 | [MCP：把工具交给外部客户端](05-MCP服务器.json) | `tools/list` / `tools/call` 能跑 | 9 | 04 |
| 手动 | [RAG：让助教查自己的资料](06-RAG知识库问答.json) | 带 [1] 引用、资料外拒答 | 14 | 03 |
| 手动 | [收尾：结构化输出、异常与健康检查](07-收尾-结构化异常与健康检查.json) | `/api/plan`、400 错误、`/api/health` | 9 | 02/06 |

全量版 10 步，约 20 分钟；手动版 73 步，约 2 小时。两条路线独立，可先全量后手动。

## 全量版和手动版怎么选

- **先看效果 / 时间少**：走全量版 00，复制整个项目，按 7 组请求体验功能，不显示代码。
- **想自己写 / 理解代码**：走手动版 01~07，新建项目、写文件、改代码，每门课有「读代码」步骤。
- **两者都保留**：全量版复制到 `spring-ai-idea-full`，手动版用 `spring-ai-idea`，互不覆盖。

## 改代码的步骤怎么读

新建文件给完整内容；**在已有代码上改的步骤只给改动片段**：
会写清「打开哪个文件、找到哪个方法、改哪几行」，不会让你整文件替换。

例如第 03 门替换 ChatService：只改字段、构造器、两个方法和一个 `sessionId` 工具；
原来的 `chat()` / `stream()` 骨架保留。

## 开始前

1. 装好 **IntelliJ IDEA 2024.2+**（Ultimate 或带 Spring 插件）和 **JDK 21+**；
2. 有 DeepSeek key：终端 `export DEEPSEEK_API_KEY=sk-...`，或写进 IDEA Run Configuration 的环境变量；
3. 不需要克隆参考项目；课程会带你从 New Project 开始。

## 为什么是 Maven 项目，不是 Spring Initializr

IDEA 2024.2 的 Spring Boot 向导不一定带 Spring AI 2.1 依赖。
课程用 Maven 空项目 + 手写 pom：版本可控、依赖看得见，也避免向导版本不一致。

## 参考实现怎么用

`spring-ai-idea-lab/` 是同一条路线的完整答案：

- 卡住时对照文件，不要整包复制；
- 它的 README 列出每个接口和启动方式；
- 课程里的代码与它保持一致（包名 `dev.dongshou.springai`）。

## 验收

- 01：IDEA 里点 Run，`/api/chat` 返回中文；
- 02：浏览器里字逐个出现；
- 03：同 session 记得名字，换 session 不知道；
- 04：终端出现工具调用日志，回答含 60；
- 05：MCP `tools/list` 返回两个工具，`tools/call` 算出 60；
- 06：`/api/ask` 带 [1]，资料外拒答；
- 07：`/api/plan` 出 JSON，空 message 返回 400，`/api/health` 是 UP。

## 改课

```bash
python3 tools/check_courses.py workspaces/学习SpringAI
python3 scripts/smoke_ui.py
```

课程是数据，不要改 `app.py`。`find` 用 IDEA/浏览器屏幕上的真实中英文；`code` 都是可复制文件内容。
