# CLI reference

[中文](../CLI.md)

Use `pam [--home PATH] COMMAND`; `--home` precedes the command. Scope flags are organization, user, project, agent, and session IDs.

- Setup: `init`, `config validate|template`, `doctor [--repair]`, `migrate`.
- Memory: `remember`, `recall`, `revise`, `history`, `resolve-conflict`, `evidence`.
- Skills: `skill`, `skill-revise`, `skill-diff`, `skill-history`, `skill-rollback`, `skill-validate`, `skill-replay`, `review`, `promote`, `reject`, `archive`.
- Feedback: `feedback`, `ingest-trace`, `distill`.
- Packs: `export`, `import [--dry-run]`, `pack-migrate`, `keygen`.
- Governance: `list`, `show`, `forget --yes`, `conflicts`, `audit`, `stats`, `gc`, `scope-delete`, `retention`, `batch-remember`.
- Integration: `compile`, `connect`.

`review --html` is read-only. Validators are selected by allowlisted name. Replay uses passed/total and suite. Any validation/risk/replay override requires `--validation-override --reason TEXT`. Bulk destructive operations default to preview and require `--yes`. See `pam COMMAND --help` and the complete [Chinese reference](../CLI.md) for argument-level syntax.
