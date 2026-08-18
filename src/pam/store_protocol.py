"""Storage contracts used by PAM services and portable extensions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from pam.models import Asset, AssetKind, AssetStatus, Evidence, Feedback, Scope, SearchResult


@dataclass(frozen=True, slots=True)
class StoreCapabilities:
    """Optional behavior a Store can advertise without backend guessing."""

    transactions: bool = False
    migrations: bool = False
    backups: bool = False
    audit: bool = False
    fts_repair: bool = False
    retention: bool = False
    scope_deletion: bool = False
    embedding_cache: bool = False


@runtime_checkable
class Store(Protocol):
    """Core structural contract required by PAM's service and MCP layer."""

    capabilities: StoreCapabilities

    def initialize(self) -> None: ...
    def save_evidence(self, evidence: Evidence) -> Evidence: ...
    def get_evidence(self, evidence_id: str) -> Evidence: ...
    def remember_memory_atomic(
        self, incoming: Asset, *, evidence: Evidence | None = None, actor: str = "user"
    ) -> Asset: ...
    def save_asset(self, asset: Asset, *, actor: str = "system") -> Asset: ...
    def save_asset_if_version(
        self,
        asset: Asset,
        *,
        expected_version: int,
        actor: str = "system",
    ) -> Asset: ...
    def save_asset_revision(
        self,
        previous: Asset,
        replacement: Asset,
        *,
        evidence: Evidence | None = None,
        actor: str = "system",
    ) -> Asset: ...
    def save_memory_revision(
        self,
        previous: Asset,
        replacement: Asset,
        *,
        evidence: Evidence | None = None,
        actor: str = "system",
    ) -> Asset: ...
    def import_bundle_atomic(
        self,
        assets: Sequence[Asset],
        evidence: Sequence[Evidence],
        *,
        on_conflict: str = "reject",
        actor: str = "agentpack-import",
    ) -> list[Asset]: ...
    def get_asset(self, asset_id: str) -> Asset: ...
    def list_assets(
        self,
        *,
        kinds: Sequence[AssetKind] | None = None,
        statuses: Sequence[AssetStatus] | None = None,
        scope: Scope | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]: ...
    def search(
        self,
        query: str,
        *,
        kinds: Sequence[AssetKind] | None = None,
        statuses: Sequence[AssetStatus] | None = (AssetStatus.ACTIVE,),
        scope: Scope | None = None,
        limit: int = 10,
        as_of: str | None = None,
        include_expired: bool = False,
        metadata: dict[str, Any] | None = None,
        explain: bool = False,
    ) -> list[SearchResult]: ...
    def save_feedback(self, feedback: Feedback) -> Feedback: ...
    def list_feedback(
        self, *, task_key: str | None = None, outcome: str | None = None, limit: int = 100
    ) -> list[Feedback]: ...
    def list_audit(
        self, *, action: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]: ...
    def record_audit(
        self,
        action: str,
        *,
        asset_id: str | None = None,
        actor: str = "system",
        details: dict[str, Any] | None = None,
    ) -> None: ...
    def stats(self) -> dict[str, Any]: ...
    def orphan_evidence(self) -> list[str]: ...
    def delete_orphan_evidence(self, *, actor: str = "gc") -> list[str]: ...
    def delete_asset(self, asset_id: str, *, actor: str = "system") -> None: ...


@runtime_checkable
class MaintenanceStore(Store, Protocol):
    """Optional backend maintenance contract."""

    def schema_version(self) -> int: ...
    def backup(self, *, label: str = "backup") -> Path: ...
    def migrate(self) -> dict[str, Any]: ...
    def rebuild_fts(self) -> int: ...
    def integrity_report(self) -> dict[str, Any]: ...
    def list_backups(self) -> list[dict[str, Any]]: ...
    def verify_backup(self, path: str | Path) -> dict[str, Any]: ...
    def restore_backup(self, path: str | Path, *, actor: str) -> dict[str, Any]: ...


@runtime_checkable
class EmbeddingCacheStore(Store, Protocol):
    """Optional persistent embedding cache contract."""

    def get_embedding(
        self, asset_id: str, provider: str, content_sha256: str
    ) -> tuple[float, ...] | None: ...
    def save_embedding(
        self,
        asset_id: str,
        provider: str,
        content_sha256: str,
        vector: Sequence[float],
    ) -> None: ...
    def clear_embeddings(
        self,
        *,
        provider: str | None = None,
        asset_ids: Sequence[str] | None = None,
    ) -> int: ...


@runtime_checkable
class DataGovernanceStore(Store, Protocol):
    """Optional destructive data-governance contract."""

    def scope_delete(self, scope: Scope, *, apply: bool, actor: str) -> dict[str, Any]: ...
    def retention(
        self,
        *,
        archived_before: str | None,
        rejected_before: str | None,
        feedback_before: str | None,
        audit_before: str | None,
        apply: bool,
        actor: str,
    ) -> dict[str, Any]: ...
