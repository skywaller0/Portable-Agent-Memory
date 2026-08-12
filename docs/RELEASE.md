# 发布手册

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
- 发布工作流只在 `v*` 标签触发，并验证标签等于包版本。

## PyPI

仓库使用 GitHub OIDC Trusted Publishing，不保存长期 PyPI Token。首次发布前，维护者需要在 PyPI 项目中绑定仓库、工作流 `publish.yml` 和 `pypi` Environment。发布不是本地测试的一部分。

## 回滚

PyPI 版本不可覆盖。错误发布应撤销 GitHub Release、标记版本有问题并发布修复版本，不重用相同版本号。
