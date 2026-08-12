# 参与贡献

[English](CONTRIBUTING_EN.md)

感谢为 PAM 提交问题、文档、测试、Adapter、Provider 或修复。

1. 先通过 Issue 讨论较大的协议、存储或安全变更。
2. Fork 仓库并从主分支创建小而清晰的分支。
3. 在仓库内创建 `.venv`，安装 `.[dev,mcp,crypto]`。
4. 修改行为时补成功与失败测试；同步中英文文档。
5. 运行 pytest、mypy strict、ruff、compileall 和 wheel 构建。
6. PR 说明问题、方案、安全影响、测试和兼容性。

核心保持 local-first 和零服务依赖。不得让 MCP 获得 Govern 权限，不得自动下载模型，不得提交 `.pam/`、密钥、数据库、真实记忆或私密 Trace。协议变更必须提供版本、迁移和固定 Fixture。

提交贡献即表示你有权提交内容，并同意按 Apache-2.0 发布。请遵守 [行为准则](CODE_OF_CONDUCT.md) 和 [安全政策](SECURITY.md)。
