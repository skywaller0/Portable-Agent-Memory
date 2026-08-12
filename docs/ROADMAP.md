# 路线图

[English](en/ROADMAP.md)

## v1.1 local-first（已完成）

- [x] SQLite + FTS5、Store Protocol 和契约测试
- [x] Canonical Asset Schema 1.0 与稳定公共 Python API
- [x] Memory 去重、Evidence、冲突、修订、时间点和 Scope 检索
- [x] 可选本地 Hashing Embedding 与 keyword/semantic/metadata 混合检索
- [x] LangGraph、OpenAI Agents、CrewAI、JSON/JSONL Adapter
- [x] Codex、Claude Code、Cursor 配置输出与 MCP stdio 验收
- [x] 10 个 MCP Tool 和 `pam_context` MCP Prompt
- [x] Skill Diff、验证、回放阈值、风险评分、审核页、历史和回滚
- [x] 可执行 Replay Suite、逐用例断言、超时和内容哈希门禁
- [x] SQLite Embedding 缓存、自动失效和按 Scope 重建
- [x] 数据库备份列表、完整性校验、恢复和恢复前保护备份
- [x] 本地配置 show/get/set CLI
- [x] AgentPack 1.1、1.0 兼容/迁移、Ed25519 发布者签名
- [x] 严格配置、Schema 迁移、备份、修复、Scope 删除、保留、审计
- [x] Python 3.11–3.13 与 MCP 1.x/2.x CI、发布流程、完整中英文文档

v1.1 完成标准：无模型 API、无外部数据库也可完成 Memory→Feedback→Skill Candidate→可执行回放→批准→MCP/Adapter 调用→AgentPack 迁移，并可通过本地备份恢复数据库。

## v1.x 维护方向

- 检索 Provider 插件生态与更强的离线模型适配
- 更多 Agent Runtime Adapter 和真实客户端版本夹具
- Canonical Schema / AgentPack 向前兼容迁移
- 性能、可观察性和开发者体验改进

这些改进不得绕过 v1.x Scope、审批、签名信任和安全默认值。

## 可选服务化层（不属于 local-first 核心）

- PostgreSQL Store
- 多租户身份认证与授权
- 网络 MCP Transport、TLS 和限流
- 敏感字段加密和密钥轮换
- 面向服务部署的合规审计导出

这些能力必须作为可选层设计，不得破坏 SQLite local-first 安装。

## 明确不做

- 不重新实现通用 Agent Runtime。
- 不让 Agent 自行发布长期 Role/Skill。
- 不把外部数据库、模型或向量服务变成基础安装条件。
- 不把确定性风险规则描述为完整 Prompt Injection 检测器。
- 不以 UI 代替协议、测试和治理边界。
