"""Strict filesystem, policy, and runtime configuration."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Self, get_type_hints

from pam.errors import ConfigValidationError

PROJECT_NAME = "portable-agent-memory"


def _find_repository_root(start: Path) -> Path | None:
    start = start.resolve()
    for candidate in (start, *start.parents):
        pyproject = candidate / "pyproject.toml"
        if pyproject.is_file():
            try:
                if f'name = "{PROJECT_NAME}"' in pyproject.read_text(encoding="utf-8"):
                    return candidate
            except OSError:
                pass
    return None


def default_home() -> Path:
    configured = os.environ.get("PAM_HOME")
    if configured:
        return Path(configured).expanduser().resolve()
    repository = _find_repository_root(Path.cwd())
    if repository is None:
        repository = _find_repository_root(Path(__file__).resolve().parent)
    return (repository or Path.cwd().resolve()) / ".pam"


@dataclass(slots=True)
class PAMConfig:
    home: Path
    database_path: Path
    packs_path: Path
    skills_path: Path
    logs_path: Path
    project_path: Path
    allow_mcp_writes: bool = True
    require_mcp_write_scope: bool = True
    require_promotion_approval: bool = True
    require_skill_validation: bool = False
    require_skill_replay: bool = False
    restrict_paths_to_home: bool = True
    restrict_validation_to_project: bool = True
    skill_success_threshold: int = 3
    skill_replay_success_threshold: float = 0.8
    prompt_injection_block_threshold: float = 0.7
    retrieval_mode: str = "keyword"
    embedding_dimensions: int = 384
    hybrid_keyword_weight: float = 0.7
    hybrid_embedding_weight: float = 0.3
    validation_timeout_seconds: int = 120
    validation_output_limit: int = 8000
    validator_commands: dict[str, list[str]] = field(default_factory=dict)
    agentpack_trusted_public_key: str = ""
    agentpack_require_signature: bool = False
    agentpack_max_files: int = 5000
    agentpack_max_file_size: int = 10 * 1024 * 1024
    agentpack_max_total_size: int = 50 * 1024 * 1024
    agentpack_max_compression_ratio: float = 200.0
    retention_archived_days: int = 0
    retention_rejected_days: int = 90
    retention_feedback_days: int = 0
    retention_audit_days: int = 0
    retention_backup_days: int = 30

    @classmethod
    def defaults(cls, home: Path | None = None) -> Self:
        root = (home or default_home()).expanduser().resolve()
        repository = _find_repository_root(root) or _find_repository_root(root.parent)
        return cls(
            home=root,
            database_path=root / "pam.db",
            packs_path=root / "packs",
            skills_path=root / "skills",
            logs_path=root / "logs",
            project_path=repository or root.parent,
        )

    @classmethod
    def load(cls, home: Path | None = None) -> Self:
        config = cls.defaults(home)
        path = config.home / "config.json"
        if not path.exists():
            config.validate()
            return config
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ConfigValidationError(f"cannot read config: {error}") from error
        if not isinstance(value, dict):
            raise ConfigValidationError("config root must be a JSON object")
        known = {item.name for item in fields(cls)} - {"home"}
        unknown = sorted(set(value) - known)
        if unknown:
            raise ConfigValidationError(f"unknown config fields: {', '.join(unknown)}")
        raw: dict[str, Any] = dict(value)
        for key in ("database_path", "packs_path", "skills_path", "logs_path", "project_path"):
            if key in raw:
                if not isinstance(raw[key], str):
                    raise ConfigValidationError(f"{key} must be a string path")
                item = Path(raw[key]).expanduser()
                raw[key] = (
                    (config.home / item).resolve()
                    if not item.is_absolute()
                    else item.resolve()
                )
        raw["home"] = config.home
        merged = {**asdict(config), **raw}
        result = cls(**merged)
        result.validate()
        return result

    def validate(self) -> None:
        hints = get_type_hints(type(self))
        bool_fields = [name for name, hint in hints.items() if hint is bool]
        int_fields = [name for name, hint in hints.items() if hint is int]
        for name in bool_fields:
            if type(getattr(self, name)) is not bool:
                raise ConfigValidationError(f"{name} must be a boolean")
        for name in int_fields:
            if type(getattr(self, name)) is not int:
                raise ConfigValidationError(f"{name} must be an integer")
        if self.skill_success_threshold < 2:
            raise ConfigValidationError("skill_success_threshold must be at least 2")
        for name in (
            "skill_replay_success_threshold",
            "prompt_injection_block_threshold",
            "hybrid_keyword_weight",
            "hybrid_embedding_weight",
        ):
            value = getattr(self, name)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not 0 <= value <= 1
            ):
                raise ConfigValidationError(f"{name} must be a number between 0 and 1")
        if self.retrieval_mode not in {"keyword", "hybrid"}:
            raise ConfigValidationError("retrieval_mode must be keyword or hybrid")
        if self.embedding_dimensions < 64:
            raise ConfigValidationError("embedding_dimensions must be at least 64")
        if self.hybrid_keyword_weight + self.hybrid_embedding_weight <= 0:
            raise ConfigValidationError("hybrid retrieval weights must have a positive sum")
        for name in (
            "validation_timeout_seconds", "validation_output_limit", "agentpack_max_files",
            "agentpack_max_file_size", "agentpack_max_total_size",
        ):
            if getattr(self, name) <= 0:
                raise ConfigValidationError(f"{name} must be positive")
        if not isinstance(self.agentpack_max_compression_ratio, (int, float)) or isinstance(
            self.agentpack_max_compression_ratio, bool
        ) or self.agentpack_max_compression_ratio <= 1:
            raise ConfigValidationError("agentpack_max_compression_ratio must be greater than 1")
        for name in (
            "retention_archived_days", "retention_rejected_days", "retention_feedback_days",
            "retention_audit_days", "retention_backup_days",
        ):
            if getattr(self, name) < 0:
                raise ConfigValidationError(f"{name} must be non-negative")
        if not isinstance(self.validator_commands, dict):
            raise ConfigValidationError("validator_commands must be an object")
        for name, command in self.validator_commands.items():
            if not isinstance(name, str) or not name.strip() or not isinstance(command, list):
                raise ConfigValidationError("each validator must have a name and argument list")
            if not command or not all(isinstance(item, str) and item for item in command):
                raise ConfigValidationError(f"validator {name!r} must contain non-empty strings")
        if not isinstance(self.agentpack_trusted_public_key, str):
            raise ConfigValidationError("agentpack_trusted_public_key must be a string path")
        if self.agentpack_require_signature and not self.agentpack_trusted_public_key:
            raise ConfigValidationError(
                "agentpack_require_signature requires agentpack_trusted_public_key"
            )
        if self.restrict_paths_to_home:
            for name in ("database_path", "packs_path", "skills_path", "logs_path"):
                if not _is_within(getattr(self, name), self.home):
                    raise ConfigValidationError(f"{name} must stay inside PAM home")

    def initialize(self) -> None:
        self.validate()
        for path in (self.home, self.packs_path, self.skills_path, self.logs_path):
            path.mkdir(parents=True, exist_ok=True)
        self.save()

    def save(self) -> None:
        self.validate()
        self.home.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("home", None)
        for key, value in tuple(data.items()):
            if isinstance(value, Path):
                try:
                    data[key] = str(value.relative_to(self.home))
                except ValueError:
                    data[key] = str(value)
        (self.home / "config.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def secure_template(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("home", None)
        data["require_skill_validation"] = True
        data["validator_commands"] = {
            "pytest": [
                str(Path(sys.executable).resolve()),
                "-m",
                "pytest",
                "-q",
            ]
        }
        for key, value in tuple(data.items()):
            if isinstance(value, Path):
                try:
                    data[key] = str(value.relative_to(self.home))
                except ValueError:
                    data[key] = str(value)
        return data


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
