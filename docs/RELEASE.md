# GitHub 发布手册

[English](en/RELEASE.md)

## 发布前

1. 工作树只包含预期文件，不包含 `.pam/`、密钥、数据库和用户数据。
2. `pyproject.toml`、`pam.__version__`、Changelog 和标签版本一致。
3. 运行：

```powershell
$env:PYTHONPATH = "src"
python -m pytest
python -m mypy src/pam
python -m ruff check .
python -m compileall -q src tests examples
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

4. 在仓库内新虚拟环境从 wheel 隔离安装，运行 `pam init`、`doctor` 和 MCP stdio 测试。
5. 核对中英文 README、协议、兼容矩阵、安全和升级说明。
6. 核对 LICENSE、SECURITY、贡献指南、行为准则和 Issue/PR 模板。

## GitHub Release

- 创建签名 Git 标签 `v1.0.0`。
- Release Notes 使用 Changelog 的 1.0.0 内容，附 wheel SHA-256。
- 不上传数据库、AgentPack 私有数据或签名私钥。
- `release.yml` 在 `v*` 标签或人工触发时运行测试并构建 wheel/sdist，产物只保存为 GitHub Actions Artifact。

## PyPI

当前仓库**不会发布到 PyPI**。没有 PyPI Token、Trusted Publisher 或上传步骤；推送 `main` 或 `v1.0.0` 标签都只会运行检查与构建。

未来如需发布 PyPI，必须通过单独 Pull Request 增加发布工作流，并先完成 TestPyPI、包名确认、发行包内容检查和维护者审批。不要直接修改现有 GitHub Release Build 来隐式增加上传行为。

## 回滚

Git 标签和 Release 不应重写。错误发布应标记版本有问题并发布修复版本，不重用相同版本号。
