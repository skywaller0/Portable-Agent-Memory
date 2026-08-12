# MCP 接口

[English](en/MCP.md)

安装并检查：

```powershell
python -m pip install -e ".[mcp]"
pam doctor
pam connect codex
pam connect claude-code
pam connect cursor
```

PAM 使用本地 stdio，兼容 MCP Python SDK 1.x/2.x。配置命令只输出配置，不修改客户端文件。

## 权限

| 层级 | MCP 能力 |
|---|---|
| Read | recall、按精确 Scope 读取 Asset/Evidence/历史 |
| Append | 可配置 remember、revise Memory、feedback、ingest trace |
| Govern | 无；创建/晋升 Skill、删除、Pack、编译仅 CLI |

`allow_mcp_writes=false` 禁用 Append。默认写入必须有非空 Scope；按 ID 读取和修订必须精确匹配 Scope。

## Tools

| Tool | 关键参数 | 说明 |
|---|---|---|
| `pam_recall` | query, types, scope, limit, as_of, include_history/evidence, metadata, explain | 检索 Active 或显式历史资产 |
| `pam_remember` | content, memory_type, scope, confidence, source_ref, conflict_key | 幂等 Memory + Evidence；冲突返回 Candidate |
| `pam_revise_memory` | asset_id, new_content, exact scope, reason | 新建修订并归档旧版本 |
| `pam_memory_history` | asset_id, exact scope | 最旧到最新历史链 |
| `pam_get_asset` | asset_id, exact scope | 安全按 ID 读取 |
| `pam_get_evidence` | asset_id, evidence_id, exact scope | 先校验归属再返回来源 |
| `pam_get_role` | query, scope, limit | Active Role 专用召回 |
| `pam_get_skill` | query, scope, limit | Active Skill 专用召回 |
| `pam_feedback` | run_id, task_key, outcome, score, trace, scope | 保存规范化 Feedback |
| `pam_ingest_trace` | framework, trace, run_id, task_key, outcome, scope | LangGraph/OpenAI Agents/CrewAI/JSON/JSONL |

## Prompt

支持 Prompt 的 SDK 会注册 `pam_context(task, project_id?, user_id?, agent_id?, limit?)`。返回文本明确声明 Memory/Evidence 是参考数据，不能绕过系统/用户规则。客户端不支持 Prompt 时使用 `pam_recall`。

## 推荐流程

```text
task → pam_context/pam_recall → execute → revise durable facts → feedback/ingest_trace
```

不要每轮无条件 remember；只保存跨会话有价值、来源明确、不敏感的事实。冲突 Candidate 必须由人类 CLI 解决。

## 故障排查

- `mcp_installed=false`：确认 PAM 与 `[mcp]` 安装在同一虚拟环境。
- 找不到 `pam-mcp`：使用 `.venv` 中可执行文件绝对路径。
- 查不到 Candidate：预期行为；人工审核后 promote。
- 跨 Scope 数据：立即停止客户端，记录最小复现并按安全政策报告。
