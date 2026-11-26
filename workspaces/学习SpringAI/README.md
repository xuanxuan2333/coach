# 学习 Spring AI（IDEA 版）

配套参考实现：`~/Documents/AI/dongshou/spring-ai-idea-lab`
你会在课程里自己建一个新项目：`~/Documents/AI/dongshou/spring-ai-idea`。

这套课从 **IntelliJ IDEA 的 New Project** 开始，不打开任何现成项目：
建 Maven 项目 → 写 pom/配置 → 写 Java 文件 → 运行 → 每次只加一个能力，加完立刻跑一遍。

## 七门课

| 序号 | 课程 | 做完你会得到 | 步数 | 依赖 |
| --- | --- | --- | --- | --- |
| 01 | [IDEA 建项目：跑通第一次对话](01-IDEA建项目与第一次对话.json) | 空项目 → `/api/chat` 能回答 | 14 | 无 |
| 02 | [流式输出：让回答一个字一个字出来](02-流式输出与聊天页面.json) | SSE + 自己的聊天页 | 8 | 01 |
| 03 | [多轮记忆：让它记住你](03-多轮记忆.json) | 同一 session 记得你，换 session 失忆 | 10 | 01 |
| 04 | [工具调用：让它会查、会算](04-工具调用.json) | 一次问完计算 + 进度 | 8 | 03 |
| 05 | [MCP：把工具交给外部客户端](05-MCP服务器.json) | `tools/list` / `tools/call` 能跑 | 9 | 04 |
| 06 | [RAG：让助教查自己的资料](06-RAG知识库问答.json) | 带 [1] 引用、资料外拒答 | 14 | 03 |
| 07 | [收尾：结构化输出、异常与健康检查](07-收尾-结构化异常与健康检查.json) | `/api/plan`、400 错误、`/api/health` | 9 | 02/06 |

总计 **72 步，约 2 小时**。每门课 8~14 步，一步一个动作；01 是 02/03 的前置，04 依赖 03，05 依赖 04，06 依赖 03。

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
