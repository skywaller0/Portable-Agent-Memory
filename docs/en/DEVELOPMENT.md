# Development

[中文](../DEVELOPMENT.md)

Create repository-local `.venv` and install `.[dev,mcp,crypto]`. Run pytest, strict mypy, ruff, compileall, and a no-dependency wheel build. Core tests must stay offline and SDK-independent. Security invariants require negative tests.

New Stores implement the structural contracts and shared contract suite. New adapters implement `TraceAdapter` and may register under `pam.trace_adapters`. Embedding providers expose name, dimensions, and `embed`; document all model/network behavior. Protocol changes require versioned fixtures, migration instructions, and bilingual docs. Never commit `.pam`, databases, keys, packs containing private data, or real traces.
