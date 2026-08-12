# Compatibility

[中文](../COMPATIBILITY.md)

| Layer | v1.x support |
|---|---|
| Python | CPython 3.11–3.13 |
| OS | Windows, Linux, macOS |
| SQLite | Bundled SQLite with FTS5 and JSON1 |
| MCP | Python SDK `>=1.2,<3`, CI matrix for 1.x/2.x stdio |
| Canonical Schema | 1.0 |
| SQLite Schema | 3; v1/v2→v3 backup migration |
| AgentPack | write 1.1; read 1.0/1.1; migrate 1.0 |
| Adapters | LangGraph, OpenAI Agents, CrewAI, JSON/JSONL via duck typing |
| Clients | Codex TOML, Claude Code command/JSON, Cursor/Generic JSON |
| Public API | names in `pam.__all__` |

Compatibility means tested protocol shape and fixtures; PAM does not install or certify third-party runtimes.
