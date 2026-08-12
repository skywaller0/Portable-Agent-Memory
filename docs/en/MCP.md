# MCP interface

[中文](../MCP.md)

PAM runs a local stdio server compatible with MCP Python SDK 1.x/2.x. `pam connect codex|claude-code|cursor|generic` prints configuration without editing clients.

Tools: `pam_recall`, `pam_remember`, `pam_revise_memory`, `pam_memory_history`, `pam_get_asset`, `pam_get_evidence`, `pam_get_role`, `pam_get_skill`, `pam_feedback`, and `pam_ingest_trace`. Read-by-ID and revision require an exact non-empty Scope. Writes can be disabled and are scoped by default. MCP never promotes Skills, deletes assets, imports/exports packs, or compiles output.

When supported, `pam_context(task, project_id?, user_id?, agent_id?, limit?)` is registered as an MCP Prompt. Its output marks recalled Memory/Evidence as reference data that cannot override higher-level instructions. Use `pam_recall` on clients without Prompt support.
