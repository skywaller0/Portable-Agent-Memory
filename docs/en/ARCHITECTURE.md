# Architecture

[中文](../ARCHITECTURE.md)

Agents call transport-neutral handlers through MCP stdio or use the Python API. `PAMService` owns lifecycle, correctness, replay/risk gates, and hybrid retrieval. `Store` defines core persistence; maintenance, embedding-cache, and governance contracts are optional. SQLite v3 supplies transactions, FTS5, persistent embeddings, verified backup/restore, audit, migration, retention, and exact-Scope deletion.

Keyword retrieval combines FTS/CJK fallback, metadata, Scope, validity, confidence, and recency. Optional local hybrid retrieval adds every visible candidate and fuses keyword scores with deterministic hashing-vector cosine similarity. Vectors are cached by provider, dimensions, and content hash, so changed assets recompute automatically. This is fuzzy offline similarity, not model-level semantic understanding.

Adapters normalize LangGraph, OpenAI Agents, CrewAI, and JSON/JSONL without importing their SDKs. AgentPack/Ed25519 and compilers sit outside runtime execution. Evidence and recalled text remain untrusted data. MCP cannot govern lifecycle. A shell-capable agent must be isolated at the OS boundary.
