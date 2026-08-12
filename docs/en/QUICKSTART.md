# Quick start

[中文](../QUICKSTART.md)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\pam.exe init
.\.venv\Scripts\pam.exe doctor

pam remember "Project uses Python 3.12" --project-id pam --conflict-key runtime
pam recall "runtime" --project-id pam --explain

pam skill test-workflow "Run tests and explain failures" --project-id pam
pam review <candidate_id> --html .\.pam\review.html
pam replay-template .\replay.json
# Edit replay.json for the project, then execute it
pam skill-replay <candidate_id> --file .\replay.json
pam promote <candidate_id>

pam config set retrieval_mode hybrid
pam embedding-rebuild --project-id pam

pam export .\.pam\packs\project.agentpack
pam import .\.pam\packs\project.agentpack --dry-run
pam backup create --label before-change
```

Install `.[mcp]` for MCP and `.[crypto]` for Ed25519 signing. Data and the persistent embedding cache default to `.pam/pam.db`; PAM does not install services or download models. Duplicate Memory is merged. A conflicting `conflict_key` creates a human-review candidate. Skill validation, replay, and risk gates never grant MCP governance authority.
