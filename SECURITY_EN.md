# Security Policy

[中文](SECURITY.md)

## Supported versions

| Version | Security fixes |
|---|---|
| 1.x | Supported |
| 0.x | Unsupported; upgrade to 1.x |

Use GitHub's private Security Advisory reporting feature. If unavailable, contact the repository owner rather than opening an issue with full exploit details.

Include version/environment, minimal reproduction, expected/actual behavior, impact, and mitigations. Important classes include Scope leaks, unauthorized governance, AgentPack/signature bypass, unsafe extraction, deleted content remaining in default recall, MCP governance exposure, or untrusted Evidence receiving instruction authority.

Maintainers will acknowledge and coordinate remediation/disclosure as soon as practical. Keep details private until a fix is public. See [the full threat model](docs/en/SECURITY.md).
