"""Canonical, runtime-neutral asset models.

The models intentionally use only the standard library so the PAM core can be
installed without an ORM, web framework, vector database, or model SDK.
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def normalize_text(value: str) -> str:
    """Return a stable representation for deduplication and comparison."""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class AssetKind(StrEnum):
    MEMORY = "memory"
    ROLE = "role"
    SKILL = "skill"


class AssetStatus(StrEnum):
    CANDIDATE = "candidate"
    ACTIVE = "active"
    ARCHIVED = "archived"
    REJECTED = "rejected"


class MemoryKind(StrEnum):
    SEMANTIC = "semantic"
    EPISODIC = "episodic"
    PROCEDURAL = "procedural"
    PREFERENCE = "preference"
    ARTIFACT = "artifact"


class Sensitivity(StrEnum):
    PUBLIC = "public"
    NORMAL = "normal"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


@dataclass(frozen=True, slots=True)
class Scope:
    """Isolation boundary for an asset.

    Empty fields are wildcards when querying. Stored assets should normally set
    at least one of user_id, project_id, organization_id, or agent_id.
    """

    organization_id: str | None = None
    user_id: str | None = None
    project_id: str | None = None
    agent_id: str | None = None
    session_id: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> Self:
        if not value:
            return cls()
        allowed = {key: value.get(key) for key in cls.__dataclass_fields__}
        return cls(**allowed)

    def key(self) -> str:
        return ":".join(
            str(item or "*")
            for item in (
                self.organization_id,
                self.user_id,
                self.project_id,
                self.agent_id,
                self.session_id,
            )
        )

    def is_empty(self) -> bool:
        return all(value is None for value in self.to_dict().values())

    def specificity(self) -> int:
        return sum(value is not None for value in self.to_dict().values())


@dataclass(frozen=True, slots=True)
class Evidence:
    id: str = field(default_factory=lambda: new_id("ev"))
    source_type: str = "manual"
    source_ref: str = ""
    excerpt: str = ""
    actor: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        return cls(**value)


@dataclass(frozen=True, slots=True)
class Asset:
    kind: AssetKind
    name: str
    content: str
    id: str = field(default_factory=lambda: new_id("asset"))
    status: AssetStatus = AssetStatus.CANDIDATE
    subtype: str | None = None
    description: str = ""
    scope: Scope = field(default_factory=Scope)
    confidence: float = 0.5
    sensitivity: Sensitivity = Sensitivity.NORMAL
    evidence_ids: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    version: int = 1
    valid_from: str = field(default_factory=utc_now)
    valid_until: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("asset name must not be empty")
        if not self.content.strip():
            raise ValueError("asset content must not be empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if self.version < 1:
            raise ValueError("version must be at least 1")

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["kind"] = self.kind.value
        value["status"] = self.status.value
        value["sensitivity"] = self.sensitivity.value
        value["evidence_ids"] = list(self.evidence_ids)
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        data = dict(value)
        data["kind"] = AssetKind(data["kind"])
        data["status"] = AssetStatus(data.get("status", AssetStatus.CANDIDATE))
        data["sensitivity"] = Sensitivity(data.get("sensitivity", Sensitivity.NORMAL))
        data["scope"] = Scope.from_dict(data.get("scope"))
        data["evidence_ids"] = tuple(data.get("evidence_ids", ()))
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)


@dataclass(frozen=True, slots=True)
class Feedback:
    run_id: str
    outcome: str
    task_key: str
    score: float | None = None
    notes: str = ""
    scope: Scope = field(default_factory=Scope)
    id: str = field(default_factory=lambda: new_id("fb"))
    trace: tuple[dict[str, Any], ...] = ()
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.outcome not in {"success", "failure", "partial"}:
            raise ValueError("outcome must be success, failure, or partial")
        if self.score is not None and not 0.0 <= self.score <= 1.0:
            raise ValueError("score must be between 0 and 1")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["trace"] = list(self.trace)
        return data

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        data = dict(value)
        data["scope"] = Scope.from_dict(data.get("scope"))
        data["trace"] = tuple(data.get("trace", ()))
        return cls(**data)


@dataclass(frozen=True, slots=True)
class SearchResult:
    asset: Asset
    score: float
    matched_by: str
    explanation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        value = {
            "asset": self.asset.to_dict(),
            "score": self.score,
            "matched_by": self.matched_by,
        }
        if self.explanation is not None:
            value["explanation"] = self.explanation
        return value
