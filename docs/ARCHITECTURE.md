# 架构

[English](en/ARCHITECTURE.md)

```text
Codex / Claude Code / Cursor / Agent Runtime
                    │ MCP stdio / Python API
                    ▼
            MCPHandlers / Adapters
                    │
                    ▼
               PAMService
     ┌──────────────┼───────────────┐
     │              │               │
 Governance      Retrieval       Distillation
 lifecycle,      keyword +       Feedback →
 replay, risk    local hybrid     Skill Candidate
     │              │               │
     └──────────────┼───────────────┘
                    ▼
       Store Protocol / SQLiteStore
                    │
         SQLite + FTS5 + Audit
                    │
           AgentPack / Compiler
```

## 模块职责

- `models.py`：Canonical Asset、Evidence、Feedback、Scope、SearchResult。
- `service.py`：生命周期、不变量、Skill 验证/回放/风险、混合检索协调。
- `store_protocol.py`：核心 Store、可选维护、Embedding 缓存和数据治理契约。
- `store.py`：SQLite Schema v3、事务、FTS5、Embedding 缓存、迁移、备份恢复、审计、删除和保留。
- `embedding.py`：可选 dependency-free Hashing Provider 与余弦相似度。
- `replay.py`：严格 Replay Suite 解析与本地逐用例执行。
- `risk.py`：确定性 Prompt Injection 审核信号；不是通用检测器。
- `adapters/`：LangGraph、OpenAI Agents、CrewAI、JSON/JSONL 双向边界。
- `mcp_api.py` / `mcp_server.py`：无传输业务处理与 MCP stdio 注册。
- `agentpack.py` / `signing.py`：便携包、迁移、完整性和发布者签名。
- `compiler.py`：Active Asset 目标格式编译。
- `review.py`：不带治理按钮的只读 HTML 审核产物。

## 生命周期

Role/Skill 默认 Candidate。只有可信 CLI 可以 promote/reject/archive；MCP 没有 Govern 能力。Skill 晋升可要求 allowlist 验证命令和回放阈值；内容哈希保证结果不能复用于修改后的 Skill。高风险内容默认阻止晋升，人工覆盖必须说明原因并审计。

## 检索

关键词模式使用 FTS5、CJK/标点子串回退、metadata、Scope、有效期、置信度和时效排序。混合模式增加所有可见候选，使用本地 HashingEmbeddingProvider 计算字符/词特征余弦，再按配置融合关键词与 embedding 分数。向量以 Provider、维度和内容哈希缓存在 SQLite，内容改变后自动重算。它提供模糊相似性，不宣称模型语义理解。

## 信任边界

Evidence、Agent 输出、网页和 Tool 输出均是不可信数据；渲染上下文时不会变成系统权限。CLI 人工操作是较高信任边界，但仍受配置、状态机、风险和审计规则约束。拥有任意 Shell 权限的 Agent 可绕过 MCP 边界，因此部署必须使用操作系统权限隔离。

## 扩展

Store 扩展通过结构化 Protocol；Trace Adapter 通过 `pam.trace_adapters` Entry Point；Embedding Provider 可注入 `PAMService`。核心不导入第三方 Agent SDK，不下载模型，不启动外部服务。
