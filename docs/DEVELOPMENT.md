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
.\.venv\Scripts\python.exe -m pytest --cov=pam --cov-report=term-missing --cov-fail-under=80
.\.venv\Scripts\python.exe -m mypy src/pam
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m compileall -q src tests examples
.\.venv\Scripts\python.exe -m build --no-isolation
```

安全不变量（Scope、治理、签名、ZIP、删除）必须有失败路径测试。核心测试不能依赖网络、模型 API 或第三方 Agent SDK。

CI 与 GitHub Release 流程将覆盖率门槛固定为 80%。构建、测试和临时目录应使用仓库内的 `.tmp/`；不要让验证过程把数据库、缓存或虚拟环境写到仓库之外。

## 并发与分页约定

- 读取资产后再修改时，使用 `Store.save_asset_if_version()` 进行 compare-and-swap；版本不匹配必须让调用方重新读取，而不是静默覆盖并发更新。
- 需要遍历全部资产时，使用 `Store.list_assets(offset=...)` 分页，不能依赖一个很大的 `limit`。导出、编译和缓存重建尤其要覆盖超过单页大小的仓库。
- 需要同时归档旧资产和写入替代资产时，使用事务性的 `save_asset_revision()`，保证历史链不会出现半完成状态。

## 备份与编译输出

- `verify_backup()` 除 SQLite `integrity_check` 外，还要验证 PAM 必要表、历史链、Evidence 引用和 FTS 索引；只有 `valid=true` 的备份才允许恢复。
- 恢复前必须创建 `pre-restore` 保护备份；恢复后完整性检查失败时自动回滚，并保留可审计的恢复信息。
- `AssetCompiler.write_to()` 会用 `.pam-generated.json` 记录 PAM 管理的文件，重编译时只清理此前由 PAM 生成但已不再需要的文件，不触碰用户文件。AgentPack 内部编译应关闭该清单，避免把工作目录元数据打包进去。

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
