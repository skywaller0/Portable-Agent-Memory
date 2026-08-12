# 运维手册

[English](en/OPERATIONS.md)

## 数据布局

默认所有运行数据在仓库 `.pam/`：`pam.db`、`config.json`、`backups/`、`packs/`、`skills/`、`logs/` 和临时目录。`restrict_paths_to_home=true` 时数据路径不能越出该目录。

## 日常检查

```powershell
pam config validate
pam doctor
pam stats
pam audit --limit 50
```

`doctor --repair` 只重建派生 FTS 索引，不修改 Canonical Asset。

## 数据库升级和备份

```powershell
pam migrate
```

Schema 变更前使用 SQLite Backup API 创建一致性副本到 `.pam/backups/`。升级前停止其他 PAM 写入进程；升级后运行 `doctor`。数据库不支持原地降级，恢复旧版本必须使用升级前备份。

```powershell
pam backup create --label checkpoint
pam backup list
pam backup verify .\.pam\backups\BACKUP.db
pam restore .\.pam\backups\BACKUP.db --yes
```

`verify` 检查 SQLite 完整性、受支持的 Schema 和 SHA-256。`restore` 只接受 `.pam/backups/` 中的有效数据库，覆盖前创建 `pre-restore` 保护备份，恢复后运行完整 PAM 一致性检查并写审计。

混合检索的 Embedding 也位于 `pam.db`。内容修改会按哈希自动重算；切换 Provider、维度或需要主动刷新时运行 `pam embedding-rebuild`，可附带 Scope 参数缩小范围。

## AgentPack 迁移与签名

```powershell
pam pack-migrate old.agentpack new.agentpack
pam keygen --private .\.pam\keys\publisher.pem --public .\.pam\keys\publisher.pub.pem
pam export release.agentpack --signing-key .\.pam\keys\publisher.pem --publisher "Your Project"
```

私钥不得提交。验证签名需要在配置中设置受信任公钥；包内存在签名不等于发布者受信任。

## 删除和保留

```powershell
pam scope-delete --project-id pam
pam scope-delete --project-id pam --yes
pam retention
pam retention --yes
pam gc
pam gc --yes
```

所有破坏性批量操作默认预览。Scope 删除严格匹配，不采用召回继承；共享 Evidence 和存活版本链受保护。保留天数为 `0` 表示禁用。应用层删除不保证 WAL、备份、文件系统或 SSD 的物理擦除。

## 恢复

1. 停止 PAM/MCP 进程。
2. 复制当前 `.pam/` 到隔离目录。
3. 运行 `pam backup verify BACKUP.db`，再运行 `pam restore BACKUP.db --yes`。
4. 运行 `pam doctor`；必要时 `pam doctor --repair`。
5. 使用最小 Scope 召回确认数据，而不是立即开放所有客户端。

AgentPack 是资产交换格式，不包含 Feedback 和完整 Audit，不能替代数据库灾难恢复备份。
