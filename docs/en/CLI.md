# CLI reference

[中文](../CLI.md)

Use `pam [--home PATH] COMMAND`; `--home` must precede the command. The default `PAM_HOME` is the repository-local `.pam/` directory. Scope flags cover organization, user, project, agent, and session IDs.

## Setup and configuration

```powershell
pam init
pam config validate
pam config template
pam config show
pam config get retrieval_mode
pam config set retrieval_mode hybrid
pam doctor [--repair]
pam migrate
```

`config set` parses JSON values first and falls back to a plain string. `home` is readable but immutable. Path settings cannot escape `PAM_HOME` by default. `doctor --repair` only rebuilds FTS.

## Memory and retrieval

Use `remember`, `recall`, `revise`, `history`, `resolve-conflict`, and `evidence`. Identical Memory in one Scope is merged idempotently; conflicting values for one `conflict_key` become review candidates. Enable hybrid retrieval with `pam config set retrieval_mode hybrid`; vectors are cached in local SQLite.

```powershell
pam embedding-rebuild [--include-history] [scope]
```

A scoped rebuild replaces only matching vectors and preserves other Scope caches.

## Role, Skill, and review

```text
pam role NAME INSTRUCTIONS [scope]
pam skill NAME INSTRUCTIONS [scope]
pam skill-revise ACTIVE_ID INSTRUCTIONS [--reason TEXT]
pam skill-diff CANDIDATE_ID
pam skill-history ASSET_ID
pam skill-rollback ACTIVE_ID HISTORICAL_ID [--reason TEXT]
pam skill-validate CANDIDATE_ID --validator NAME
pam replay-template PATH
pam skill-replay CANDIDATE_ID --file SUITE.json
pam skill-replay CANDIDATE_ID --passed N --total N --suite NAME
pam review CANDIDATE_ID [--html PATH]
pam promote ASSET_ID [--validation-override --reason TEXT]
pam reject ASSET_ID
pam archive ASSET_ID
```

Replay Suite 1.0 uses command argument arrays and supports expected exit codes, stdout/stderr substring assertions, and per-case timeouts. Execution and suite paths stay inside `project_path`. Detailed results, suite SHA-256, and Skill content SHA-256 are stored in asset metadata, with Evidence and audit summaries. Manual passed/total recording remains compatible. `review --html` is read-only, and any gate override requires an explicit reason.

## Feedback, packs, and integration

- Feedback: `feedback`, `ingest-trace`, `distill`.
- Packs: `export`, `import [--dry-run]`, `pack-migrate`, `keygen`.
- Integration: `compile`, `connect`.

Signing requires `.[crypto]`. Dry-run import performs complete parsing, integrity, safety, and signature validation without writing the Store. Compilation includes Active Assets only; `connect` prints client configuration without modifying files.

## Backup and recovery

```powershell
pam backup create [--label NAME]
pam backup list
pam backup verify .\.pam\backups\BACKUP.db
pam restore .\.pam\backups\BACKUP.db --yes [--actor NAME]
```

Backups must stay in `.pam/backups/`. Verification reports SQLite integrity, schema version, size, and SHA-256. Restore creates a `pre-restore` protection backup, runs full PAM integrity checks, and writes an audit record. Stop other PAM/MCP processes before restoring.

## Maintenance and governance

Use `list`, `show`, `forget --yes`, `conflicts`, `audit`, `stats`, `gc`, `scope-delete`, `retention`, and `batch-remember`. Bulk destructive operations preview by default and require `--yes`; exact-Scope deletion rejects an empty Scope. Compilation maintains a `.pam-generated.json` manifest and removes only files previously managed by PAM. See `pam COMMAND --help` and the [Chinese reference](../CLI.md) for complete argument syntax.
