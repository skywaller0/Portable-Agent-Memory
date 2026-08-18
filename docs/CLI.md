# CLI 参考

[English](en/CLI.md)

```text
pam [--home PATH] COMMAND [arguments]
```

`--home` 必须放在子命令前。默认 `PAM_HOME` 是仓库内的 `.pam/`。Scope 参数包括 `--organization-id`、`--user-id`、`--project-id`、`--agent-id` 和 `--session-id`。

## 初始化与配置

```powershell
pam init
pam config validate
pam config template
pam config show
pam config get retrieval_mode
pam config set retrieval_mode hybrid
pam doctor [--repair]
pam migrate
```

`config set` 的值优先按 JSON 解析，例如 `true`、`384` 或对象；无法解析时作为普通字符串。`home` 可读取但不可修改。路径字段默认不能越出 `PAM_HOME`。`doctor --repair` 只重建 FTS，不删除资产。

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

相同 Memory 正文在相同 Scope 内幂等合并。相同 `conflict_key` 的不同事实进入 Candidate，由 `resolve-conflict` 人工裁决。混合检索先执行 `pam config set retrieval_mode hybrid`；Embedding 会缓存在本地 SQLite。

```powershell
pam embedding-rebuild [--include-history] [scope]
```

不带 Scope 时重建当前 Provider 的全部可见缓存；带 Scope 时只重建该 Scope 可见资产，不清空其他 Scope 的缓存。

## Role、Skill 与审核

```text
pam role NAME INSTRUCTIONS [--description TEXT] [scope]
pam skill NAME INSTRUCTIONS [--description TEXT] [scope]
pam skill-revise ACTIVE_ID INSTRUCTIONS [--reason TEXT]
pam skill-diff CANDIDATE_ID
pam skill-history ASSET_ID
pam skill-rollback ACTIVE_ID HISTORICAL_ID [--reason TEXT]
pam skill-validate CANDIDATE_ID --validator NAME [--actor NAME]
pam replay-template PATH
pam skill-replay CANDIDATE_ID --file SUITE.json [--actor NAME]
pam skill-replay CANDIDATE_ID --passed N --total N --suite NAME [--notes TEXT]
pam review CANDIDATE_ID [--html PATH]
pam promote ASSET_ID [--actor NAME] [--validation-override --reason TEXT]
pam reject ASSET_ID [--actor NAME]
pam archive ASSET_ID [--actor NAME]
```

`replay-template` 生成 Replay Suite 1.0 JSON。每个用例使用命令参数数组，支持期望退出码、stdout/stderr 子串断言和超时；执行目录固定为 `project_path`，Suite 文件也必须位于该目录内。详细结果、Suite SHA-256 和 Skill 内容 SHA-256 会进入资产 metadata，并生成 Evidence 与审计摘要。手工 `passed/total` 方式为兼容接口。

示例：

```json
{
  "version": "1.0",
  "name": "local-regression",
  "cases": [
    {
      "name": "project-tests",
      "command": [".venv\\Scripts\\python.exe", "-m", "pytest", "-q"],
      "expected_exit_code": 0,
      "stdout_contains": [],
      "stderr_contains": [],
      "timeout_seconds": 120
    }
  ]
}
```

`review --html` 只生成本地只读报告。验证、回放或风险门禁的人工覆盖必须同时提供 `--validation-override --reason TEXT`。

## Feedback 与 Adapter

```text
pam feedback RUN_ID TASK_KEY success|failure|partial [--score N] [--notes TEXT]
  [--step TEXT ...] [scope]
pam ingest-trace langgraph|openai-agents|crewai|json|jsonl FILE RUN_ID TASK_KEY
  [--outcome VALUE] [--score N] [--notes TEXT] [scope]
pam distill
```

`FILE=-` 从 stdin 读取。失败轨迹作为 Candidate 的避免事项，不会自动成为正式 Skill 步骤。

## AgentPack 与签名

```text
pam export PATH [--include-candidates] [--no-history]
  [--signing-key PRIVATE.pem --publisher NAME]
pam import PATH [--on-conflict reject|overwrite] [--dry-run]
pam pack-migrate SOURCE DESTINATION [--signing-key PRIVATE.pem --publisher NAME]
pam keygen --private PRIVATE.pem --public PUBLIC.pem
```

签名需要安装 `.[crypto]`。`import --dry-run` 执行完整解析、完整性、安全和签名校验，但不写 Store。

## 备份与恢复

```powershell
pam backup create [--label NAME]
pam backup list
pam backup verify .\.pam\backups\BACKUP.db
pam restore .\.pam\backups\BACKUP.db --yes [--actor NAME]
```

备份必须位于 `.pam/backups/`。校验会报告 SQLite 完整性、Schema 版本、大小和 SHA-256。恢复前自动创建 `pre-restore` 保护备份，恢复后运行 PAM 完整性检查并写审计。恢复前应停止其他 PAM/MCP 进程。

## 查询、维护与治理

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

批量破坏性操作默认仅预览，`--yes` 才执行；`scope-delete` 拒绝空 Scope。

## 编译与客户端

```text
pam compile agent-skills|prompt|openai-agents|langgraph OUTPUT [--kind KIND ...] [scope]
pam connect codex|claude-code|cursor|generic
```

编译器只处理 Active Asset。`connect` 只打印配置，不修改客户端文件。

编译输出目录会维护 `.pam-generated.json` 清单；重复编译时只清理此前由 PAM 管理且已不再生成的文件，不会删除清单之外的用户文件。
