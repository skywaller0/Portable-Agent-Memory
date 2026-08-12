# Security model

[中文](../SECURITY.md)

PAM v1.1 is a mature local-first baseline, not an enterprise multi-tenant certification. Scope isolation, lifecycle state, content-hash-bound Skill validation/replay, audited overrides, ZIP quotas, reference validation, and publisher trust separation are tested invariants.

Prompt-injection scoring is a deterministic review signal and may have false positives or negatives. Governance state, human review, isolation, and least privilege remain the primary controls. A valid pack signature is not trusted unless it verifies against a locally configured publisher key.

SQLite has no field encryption; sensitivity is only a label. Do not store credentials or regulated/unauthorized secrets. Logical deletion cannot guarantee physical erasure. MCP is local stdio with no authentication/TLS/rate limiting and must not be exposed directly to a network. Service-tier IAM, network transport, TLS, and encryption remain outside the local-first core.
