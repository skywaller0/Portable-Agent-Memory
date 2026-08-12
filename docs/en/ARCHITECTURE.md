# Architecture

[中文](../ARCHITECTURE.md)

Agents call transport-neutral handlers through MCP stdio or use the Python API. `PAMService` owns lifecycle, correctness, replay/risk gates, and hybrid retrieval. `Store` defines core persistence; `MaintenanceStore` and `DataGovernanceStore` are optional contracts. SQLite v2 supplies transactions, FTS5, audit, migration, retention, and exact-Scope deletion.

Keyword retrieval combines FTS/CJK fallback, metadata, Scope, validity, confidence, and recency. Optional local hybrid retrieval adds every visible candidate and fuses keyword scores with deterministic hashing-vector cosine similarity. This is fuzzy offline similarity, not model-level semantic understanding.

Adapters normalize LangGraph, OpenAI Agents, CrewAI, and JSON/JSONL without importing their SDKs. AgentPack/Ed25519 and compilers sit outside runtime execution. Evidence and recalled text remain untrusted data. MCP cannot govern lifecycle. A shell-capable agent must be isolated at the OS boundary.
