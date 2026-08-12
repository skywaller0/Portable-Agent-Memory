# Operations

[中文](../OPERATIONS.md)

Runtime data defaults to `.pam/`. Run `pam config validate`, `doctor`, `stats`, and `audit` routinely. `doctor --repair` rebuilds FTS only. `pam migrate` creates a consistent SQLite backup before forward migration; database downgrade is not supported.

Generate publisher keys with `pam keygen`; keep private keys out of Git and logs. Sign exports with `--signing-key` and `--publisher`. Configure a separate trusted public key to establish publisher trust. Use `pack-migrate` for 1.0→1.1.

`scope-delete`, `retention`, and `gc` preview by default and apply with `--yes`. Exact-Scope deletion does not use recall inheritance; shared Evidence and live history links are protected. Logical deletion is not physical erasure. For recovery, stop all processes, preserve the damaged home, restore a verified DB backup, run `doctor`, and verify a narrow Scope before reconnecting clients.
