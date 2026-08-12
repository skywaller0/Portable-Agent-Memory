# 兼容与弃用政策

[English](en/DEPRECATION.md)

- `pam.__all__`、文档化 CLI、Canonical Schema 和 AgentPack 分别管理版本。
- 公共 Python API/CLI 的弃用至少保留一个次版本，并在运行提示、Changelog 和迁移文档中说明替代方式。
- Canonical Schema 1.x 新增信息优先进入 `metadata`；改变已知字段语义需要主版本。
- AgentPack 有独立版本；PAM v1.0 写 1.1、读 1.0/1.1。移除旧格式读取支持前至少跨一个 PAM 次版本公告。
- SQLite 只支持向前迁移，迁移前备份；不提供数据库降级。
- 安全修复可以拒绝过去接受的不安全输入，但必须记录影响和迁移方式。
- 0.6 服务化能力不会通过改变 local-first 默认语义偷偷加入。
