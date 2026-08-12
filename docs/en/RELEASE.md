# GitHub release guide

[中文](../RELEASE.md)

Before release, verify a clean intended worktree, synchronized package/tag/changelog versions, full tests, strict typing, lint, compilation, wheel build, and installation into a fresh repository-local environment. Exercise `pam init`, `doctor`, SQLite upgrade, AgentPack 1.0 migration, signed-pack trust, and MCP stdio. Review both language sets plus governance files.

Create a signed `v1.0.0` tag and attach release notes plus the wheel SHA-256. Never upload DBs, private packs, or keys. `release.yml` runs tests and builds wheel/sdist artifacts for GitHub; it deliberately contains no PyPI credentials or upload step.

The repository currently does **not** publish to PyPI. Adding PyPI publishing requires a separate reviewed pull request, TestPyPI verification, package-name and artifact review, and maintainer approval. Do not rewrite a bad tag or release—publish a corrective version.
