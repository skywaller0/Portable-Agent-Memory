# Release guide

[中文](../RELEASE.md)

Before release, verify a clean intended worktree, synchronized package/tag/changelog versions, full tests, strict typing, lint, compilation, wheel build, and installation into a fresh repository-local environment. Exercise `pam init`, `doctor`, SQLite upgrade, AgentPack 1.0 migration, signed-pack trust, and MCP stdio. Review both language sets plus governance files.

Create a signed `v1.0.0` tag and attach release notes plus wheel SHA-256. Never upload DBs, private packs, or keys. PyPI publishing uses GitHub OIDC Trusted Publishing through `publish.yml`; configure the PyPI project/environment before tagging. Do not overwrite a bad release—publish a corrective version.
