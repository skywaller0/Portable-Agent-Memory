# 开发指南

[English](en/DEVELOPMENT.md)

## 环境

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,mcp,crypto]"
$env:PYTHONPATH = "src"
```

依赖、临时文件、数据库和构建产物应留在仓库。不要提交 `.pam/`、密钥或真实记忆。

## 质量门禁

```powershell
python -m pytest
python -m mypy src/pam
python -m ruff check .
python -m compileall -q src tests examples
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

安全不变量（Scope、治理、签名、ZIP、删除）必须有失败路径测试。核心测试不能依赖网络、模型 API 或第三方 Agent SDK。

## 扩展 Store

实现 `Store` 核心契约；只在真正支持时实现 `MaintenanceStore` / `DataGovernanceStore` 并声明 `StoreCapabilities`。新实现必须复用契约测试，保持事务、Scope、历史和审计语义。外部数据库只能是可选依赖。

## 扩展 Adapter

实现 `TraceAdapter.to_feedback()`，并提供从 PAM `SearchResult` 注入框架上下文的方法。核心使用 duck typing。第三方包可注册：

```toml
[project.entry-points."pam.trace_adapters"]
my-runtime = "my_package:MyAdapter"
```

Trace 只保存提炼所需最小内容，不能无差别持久化私密上下文。

## 扩展 Embedding

实现 `EmbeddingProvider.name`、`dimensions`、`embed(text)` 并注入 `PAMService`。Provider 必须文档化是否下载模型、是否联网和向量稳定性；基础安装仍应使用 keyword 或本地 Hashing Provider。

## 协议变更

- Canonical Schema：更新 `schema.py`、中英文协议、兼容 Fixture。
- SQLite Schema：提升 Schema 版本、提供备份迁移和旧库 Fixture。
- AgentPack：提升独立格式版本、保留读取或提供迁移、安全/篡改 Fixture。
- 公共 API：只通过 `pam.__all__` 承诺稳定，遵循弃用政策。

## 文档

用户可见变更必须同步中文和英文；命令应与 `pam --help` 一致。新文档加入两个文档中心。
