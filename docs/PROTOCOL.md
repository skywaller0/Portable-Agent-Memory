# PAM 数据协议

[English](en/PROTOCOL.md)

## Canonical Asset Schema 1.0

Memory、Role、Skill 共用稳定顶层对象。机器可读 Schema 位于 [`schemas/asset-1.0.json`](../schemas/asset-1.0.json)，也由 `pam.CANONICAL_ASSET_SCHEMA` 暴露；版本是 `pam.CANONICAL_SCHEMA_VERSION == "1.0"`。

必填核心字段：`id`、`kind`、`name`、`content`、`status`、`scope`、`confidence`、`sensitivity`、`evidence_ids`、`metadata`、`version`、`valid_from`、`created_at`、`updated_at`。可选字段：`subtype`、`description`、`valid_until`。

```json
{
  "id": "asset_...",
  "kind": "memory",
  "subtype": "preference",
  "name": "Testing preference",
  "description": "Durable user preference",
  "content": "Every code change needs tests.",
  "status": "active",
  "scope": {"organization_id": null, "user_id": "alice", "project_id": "pam", "agent_id": null, "session_id": null},
  "confidence": 0.9,
  "sensitivity": "normal",
  "evidence_ids": ["ev_..."],
  "metadata": {},
  "version": 1,
  "valid_from": "2026-08-12T00:00:00+00:00",
  "valid_until": null,
  "created_at": "2026-08-12T00:00:00+00:00",
  "updated_at": "2026-08-12T00:00:00+00:00"
}
```

枚举闭集：`kind=memory|role|skill`，`status=candidate|active|archived|rejected`，`sensitivity=public|normal|sensitive|restricted`。1.1 AgentPack 中未知顶层字段拒绝；扩展数据必须放入 `metadata`。时间是带时区 ISO 8601，文本是 UTF-8，ID 导入导出保持不变。

## Scope

Scope 维度按 `organization_id → user_id → project_id → agent_id → session_id` 表示。召回采用向下继承：宽 Scope 资产在窄上下文可见，窄 Scope 资产不会向外泄漏。按 ID、Evidence、历史和删除使用精确 Scope，不采用继承。

## 正确性与历史

- 相同 Scope、Memory subtype 和规范化正文幂等合并，Evidence 去重合并，置信度只升不降。
- `conflict_key` 相同但正文不同生成 Candidate；不能由 MCP 解决。
- 修订创建新 Asset；新版本 `metadata.supersedes` 指向旧版本，旧版本 `metadata.superseded_by` 指向新版本。
- 双向引用、Kind、Scope 和循环在完整性检查与 AgentPack 导入中验证。
- Skill 修订、回滚、验证和回放始终先生成/保留 Candidate 治理边界。

## Evidence 与 Feedback

Evidence 保存来源类型、引用、摘要、actor、metadata 和时间。它是来源材料，不拥有指令权限。Feedback 保存 run、task、outcome、可选 score、最小必要 trace 和 Scope，用于确定性提炼 Skill Candidate。

## AgentPack 1.1

ZIP 结构：

```text
manifest.json
checksums.json
signature.json             # 可选
memories/assets.jsonl
roles/assets.jsonl
skills/assets.jsonl
evidence/*.json
skills/<compiled>/SKILL.md
```

`checksums.json` 覆盖除自身和 `signature.json` 外的 Payload。可选 `signature.json` 使用 Ed25519 签署校验和摘要，包含 publisher 和公钥指纹。验证签名必须由本地配置指定受信任公钥；自带签名不自动建立信任。

PAM 写 1.1，读 1.0/1.1。1.0 的历史拼写 `memorys/` 仅为兼容保留，迁移后使用 `memories/`：

```powershell
pam pack-migrate old.agentpack new.agentpack
```

导入还验证 ZIP 路径、加密 Entry、文件数、单文件/总大小、压缩比、Manifest 数量、Evidence 引用、历史闭包和重复 ID。JSON/JSONL 不执行代码；禁止 Pickle。

## 版本关系

Python 包、Canonical Schema、SQLite Schema 和 AgentPack 各自独立版本。包 `1.1.1` 使用 Canonical Schema `1.0`、SQLite Schema `3`、AgentPack `1.1`。SQLite v3 新增可重建的 Embedding 缓存，不改变 Canonical Asset。任一格式升级都必须提供兼容 Fixture、迁移说明和回归测试。
