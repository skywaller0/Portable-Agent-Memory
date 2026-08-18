# Portable Agent Memory

> Your agents may change. Their memory should not disappear.

Portable Agent Memory (PAM) is a **local-first, MCP-first cognitive asset layer for AI agents**. It turns durable memory, roles, and validated workflows into searchable, governed, portable assets.

[![Version](https://img.shields.io/badge/version-1.1.1-5B5BD6?style=flat-square)](#)
[![Python](https://img.shields.io/badge/Python-3.11--3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-1.x%20%7C%202.x-6F42C1?style=flat-square)](docs/en/MCP.md)
[![Local First](https://img.shields.io/badge/local--first-yes-16A085?style=flat-square)](#why-pam)
[![License](https://img.shields.io/badge/license-Apache--2.0-D22128?style=flat-square)](LICENSE)

**[中文](README.md) · [Quick start](docs/en/QUICKSTART.md) · [Documentation](docs/en/README.md) · [MCP](docs/en/MCP.md) · [Security](docs/en/SECURITY.md)**

---

## PAM in one sentence

The project knowledge you build with Codex today can be reused by Claude Code, Cursor, LangGraph, OpenAI Agents, CrewAI, or your own runtime tomorrow—without copying chat history or stuffing everything into one enormous system prompt.

```text
Agent execution traces
        │
        ├── Durable facts and preferences ───▶ Memory
        ├── Responsibilities and constraints ─▶ Role
        └── Repeatedly successful workflows ─▶ Skill Candidate
                                                   │
                                      validate · replay · assess risk
                                                   │
                                             human approval
                                                   ▼
                                              Active Skill
                                                   │
                         ┌─────────────────────────┼─────────────────────┐
                         ▼                         ▼                     ▼
                       Codex                  Claude Code            LangGraph…
```

> PAM is not another agent framework and not another vector database. It sits between agents and storage to provide a stable protocol, governance, retrieval, and migration layer for durable cognitive assets.

## Why PAM?

Most agent “memory” is still trapped inside conversations, framework state, or vendor-specific formats:

- switching agents means rebuilding project context from scratch;
- prompts grow forever without provenance, versions, or validity;
- generated skills may preserve bad steps or prompt injection;
- exported JSON lacks history closure, integrity checks, and publisher identity;
- teams cannot answer where a memory came from, who approved it, or when it expires.

PAM turns those problems into explicit assets and boundaries:

| Common approach | PAM v1.1 |
|---|---|
| Memory buried in chat history | Canonical Memory + Evidence + Scope |
| Copy-pasted system prompts | Searchable, compilable, portable Role/Skill |
| Model silently overwrites facts | Conflict Candidate + human resolution + revision chain |
| Generated skills execute immediately | Candidate → validation → replay → risk review → approval |
| Coupled to one agent SDK | MCP + Python adapters + AgentPack |
| Plain JSON/ZIP export | SHA-256, history closure, quotas, optional Ed25519 signature |
| Cloud service required | SQLite + FTS5, no external service by default |

## Try it in 30 seconds

PAM supports Python 3.11–3.13. Keep the environment and data inside the repository:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\pam.exe init
```

Store durable project memory:

```powershell
pam remember "Every code change must include tests" --kind preference --project-id pam
pam recall "code change policy" --project-id pam --explain
```

Create and govern a reusable Skill:

```powershell
pam skill run-tests "Run tests, diagnose failures, and report verification" --project-id pam
pam review CANDIDATE_ID --html .\.pam\skill-review.html
pam replay-template .\replay.json
pam skill-replay CANDIDATE_ID --file .\replay.json
pam promote CANDIDATE_ID
```

Move reviewed assets to another agent environment:

```powershell
pam export .\.pam\packs\project.agentpack
pam import .\.pam\packs\project.agentpack --dry-run
```

The database defaults to `.pam/pam.db`; PAM does not select a global data directory.

## How it works

```mermaid
flowchart LR
    A["Agent Runtimes"]
    M["MCP stdio: Tools and Prompt"]
    P["PAM Service: Lifecycle, Scope, Governance"]
    R["Retrieval: FTS5, CJK, Local Hybrid"]
    G["Skill Governance: Diff, Validation, Replay, Risk"]
    S[("SQLite and FTS5 Local Store")]
    K["AgentPack 1.1: Integrity, Signature, Migration"]
    C["Compiler: Agent Skills, Prompt, SDK Context"]

    A --> M
    M --> A
    M --> P
    P --> M
    P --> R
    P --> G
    R --> S
    S --> R
    G --> S
    S --> G
    S --> K
    K --> S
    S --> C
    C --> A
```

Five design principles keep PAM useful and predictable:

1. **Assets are independent of runtimes** — one Memory/Role/Skill can serve many agents.
2. **Automatic distillation, human governance** — agents may propose candidates, never self-publish durable authority.
3. **Provenance first** — Evidence, version, time, and Scope are first-class fields.
4. **Secure defaults** — MCP has no Promote, Delete, Import, Export, or other Govern authority.
5. **Minimal install first** — no database server, model download, or API key required.

## What v1.1 includes

### Portable cognitive assets

- `Memory`: facts, preferences, events, procedures, and artifact references;
- `Role`: responsibilities, behavior, style, and collaboration constraints;
- `Skill`: validated, repeatable workflows;
- `Evidence`: provenance data with no instruction authority;
- `Feedback`: minimal task outcomes and traces for candidate distillation.

### Correct memory and explainable retrieval

- concurrent idempotency and Evidence merging;
- stable `conflict_key` slots with human resolution;
- reciprocal `supersedes` / `superseded_by` revision chains;
- five Scope dimensions: organization, user, project, agent, session;
- validity windows, point-in-time history, exact metadata filters;
- FTS5, multi-term, and CJK substring retrieval;
- optional dependency-free local hashing-embedding hybrid reranking with a persistent SQLite cache;
- content-hash invalidation plus full or Scope-targeted cache rebuilds;
- `--explain` output for matched fields, Scope visibility, and score components.

### Safe Skill evolution

```text
Feedback / Trace
       │
       ▼
Skill Candidate ──▶ Diff ──▶ Validator ──▶ Replay ──▶ Risk Review
                                                           │
                                               human approve / reject
                                                           │
                                                           ▼
                                                      Active Skill
```

- allowlisted validators with `shell=False`, timeout, and output limits;
- executable JSON Replay Suites with per-case assertions, timeouts, and detailed results;
- replay success thresholds and backward-compatible manual suite records;
- validation and replay results bound to the exact Skill SHA-256;
- deterministic English/Chinese prompt-injection review signals;
- high-risk or failed-gate promotion blocked by default;
- human overrides require an explicit reason and audit entry;
- read-only HTML review artifact, version history, and rollback candidates.

### Cross-agent integration

| Integration | Status | Purpose |
|---|---:|---|
| MCP stdio 1.x/2.x | ✅ | Universal tools and prompt access |
| Codex | ✅ | TOML MCP configuration output |
| Claude Code | ✅ | CLI/JSON MCP configuration output |
| Cursor | ✅ | MCP server JSON output |
| LangGraph adapter | ✅ | Inject state, ingest traces |
| OpenAI Agents adapter | ✅ | Extend instructions, ingest run items |
| CrewAI adapter | ✅ | Inject task context, ingest crew output |
| JSON/JSONL adapter | ✅ | Custom agent runtimes |

```powershell
python -m pip install -e ".[mcp]"
pam connect codex
pam connect claude-code
pam connect cursor
```

These commands print configuration; they never edit client files.

## MCP authority boundary

PAM exposes 10 MCP tools plus the `pam_context` prompt:

| Capability | MCP | CLI |
|---|---:|---:|
| Recall active Memory/Role/Skill | ✅ | ✅ |
| Exact-Scope Asset/Evidence/history reads | ✅ | ✅ |
| Remember or revise Memory | Configurable | ✅ |
| Record Feedback / ingest traces | Configurable | ✅ |
| Create or promote Role/Skill | ❌ | ✅ |
| Resolve conflicts, delete, pack, sign | ❌ | ✅ |

Agents can learn and report outcomes without silently granting themselves durable authority.

## AgentPack: more than a ZIP file

AgentPack 1.1 is PAM's portable exchange format:

```text
project.agentpack
├── manifest.json
├── checksums.json
├── signature.json          # optional Ed25519
├── memories/assets.jsonl
├── roles/assets.jsonl
├── skills/assets.jsonl
├── evidence/*.json
└── skills/*/SKILL.md
```

- complete Memory/Skill revision closure;
- SHA-256 payload integrity;
- ZIP path, file-count, size, and compression-ratio limits;
- optional Ed25519 publisher signature with a locally trusted public key;
- writes 1.1, reads 1.0/1.1, and migrates legacy packs;
- `import --dry-run` performs full validation without Store writes.

```powershell
python -m pip install -e ".[crypto]"
pam keygen --private .\.pam\keys\publisher.pem --public .\.pam\keys\publisher.pub.pem
pam export release.agentpack --signing-key .\.pam\keys\publisher.pem --publisher "My Project"
```

## Python API

```python
from pathlib import Path

from pam import AssetKind, PAMService, Scope

service = PAMService.at(Path(".pam"))
service.initialize()

scope = Scope(user_id="alice", project_id="pam")
service.remember("Project runtime is Python 3.13", scope=scope)

results = service.recall(
    "runtime",
    kinds=[AssetKind.MEMORY],
    scope=scope,
    explain=True,
)

for result in results:
    print(result.asset.content, result.score, result.explanation)
```

Names in `pam.__all__` form the stable v1.x public API. Stores, adapters, and embedding providers have explicit extension contracts.

## Keep everything local

```text
PAM/.pam/
├── config.json
├── pam.db
├── backups/
├── packs/
├── skills/
└── logs/
```

- `.pam/`, databases, private keys, and AgentPacks are ignored by Git;
- strict configuration prevents data paths from escaping `PAM_HOME` by default;
- schema upgrades create consistent SQLite backups first;
- `pam backup create|list|verify` and `pam restore --yes` provide a verified local recovery loop;
- Scope deletion, retention, and GC preview before `--yes` applies changes.

## Honest boundaries

PAM v1.1 is a complete local-first open-source baseline. It intentionally does not include the service tier:

- no PostgreSQL Store or multi-tenant IAM;
- no network MCP, TLS, or rate limiting;
- no field encryption or key rotation;
- hashing embeddings provide local fuzzy similarity, not LLM-level semantic understanding;
- prompt-injection scoring is a review signal, not a universal detector;
- application deletion cannot guarantee physical erasure from SQLite pages, WAL, SSDs, or backups.

Do not expose the local stdio server directly to a network, and do not store credentials, tokens, payment, medical, identity, or unauthorized secret data.

## Documentation map

| English | 中文 |
|---|---|
| [Documentation hub](docs/en/README.md) | [文档中心](docs/README.md) |
| [Quick start](docs/en/QUICKSTART.md) | [快速开始](docs/QUICKSTART.md) |
| [CLI reference](docs/en/CLI.md) | [CLI 参考](docs/CLI.md) |
| [Architecture](docs/en/ARCHITECTURE.md) | [架构](docs/ARCHITECTURE.md) |
| [Protocol](docs/en/PROTOCOL.md) | [数据协议](docs/PROTOCOL.md) |
| [MCP](docs/en/MCP.md) | [MCP 接口](docs/MCP.md) |
| [Security](docs/en/SECURITY.md) | [安全模型](docs/SECURITY.md) |
| [Operations](docs/en/OPERATIONS.md) | [运维手册](docs/OPERATIONS.md) |
| [Compatibility](docs/en/COMPATIBILITY.md) | [兼容矩阵](docs/COMPATIBILITY.md) |
| [Development](docs/en/DEVELOPMENT.md) | [开发指南](docs/DEVELOPMENT.md) |
| [Release](docs/en/RELEASE.md) | [发布手册](docs/RELEASE.md) |
| [Roadmap](docs/en/ROADMAP.md) | [路线图](docs/ROADMAP.md) |

## Project quality

- Python 3.11 / 3.12 / 3.13 CI;
- MCP SDK 1.x / 2.x stdio integration tests;
- pytest, strict mypy, ruff, and compileall;
- static SQLite v1→v3 and AgentPack 1.0→1.1 compatibility fixtures;
- negative security tests for Scope, authority, signatures, ZIPs, deletion, and Skill gates;
- Apache-2.0, Security Policy, Code of Conduct, and Issue/PR templates.

## If PAM is useful to you

If you believe durable agent memory and skills should be **portable, explainable, and governed—not locked into one framework**:

- give the project a ⭐ so more agent developers can discover it;
- share the runtimes and migration scenarios you need in Issues;
- contribute an adapter, Store, or offline embedding provider;
- test the protocol in a real project and tell us where the experience falls short.

Please read the [contribution guide](CONTRIBUTING_EN.md), [Code of Conduct](CODE_OF_CONDUCT.md), and [Security Policy](SECURITY_EN.md) first.

---

> **Build agents freely. Keep their memory portable.**

Licensed under the [Apache-2.0 License](LICENSE).
