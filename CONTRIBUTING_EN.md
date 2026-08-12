# Contributing

[中文](CONTRIBUTING.md)

Thank you for contributing issues, docs, tests, adapters, providers, or fixes.

1. Discuss major protocol, Store, or security changes in an issue first.
2. Fork and create a focused branch from the default branch.
3. Create repository-local `.venv` and install `.[dev,mcp,crypto]`.
4. Add positive and negative tests for behavior changes; update both language sets.
5. Run pytest, strict mypy, ruff, compileall, and wheel build.
6. Explain problem, design, security impact, tests, and compatibility in the PR.

Core remains local-first and service-free. MCP must not gain governance authority. Do not auto-download models or commit `.pam`, keys, DBs, real memories, or private traces. Protocol changes require versions, migrations, and static fixtures.

By contributing, you confirm you may submit the work under Apache-2.0. Follow the Code of Conduct and Security Policy.
