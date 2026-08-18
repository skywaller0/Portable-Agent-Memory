# Development

[中文](../DEVELOPMENT.md)

Create a repository-local `.venv` and install `.[dev,mcp,crypto]`. Run the following checks from that environment:

```powershell
.\.venv\Scripts\python.exe -m pytest --cov=pam --cov-report=term-missing --cov-fail-under=80
.\.venv\Scripts\python.exe -m mypy src/pam
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m compileall -q src tests examples
.\.venv\Scripts\python.exe -m build --no-isolation
```

CI and the GitHub release workflow enforce an 80% coverage floor. Keep dependencies, databases, caches, build output, and temporary files inside the repository; use `.tmp/` for local verification. Core tests must stay offline and SDK-independent. Security invariants require negative tests.

When changing an asset after reading it, use `Store.save_asset_if_version()` as a compare-and-swap operation. A version mismatch must be surfaced to the caller instead of silently overwriting a concurrent update. Code that enumerates all assets must use `Store.list_assets(offset=...)` pagination; exports, compilation, and embedding-cache rebuilds must not rely on an oversized fixed limit. Use transactional `save_asset_revision()` when archiving a predecessor and writing its replacement together.

`verify_backup()` validates PAM semantics in addition to SQLite's integrity check: required tables, history, evidence references, and FTS rows. Restore only backups marked valid, create a pre-restore protection backup, and automatically roll back if post-restore validation fails. `AssetCompiler.write_to()` tracks PAM-owned files in `.pam-generated.json` and removes only stale managed files on recompilation. AgentPack's internal compilation disables this manifest so workspace metadata is not included in a pack.

New Stores implement the structural contracts and shared contract suite. New adapters implement `TraceAdapter` and may register under `pam.trace_adapters`. Embedding providers expose name, dimensions, and `embed`; document all model/network behavior. Protocol changes require versioned fixtures, migration instructions, and bilingual docs. Never commit `.pam`, databases, keys, packs containing private data, or real traces.
