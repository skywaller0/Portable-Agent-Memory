# Operations

[中文](../OPERATIONS.md)

Runtime data defaults to `.pam/`. Run `pam config validate`, `doctor`, `stats`, and `audit` routinely. `doctor --repair` rebuilds FTS only. `pam migrate` creates a consistent SQLite backup before forward migration; database downgrade is not supported.

Use `pam backup create`, `pam backup list`, and `pam backup verify PATH` for checkpoints. `pam restore PATH --yes` accepts only a valid DB inside `.pam/backups/`, creates a `pre-restore` protection backup, restores through SQLite's Backup API, runs full PAM integrity checks, and writes an audit record. Stop all PAM/MCP processes first.

Hybrid-retrieval embeddings live in `pam.db`. Content hashes invalidate stale vectors automatically. Run `pam embedding-rebuild [scope]` after changing provider settings or when an explicit refresh is useful.

Generate publisher keys with `pam keygen`; keep private keys out of Git and logs. Sign exports with `--signing-key` and `--publisher`. Configure a separate trusted public key to establish publisher trust. Use `pack-migrate` for 1.0→1.1.

`scope-delete`, `retention`, and `gc` preview by default and apply with `--yes`. Exact-Scope deletion does not use recall inheritance; shared Evidence and live history links are protected. Logical deletion is not physical erasure. For recovery, stop all processes, preserve the damaged home, verify and restore a DB backup with the CLI, run `doctor`, and verify a narrow Scope before reconnecting clients.
