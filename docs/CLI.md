# CLI 参考

[English](en/CLI.md)

```text
pam [--home PATH] COMMAND [arguments]
```

`--home` 必须放在子命令前。Scope 参数为 `--organization-id`、`--user-id`、`--project-id`、`--agent-id`、`--session-id`。

## 初始化与配置

| 命令 | 作用 |
|---|---|
| `pam init` | 创建 PAM_HOME、配置和 SQLite Schema |
| `pam config validate` | 严格验证字段、类型、范围和路径 |
| `pam config template` | 输出安全模板，不覆盖文件 |
| `pam doctor [--repair]` | 完整性检查；repair 只重建 FTS |
| `pam migrate` | 备份并升级 SQLite Schema |

## Memory 与检索

```text
pam remember CONTENT [--name NAME] [--kind TYPE] [--confidence N]
  [--sensitivity LABEL] [--source-ref REF] [--conflict-key KEY] [scope]
pam recall QUERY [--kind KIND ...] [--limit N] [--include-candidates]
  [--include-history] [--as-of TIME] [--explain] [--metadata KEY=JSON ...] [scope]
pam revise ASSET_ID NEW_CONTENT [--confidence N] [--reason TEXT] [--source-ref REF]
pam history ASSET_ID
pam resolve-conflict CANDIDATE_ID ACTIVE_ID [--reason TEXT] [--actor NAME]
pam evidence ASSET_ID EVIDENCE_ID
```

## Role、Skill 与审核

```text
pam role NAME INSTRUCTIONS [--description TEXT] [scope]
pam skill NAME INSTRUCTIONS [--description TEXT] [scope]
pam skill-revise ACTIVE_ID INSTRUCTIONS [--reason TEXT]
pam skill-diff CANDIDATE_ID
pam skill-history ASSET_ID
pam skill-rollback ACTIVE_ID HISTORICAL_ID [--reason TEXT]
pam skill-validate CANDIDATE_ID --validator NAME [--actor NAME]
pam skill-replay CANDIDATE_ID --passed N --total N --suite NAME [--notes TEXT]
pam review CANDIDATE_ID [--html PATH]
pam promote ASSET_ID [--actor NAME] [--validation-override --reason TEXT]
pam reject ASSET_ID [--actor NAME]
pam archive ASSET_ID [--actor NAME]
```

`review --html` 生成只读本地页面，不启动服务、不提供晋升按钮。验证器只能选择配置 allowlist 名称。覆盖任何风险/验证/回放门禁都必须填写原因。

## Feedback 与 Adapter

```text
pam feedback RUN_ID TASK_KEY success|failure|partial [--score N] [--notes TEXT]
  [--step TEXT ...] [scope]
pam ingest-trace langgraph|openai-agents|crewai|json|jsonl FILE RUN_ID TASK_KEY
  [--outcome VALUE] [--score N] [--notes TEXT] [scope]
pam distill
```

`FILE=-` 从 stdin 读取。失败轨迹只作为 Candidate 反例，不自动成为 Skill 步骤。

## AgentPack 与签名

```text
pam export PATH [--include-candidates] [--no-history]
  [--signing-key PRIVATE.pem --publisher NAME]
pam import PATH [--on-conflict reject|overwrite] [--dry-run]
pam pack-migrate SOURCE DESTINATION [--signing-key PRIVATE.pem --publisher NAME]
pam keygen --private PRIVATE.pem --public PUBLIC.pem
```

签名命令需要 `[crypto]`。`import --dry-run` 执行完整解析/安全/签名验证但不写 Store。

## 查询、维护和治理

```text
pam list [--kind KIND ...] [--status STATUS ...] [--limit N] [scope]
pam show ASSET_ID
pam forget ASSET_ID --yes
pam conflicts [--limit N] [scope]
pam audit [--action ACTION] [--limit N]
pam stats
pam gc [--yes]
pam scope-delete [scope] [--yes] [--actor NAME]
pam retention [--yes] [--actor NAME]
pam batch-remember FILE [--continue-on-error]
```

`forget` 和批量破坏性操作需要显式确认；`scope-delete` 拒绝空 Scope。

## 编译与客户端

```text
pam compile agent-skills|prompt|openai-agents|langgraph OUTPUT [--kind KIND ...] [scope]
pam connect codex|claude-code|cursor|generic
```

编译器只处理 Active Asset；connect 只打印配置。
