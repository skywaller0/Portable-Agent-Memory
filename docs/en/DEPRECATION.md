# Compatibility and deprecation policy

[中文](../DEPRECATION.md)

Documented CLI and names in `pam.__all__` receive at least one minor-version deprecation window. Canonical Schema, SQLite Schema, and AgentPack are versioned independently. PAM 1.0 reads AgentPack 1.0/1.1 and writes 1.1. SQLite only migrates forward with backup. Security fixes may reject previously accepted unsafe input, with impact and migration guidance. Service-tier work must not silently change local-first defaults.
