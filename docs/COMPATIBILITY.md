# 兼容矩阵

[English](en/COMPATIBILITY.md)

| 层 | v1.x 承诺 |
|---|---|
| Python | CPython 3.11、3.12、3.13 |
| 操作系统 | Windows、Linux、macOS；CI 主验证 Ubuntu，Windows 路径有回归测试 |
| SQLite | Python 自带 SQLite，运行时必须包含 FTS5 和 JSON1 |
| MCP SDK | `mcp>=1.2,<3`；CI 覆盖 1.x/2.x stdio |
| Canonical Schema | 1.0，未知顶层字段在 1.1 Pack 中拒绝 |
| SQLite Schema | v3；支持 v1/v2→v3 自动备份迁移 |
| AgentPack | 写 1.1；读 1.0/1.1；提供 1.0→1.1 迁移 |
| Adapter | LangGraph、OpenAI Agents、CrewAI 使用 duck typing；核心无框架依赖 |
| MCP 客户端 | Codex TOML、Claude Code 命令/JSON、Cursor JSON、Generic JSON 输出 |
| 公共 API | `pam.__all__`；按弃用政策维护 |

“兼容”表示协议形状与固定 Fixture 通过，不表示 PAM 自动安装或认证第三方框架。客户端或框架升级后应运行对应集成测试。
