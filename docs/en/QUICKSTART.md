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
pam skill-replay <candidate_id> --passed 9 --total 10 --suite regression
pam promote <candidate_id>

pam export .\.pam\packs\project.agentpack
pam import .\.pam\packs\project.agentpack --dry-run
```

Install `.[mcp]` for MCP and `.[crypto]` for Ed25519 signing. Data defaults to `.pam/pam.db`; PAM does not install services or download models. Duplicate Memory is merged. A conflicting `conflict_key` creates a human-review candidate. Skill validation, replay, and risk gates never grant MCP governance authority.
