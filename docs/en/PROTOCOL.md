# Data protocol

[中文](../PROTOCOL.md)

Canonical Asset Schema 1.0 is published at [`schemas/asset-1.0.json`](../../schemas/asset-1.0.json) and exposed as `pam.CANONICAL_ASSET_SCHEMA`. Memory, Role, and Skill share IDs, kind, subtype, name, description, content, status, five-level Scope, confidence, sensitivity, Evidence IDs, metadata, version, validity, and timestamps. Enum values are closed. AgentPack 1.1 rejects unknown top-level fields; extensions belong in metadata.

Memory duplicates merge in an exact Scope/subtype slot. Conflicting stable fact keys create candidates. Revisions use reciprocal `supersedes` and `superseded_by` links. Evidence is provenance data without instruction authority; Feedback stores minimal task outcome traces.

AgentPack 1.1 contains `manifest.json`, `checksums.json`, optional `signature.json`, plural asset JSONL directories, Evidence JSON, and compiled skills. SHA-256 protects payload integrity. Optional Ed25519 signatures bind checksums to a publisher claim; trust requires a separately configured public key. PAM writes 1.1, reads 1.0/1.1, and migrates 1.0 with `pam pack-migrate`.

Package, Canonical Schema, SQLite Schema, and AgentPack versions are independent. PAM 1.1.1 uses Canonical 1.0, SQLite 3, and AgentPack 1.1. SQLite v3 adds a rebuildable embedding cache without changing Canonical Assets.
