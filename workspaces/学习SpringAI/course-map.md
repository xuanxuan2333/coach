# 课程地图（IDEA 版）

| 序号 | 课程 | 作品 | 步数 | 依赖 |
| --- | --- | --- | --- | --- |
| 00 | 全量复制版 | 复制完整项目，体验全部功能 | 10 | - |
| 01 | IDEA 建项目 | `/api/chat` 第一次回答 | 14 | - |
| 02 | 流式输出 | SSE + 聊天页 | 8 | 01 |
| 03 | 多轮记忆 | 同 session 记得名字 | 11 | 01 |
| 04 | 工具调用 | 计算 + 查进度 | 8 | 03 |
| 05 | MCP | 外部客户端调工具 | 9 | 04 |
| 06 | RAG | 带引用问答 + 拒答 | 14 | 03 |
| 07 | 收尾 | 结构化/异常/健康检查 | 9 | 02/06 |

## 知识点分配

- 01：IDEA Maven 项目、pom/BOM、application.yml、ChatClient、Controller；
- 02：`stream()`、Flux、SSE、页面 fetch；
- 03：SessionService、SessionAdvisors、sessionId；
- 04：`@Tool`、`@ToolParam`、ToolCallingAdvisor；
- 05：`@McpTool`、MCP 现代协议、discover/list/call；
- 06：EmbeddingModel、切片、VectorStore、检索、引用、拒答；
- 07：`entity()` + validateSchema、全局异常、健康检查。

## 不在课程里

- 真语义 embedding / pgvector（参考实现用本地哈希 + 内存向量库）；
- 多 Agent、HITL 工具确认、生产鉴权；
- 前端框架（页面是最小 HTML，够体验流式即可）。
