"""SQLite-backed repository with FTS5 retrieval and explicit transactions."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pam.errors import AssetNotFoundError, InvalidTransitionError
from pam.models import (
    Asset,
    AssetKind,
    AssetStatus,
    Evidence,
    Feedback,
    Scope,
    SearchResult,
    Sensitivity,
    normalize_text,
    utc_now,
)
from pam.store_protocol import StoreCapabilities

SCHEMA_VERSION = 3


class SQLiteStore:
    capabilities = StoreCapabilities(
        transactions=True,
        migrations=True,
        backups=True,
        audit=True,
        fts_repair=True,
        retention=True,
        scope_deletion=True,
        embedding_cache=True,
    )

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_meta (
                    version INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS assets (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    subtype TEXT,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    content TEXT NOT NULL,
                    status TEXT NOT NULL,
                    scope_json TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    sensitivity TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    valid_from TEXT NOT NULL,
                    valid_until TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_assets_kind_status
                    ON assets(kind, status);
                CREATE INDEX IF NOT EXISTS idx_assets_scope
                    ON assets(scope_key);

                CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5(
                    asset_id UNINDEXED,
                    name,
                    description,
                    content,
                    tokenize='unicode61'
                );

                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY,
                    source_type TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    excerpt TEXT NOT NULL,
                    actor TEXT,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    task_key TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    score REAL,
                    notes TEXT NOT NULL,
                    scope_json TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    trace_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_feedback_task_outcome
                    ON feedback(task_key, outcome);

                CREATE TABLE IF NOT EXISTS audit_log (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    asset_id TEXT,
                    actor TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            row = connection.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
            if row is None:
                connection.execute("INSERT INTO schema_meta(version) VALUES (?)", (SCHEMA_VERSION,))
                self._apply_schema_v2(connection)
                self._apply_schema_v3(connection)
            elif row[0] > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema {row[0]} is newer than supported {SCHEMA_VERSION}"
                )
        if self.schema_version() < SCHEMA_VERSION:
            self.migrate()

    def schema_version(self) -> int:
        if not self.path.exists():
            return 0
        with self.connect() as connection:
            row = connection.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
        return int(row[0]) if row is not None else 0

    def backup(self, *, label: str = "backup") -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", label):
            raise ValueError("backup label must contain only letters, digits, '.', '_' or '-'")
        backup_dir = self.path.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        destination = backup_dir / f"{self.path.stem}-{label}-{stamp}.db"
        source = sqlite3.connect(self.path, timeout=10.0)
        try:
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        return destination

    def list_backups(self) -> list[dict[str, Any]]:
        backup_dir = self.path.parent / "backups"
        if not backup_dir.exists():
            return []
        results: list[dict[str, Any]] = []
        for path in sorted(backup_dir.glob("*.db"), reverse=True):
            report = self.verify_backup(path)
            results.append(report)
        return results

    def verify_backup(self, path: str | Path) -> dict[str, Any]:
        source = Path(path).expanduser().resolve()
        backup_dir = (self.path.parent / "backups").resolve()
        try:
            source.relative_to(backup_dir)
        except ValueError as error:
            raise ValueError("backup must be inside PAM's backups directory") from error
        if not source.is_file():
            raise FileNotFoundError(f"backup not found: {source}")
        connection: sqlite3.Connection | None = None
        missing_tables: list[str] = []
        try:
            connection = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            row = connection.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
            schema_version = int(row[0]) if row else 0
            tables = {
                str(item[0])
                for item in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'virtual table')"
                ).fetchall()
            }
            missing_tables = sorted(
                {"schema_meta", "assets", "assets_fts", "evidence", "feedback", "audit_log"}
                - tables
            )
        except sqlite3.DatabaseError as error:
            integrity = f"database error: {error}"
            schema_version = 0
        finally:
            if connection is not None:
                connection.close()
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        pam_integrity: dict[str, Any] = {}
        if integrity == "ok" and 0 < schema_version <= SCHEMA_VERSION and not missing_tables:
            try:
                pam_integrity = self._verify_pam_backup(source)
            except (OSError, sqlite3.DatabaseError, RuntimeError, ValueError) as error:
                pam_integrity = {"ok": False, "error": str(error)}
        return {
            "path": str(source),
            "name": source.name,
            "bytes": source.stat().st_size,
            "sha256": digest,
            "schema_version": schema_version,
            "integrity_check": integrity,
            "missing_tables": missing_tables,
            "pam_integrity": pam_integrity,
            "valid": (
                integrity == "ok"
                and 0 < schema_version <= SCHEMA_VERSION
                and not missing_tables
                and pam_integrity.get("ok") is True
            ),
            "modified_at": datetime.fromtimestamp(source.stat().st_mtime, UTC).isoformat(),
        }

    def restore_backup(self, path: str | Path, *, actor: str) -> dict[str, Any]:
        report = self.verify_backup(path)
        if not report["valid"]:
            raise ValueError(
                "backup validation failed: "
                f"{report['integrity_check']}; {report.get('pam_integrity', {})}"
            )
        protection = self.backup(label="pre-restore") if self.path.exists() else None
        try:
            self._restore_database(Path(str(report["path"])))
            self.initialize()
            restored_integrity = self.integrity_report()
            if not restored_integrity["ok"]:
                raise RuntimeError("restored database failed PAM integrity checks")
            self.record_audit(
                "restore",
                actor=actor,
                details={
                    "source": report["name"],
                    "source_sha256": report["sha256"],
                    "pre_restore_backup": str(protection) if protection else None,
                },
            )
        except Exception:
            if protection is not None:
                try:
                    self._restore_database(protection)
                    self.initialize()
                    if not self.integrity_report()["ok"]:
                        raise RuntimeError("pre-restore protection backup is not valid")
                except Exception as rollback_error:
                    raise RuntimeError(
                        "restore failed and automatic rollback also failed"
                    ) from rollback_error
            raise
        return {
            "restored": str(report["path"]),
            "source_sha256": report["sha256"],
            "pre_restore_backup": str(protection) if protection else None,
            "schema_version": self.schema_version(),
            "integrity": restored_integrity,
        }

    def _verify_pam_backup(self, source: Path) -> dict[str, Any]:
        temporary_root = self.path.parent / ".tmp"
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="pam-verify-", dir=temporary_root) as temporary:
            candidate_path = Path(temporary) / "pam.db"
            self._copy_database(source, candidate_path)
            candidate = SQLiteStore(candidate_path)
            candidate.initialize()
            report = candidate.integrity_report()
            report["database"] = str(source)
            return report

    def _restore_database(self, source: Path) -> None:
        self._copy_database(source, self.path)

    @staticmethod
    def _copy_database(source_path: Path, target_path: Path) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
        try:
            target = sqlite3.connect(str(target_path))
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

    def migrate(self) -> dict[str, Any]:
        current = self.schema_version()
        if current == 0:
            self.initialize()
            return {"from": 0, "to": SCHEMA_VERSION, "backup": None, "migrated": True}
        if current > SCHEMA_VERSION:
            raise RuntimeError(
                f"database schema {current} is newer than supported {SCHEMA_VERSION}"
            )
        if current == SCHEMA_VERSION:
            return {"from": current, "to": current, "backup": None, "migrated": False}
        backup = self.backup(label=f"schema-v{current}")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if current < 2:
                self._apply_schema_v2(connection)
                current = 2
            if current < 3:
                self._apply_schema_v3(connection)
                current = 3
            connection.execute("UPDATE schema_meta SET version = ?", (current,))
        self.rebuild_fts()
        return {
            "from": self._backup_schema_version(backup),
            "to": current,
            "backup": str(backup),
            "migrated": True,
        }

    @staticmethod
    def _backup_schema_version(path: Path) -> int:
        connection = sqlite3.connect(path)
        try:
            row = connection.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
            return int(row[0]) if row else 0
        finally:
            connection.close()

    @staticmethod
    def _apply_schema_v2(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_assets_updated_at ON assets(updated_at);
            CREATE INDEX IF NOT EXISTS idx_feedback_scope_created
                ON feedback(scope_key, created_at);
            CREATE INDEX IF NOT EXISTS idx_audit_action_created
                ON audit_log(action, created_at);
            """
        )

    @staticmethod
    def _apply_schema_v3(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS embeddings (
                asset_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                dimensions INTEGER NOT NULL,
                vector_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(asset_id, provider)
            );
            CREATE INDEX IF NOT EXISTS idx_embeddings_provider
                ON embeddings(provider);
            """
        )

    def rebuild_fts(self) -> int:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM assets_fts")
            connection.execute(
                """INSERT INTO assets_fts(asset_id, name, description, content)
                   SELECT id, name, description, content FROM assets
                   WHERE status NOT IN (?, ?)""",
                (AssetStatus.ARCHIVED.value, AssetStatus.REJECTED.value),
            )
            row = connection.execute("SELECT COUNT(*) FROM assets_fts").fetchone()
        return int(row[0])

    def integrity_report(self) -> dict[str, Any]:
        with self.connect() as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            asset_rows = connection.execute("SELECT * FROM assets").fetchall()
            evidence_rows = connection.execute("SELECT id FROM evidence").fetchall()
            fts_rows = connection.execute("SELECT asset_id FROM assets_fts").fetchall()
        assets = [self._row_to_asset(row) for row in asset_rows]
        assets_by_id = {asset.id: asset for asset in assets}
        asset_ids = {asset.id for asset in assets}
        fts_ids = [str(row["asset_id"]) for row in fts_rows]
        fts_id_set = set(fts_ids)
        expected_fts_ids = {
            asset.id
            for asset in assets
            if asset.status not in {AssetStatus.ARCHIVED, AssetStatus.REJECTED}
        }
        duplicate_fts_ids = sorted(
            asset_id for asset_id, count in Counter(fts_ids).items() if count > 1
        )
        missing_fts_ids = sorted(expected_fts_ids - fts_id_set)
        unexpected_fts_ids = sorted(fts_id_set - expected_fts_ids)
        used_evidence = {item for asset in assets for item in asset.evidence_ids}
        evidence_ids = {str(row["id"]) for row in evidence_rows}
        broken_history: list[str] = []
        for asset in assets:
            for field in ("supersedes", "superseded_by"):
                linked = asset.metadata.get(field)
                if isinstance(linked, str) and linked not in asset_ids:
                    broken_history.append(f"{asset.id}.{field}={linked}")
                    continue
                if not isinstance(linked, str):
                    continue
                target = assets_by_id[linked]
                reciprocal = "superseded_by" if field == "supersedes" else "supersedes"
                if target.metadata.get(reciprocal) != asset.id:
                    broken_history.append(
                        f"{asset.id}.{field}={linked} is not reciprocal"
                    )
                if target.scope.key() != asset.scope.key() or target.kind is not asset.kind:
                    broken_history.append(
                        f"{asset.id}.{field}={linked} crosses kind or scope"
                    )
        for asset in assets:
            seen: set[str] = set()
            current = asset
            while isinstance(current.metadata.get("supersedes"), str):
                if current.id in seen:
                    broken_history.append(f"history cycle at {current.id}")
                    break
                seen.add(current.id)
                linked = str(current.metadata["supersedes"])
                if linked not in assets_by_id:
                    break
                current = assets_by_id[linked]
        return {
            "ok": (
                integrity == "ok"
                and not missing_fts_ids
                and not unexpected_fts_ids
                and not duplicate_fts_ids
                and not broken_history
                and not (used_evidence - evidence_ids)
            ),
            "schema_version": self.schema_version(),
            "integrity_check": integrity,
            "asset_count": len(assets),
            "fts_count": len(fts_ids),
            "expected_fts_count": len(expected_fts_ids),
            "missing_fts_ids": missing_fts_ids,
            "unexpected_fts_ids": unexpected_fts_ids,
            "duplicate_fts_ids": duplicate_fts_ids,
            "broken_history": broken_history,
            "missing_evidence": sorted(used_evidence - evidence_ids),
            "orphan_evidence": sorted(evidence_ids - used_evidence),
        }

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def save_evidence(self, evidence: Evidence) -> Evidence:
        with self.connect() as connection:
            self._write_evidence(connection, evidence)
        return evidence

    @staticmethod
    def _write_evidence(connection: sqlite3.Connection, evidence: Evidence) -> None:
        connection.execute(
            """INSERT OR REPLACE INTO evidence
               (id, source_type, source_ref, excerpt, actor, metadata_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                evidence.id,
                evidence.source_type,
                evidence.source_ref,
                evidence.excerpt,
                evidence.actor,
                json.dumps(evidence.metadata, ensure_ascii=False),
                evidence.created_at,
            ),
        )

    def remember_memory_atomic(
        self,
        incoming: Asset,
        *,
        evidence: Evidence | None = None,
        actor: str = "system",
    ) -> Asset:
        """Idempotently insert a memory under one immediate write transaction."""
        fingerprint = str(incoming.metadata.get("fingerprint", ""))
        if not fingerprint:
            raise ValueError("memory fingerprint is required")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = self._find_memory_by_fingerprint(
                connection,
                fingerprint,
                subtype=incoming.subtype or "semantic",
                scope=incoming.scope,
            )
            if evidence is not None:
                self._write_evidence(connection, evidence)
            if existing is not None:
                existing_conflict_key = existing.metadata.get("conflict_key")
                incoming_conflict_key = incoming.metadata.get("conflict_key")
                if (
                    existing_conflict_key
                    and incoming_conflict_key
                    and existing_conflict_key != incoming_conflict_key
                ):
                    raise ValueError(
                        "duplicate memory uses a different conflict_key; revise it explicitly"
                    )
                evidence_ids = tuple(
                    dict.fromkeys(
                        (*existing.evidence_ids, *((evidence.id,) if evidence else ()))
                    )
                )
                explicit_name = not bool(incoming.metadata.get("auto_generated_name", True))
                auto_name = bool(existing.metadata.get("auto_generated_name", True))
                merged = replace(
                    existing,
                    name=incoming.name if explicit_name else existing.name,
                    confidence=max(existing.confidence, incoming.confidence),
                    sensitivity=max(
                        existing.sensitivity,
                        incoming.sensitivity,
                        key=lambda item: list(Sensitivity).index(item),
                    ),
                    evidence_ids=evidence_ids,
                    metadata={
                        **existing.metadata,
                        **incoming.metadata,
                        "duplicate_count": int(existing.metadata.get("duplicate_count", 1)) + 1,
                        "auto_generated_name": False if explicit_name else auto_name,
                    },
                    version=existing.version + 1,
                    updated_at=utc_now(),
                )
                self._write_asset(connection, merged)
                self._audit(
                    connection,
                    "merge_duplicate",
                    merged.id,
                    actor,
                    {"version": merged.version},
                )
                return merged

            conflict_key = incoming.metadata.get("conflict_key")
            conflicts = (
                self._find_active_memory_conflicts(
                    connection,
                    str(conflict_key),
                    subtype=incoming.subtype or "semantic",
                    scope=incoming.scope,
                )
                if conflict_key
                else []
            )
            stored = incoming
            if conflicts:
                stored = replace(
                    incoming,
                    status=AssetStatus.CANDIDATE,
                    metadata={
                        **incoming.metadata,
                        "conflicts_with": [item.id for item in conflicts],
                        "requires_review": True,
                    },
                )
            self._write_asset(connection, stored)
            self._audit(
                connection,
                "conflict_candidate" if conflicts else "save",
                stored.id,
                actor,
                {"conflicts_with": [item.id for item in conflicts]},
            )
            return stored

    def get_evidence(self, evidence_id: str) -> Evidence:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM evidence WHERE id = ?", (evidence_id,)
            ).fetchone()
        if row is None:
            raise AssetNotFoundError(f"evidence not found: {evidence_id}")
        return Evidence(
            id=row["id"],
            source_type=row["source_type"],
            source_ref=row["source_ref"],
            excerpt=row["excerpt"],
            actor=row["actor"],
            metadata=json.loads(row["metadata_json"]),
            created_at=row["created_at"],
        )

    def save_asset(self, asset: Asset, *, actor: str = "system") -> Asset:
        with self.connect() as connection:
            self._write_asset(connection, asset)
            self._audit(connection, "save", asset.id, actor, {"version": asset.version})
        return asset

    def save_asset_if_version(
        self,
        asset: Asset,
        *,
        expected_version: int,
        actor: str = "system",
    ) -> Asset:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT version FROM assets WHERE id = ?", (asset.id,)
            ).fetchone()
            if row is None:
                raise AssetNotFoundError(f"asset not found: {asset.id}")
            if int(row["version"]) != expected_version:
                raise InvalidTransitionError(
                    f"asset changed concurrently; expected version {expected_version}"
                )
            self._write_asset(connection, asset)
            self._audit(connection, "save", asset.id, actor, {"version": asset.version})
        return asset

    def save_asset_revision(
        self,
        previous: Asset,
        replacement: Asset,
        *,
        evidence: Evidence | None = None,
        actor: str = "system",
    ) -> Asset:
        """Atomically archive one asset and activate its replacement."""
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status, version FROM assets WHERE id = ?", (previous.id,)
            ).fetchone()
            if row is None:
                raise AssetNotFoundError(f"asset not found: {previous.id}")
            expected_version = previous.version - 1
            if row["status"] != AssetStatus.ACTIVE.value or row["version"] != expected_version:
                raise InvalidTransitionError(
                    "asset changed concurrently; reload it before revising"
                )
            replacement_row = connection.execute(
                "SELECT status, version FROM assets WHERE id = ?", (replacement.id,)
            ).fetchone()
            if replacement_row is not None and (
                replacement_row["status"] != AssetStatus.CANDIDATE.value
                or replacement_row["version"] != replacement.version - 1
            ):
                raise InvalidTransitionError(
                    "replacement candidate changed concurrently; reload it before resolving"
                )
            if evidence is not None:
                self._write_evidence(connection, evidence)
            self._write_asset(connection, replacement)
            self._write_asset(connection, previous)
            self._audit(
                connection,
                "revise",
                replacement.id,
                actor,
                {"supersedes": previous.id, "version": replacement.version},
            )
        return replacement

    def save_memory_revision(
        self,
        previous: Asset,
        replacement: Asset,
        *,
        evidence: Evidence | None = None,
        actor: str = "system",
    ) -> Asset:
        return self.save_asset_revision(
            previous, replacement, evidence=evidence, actor=actor
        )

    def import_bundle_atomic(
        self,
        assets: Sequence[Asset],
        evidence: Sequence[Evidence],
        *,
        on_conflict: str = "reject",
        actor: str = "agentpack-import",
    ) -> list[Asset]:
        """Import a validated bundle in one transaction."""
        if on_conflict not in {"reject", "overwrite"}:
            raise ValueError("on_conflict must be reject or overwrite")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if on_conflict == "reject":
                asset_conflicts = self._existing_ids(
                    connection, "assets", [asset.id for asset in assets]
                )
                evidence_conflicts = self._existing_ids(
                    connection, "evidence", [item.id for item in evidence]
                )
                if asset_conflicts or evidence_conflicts:
                    conflicts = sorted((*asset_conflicts, *evidence_conflicts))
                    raise ValueError(f"import IDs already exist: {', '.join(conflicts)}")
            active_slots: dict[tuple[str, str, str], str] = {}
            for asset in assets:
                conflict_key = asset.metadata.get("conflict_key")
                if (
                    asset.kind is not AssetKind.MEMORY
                    or asset.status is not AssetStatus.ACTIVE
                    or not isinstance(conflict_key, str)
                ):
                    continue
                slot = (asset.subtype or "semantic", asset.scope.key(), conflict_key)
                previous = active_slots.get(slot)
                if previous is not None and previous != asset.id:
                    raise ValueError(
                        f"pack contains multiple active memories for conflict_key {conflict_key}"
                    )
                active_slots[slot] = asset.id
                rows = connection.execute(
                    """SELECT id FROM assets
                       WHERE kind = ? AND subtype = ? AND scope_key = ? AND status = ?
                         AND json_extract(metadata_json, '$.conflict_key') = ?
                         AND id != ?""",
                    (
                        AssetKind.MEMORY.value,
                        slot[0],
                        slot[1],
                        AssetStatus.ACTIVE.value,
                        conflict_key,
                        asset.id,
                    ),
                ).fetchall()
                if rows:
                    raise ValueError(
                        f"target already has an active memory for conflict_key {conflict_key}"
                    )
            for item in evidence:
                self._write_evidence(connection, item)
            for asset in assets:
                self._write_asset(connection, asset)
                self._audit(
                    connection,
                    "import",
                    asset.id,
                    actor,
                    {"on_conflict": on_conflict, "version": asset.version},
                )
        return list(assets)

    @staticmethod
    def _existing_ids(
        connection: sqlite3.Connection,
        table: str,
        identifiers: Sequence[str],
    ) -> set[str]:
        if not identifiers:
            return set()
        placeholders = ",".join("?" for _ in identifiers)
        rows = connection.execute(
            f"SELECT id FROM {table} WHERE id IN ({placeholders})", identifiers
        ).fetchall()
        return {str(row["id"]) for row in rows}

    def get_asset(self, asset_id: str) -> Asset:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
        if row is None:
            raise AssetNotFoundError(f"asset not found: {asset_id}")
        return self._row_to_asset(row)

    def list_assets(
        self,
        *,
        kinds: Sequence[AssetKind] | None = None,
        statuses: Sequence[AssetStatus] | None = None,
        scope: Scope | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Asset]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if kinds:
            clauses.append(f"kind IN ({','.join('?' for _ in kinds)})")
            parameters.extend(kind.value for kind in kinds)
        if statuses:
            clauses.append(f"status IN ({','.join('?' for _ in statuses)})")
            parameters.extend(status.value for status in statuses)
        scope_clause, scope_params = self._scope_clause(scope)
        if scope_clause:
            clauses.append(scope_clause)
            parameters.extend(scope_params)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        parameters.extend((max(1, min(limit, 10000)), max(0, offset)))
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM assets{where} ORDER BY updated_at DESC LIMIT ? OFFSET ?", parameters
            ).fetchall()
        return [self._row_to_asset(row) for row in rows]

    def find_memory_by_fingerprint(
        self,
        fingerprint: str,
        *,
        subtype: str,
        scope: Scope,
    ) -> Asset | None:
        """Find an active/candidate memory in exactly the same scope."""
        with self.connect() as connection:
            return self._find_memory_by_fingerprint(
                connection, fingerprint, subtype=subtype, scope=scope
            )

    def _find_memory_by_fingerprint(
        self,
        connection: sqlite3.Connection,
        fingerprint: str,
        *,
        subtype: str,
        scope: Scope,
    ) -> Asset | None:
        row = connection.execute(
                """SELECT * FROM assets
                   WHERE kind = ? AND subtype = ? AND scope_key = ?
                     AND status IN (?, ?)
                     AND json_extract(metadata_json, '$.fingerprint') = ?
                   ORDER BY version DESC LIMIT 1""",
                (
                    AssetKind.MEMORY.value,
                    subtype,
                    scope.key(),
                    AssetStatus.ACTIVE.value,
                    AssetStatus.CANDIDATE.value,
                    fingerprint,
                ),
            ).fetchone()
        if row is not None:
            return self._row_to_asset(row)

        # Backward compatibility for memories created before fingerprints were
        # introduced. The candidate set is deliberately exact-scope only.
        rows = connection.execute(
                """SELECT * FROM assets
                   WHERE kind = ? AND subtype = ? AND scope_key = ?
                     AND status IN (?, ?)
                   ORDER BY updated_at DESC""",
                (
                    AssetKind.MEMORY.value,
                    subtype,
                    scope.key(),
                    AssetStatus.ACTIVE.value,
                    AssetStatus.CANDIDATE.value,
                ),
            ).fetchall()
        for candidate in rows:
            asset = self._row_to_asset(candidate)
            legacy_fingerprint = hashlib.sha256(
                normalize_text(asset.content).encode("utf-8")
            ).hexdigest()
            if legacy_fingerprint == fingerprint:
                return asset
        return None

    def _find_active_memory_conflicts(
        self,
        connection: sqlite3.Connection,
        conflict_key: str,
        *,
        subtype: str,
        scope: Scope,
    ) -> list[Asset]:
        rows = connection.execute(
            """SELECT * FROM assets
               WHERE kind = ? AND subtype = ? AND scope_key = ? AND status = ?
                 AND json_extract(metadata_json, '$.conflict_key') = ?
               ORDER BY updated_at DESC""",
            (
                AssetKind.MEMORY.value,
                subtype,
                scope.key(),
                AssetStatus.ACTIVE.value,
                conflict_key,
            ),
        ).fetchall()
        return [self._row_to_asset(row) for row in rows]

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
    ) -> list[SearchResult]:
        self._validate_metadata_filters(metadata)
        at = as_of or utc_now()
        clean_query = " ".join(token for token in query.replace('"', " ").split() if token)
        if not clean_query:
            assets = self.list_assets(kinds=kinds, statuses=statuses, scope=scope, limit=limit * 8)
            if metadata:
                assets = [asset for asset in assets if self._metadata_matches(asset, metadata)]
            current = (
                assets
                if include_expired
                else [asset for asset in assets if self._valid_at(asset, at)]
            )
            return [
                SearchResult(
                    asset,
                    self._quality_score(asset, scope),
                    "recent",
                    self._explanation(asset, "", "recent", 0.0, scope) if explain else None,
                )
                for asset in sorted(
                    current,
                    key=lambda item: self._quality_score(item, scope),
                    reverse=True,
                )[:limit]
            ]

        # Archived/rejected assets are deliberately absent from FTS. Historical
        # queries therefore use the portable substring path so active and old
        # versions are searched together instead of returning an incomplete set.
        if statuses and any(
            status in {AssetStatus.ARCHIVED, AssetStatus.REJECTED} for status in statuses
        ):
            return self._substring_search(
                query=clean_query,
                kinds=kinds,
                statuses=statuses,
                scope=scope,
                limit=limit,
                as_of=at,
                include_expired=include_expired,
                metadata=metadata,
                explain=explain,
            )

        clauses = ["assets_fts MATCH ?"]
        parameters: list[Any] = [self._fts_query(clean_query)]
        if kinds:
            clauses.append(f"a.kind IN ({','.join('?' for _ in kinds)})")
            parameters.extend(kind.value for kind in kinds)
        if statuses:
            clauses.append(f"a.status IN ({','.join('?' for _ in statuses)})")
            parameters.extend(status.value for status in statuses)
        scope_clause, scope_params = self._scope_clause(scope, alias="a")
        if scope_clause:
            clauses.append(scope_clause)
            parameters.extend(scope_params)
        self._append_metadata_clauses(clauses, parameters, metadata, alias="a")
        if not include_expired:
            clauses.append("a.valid_from <= ?")
            clauses.append("(a.valid_until IS NULL OR a.valid_until > ?)")
            parameters.extend((at, at))
        candidate_limit = max(20, min(limit * 5, 200))
        parameters.append(candidate_limit)
        sql = f"""
            SELECT a.*, bm25(assets_fts) AS rank
            FROM assets_fts
            JOIN assets a ON a.id = assets_fts.asset_id
            WHERE {' AND '.join(clauses)}
            ORDER BY rank
            LIMIT ?
        """
        try:
            with self.connect() as connection:
                rows = connection.execute(sql, parameters).fetchall()
        except sqlite3.OperationalError:
            # FTS query syntax can reject punctuation-heavy input. A quoted phrase
            # remains deterministic and avoids silently widening the scope.
            parameters[0] = f'"{clean_query.replace(chr(34), " ")}"'
            with self.connect() as connection:
                rows = connection.execute(sql, parameters).fetchall()
        if not rows:
            return self._substring_search(
                query=clean_query,
                kinds=kinds,
                statuses=statuses,
                scope=scope,
                limit=limit,
                as_of=at,
                include_expired=include_expired,
                metadata=metadata,
                explain=explain,
            )
        scored = []
        for row in rows:
            asset = self._row_to_asset(row)
            relevance = 1.0 / (1.0 + abs(float(row["rank"])))
            score = self._combined_score(asset, relevance, scope)
            scored.append(
                SearchResult(
                    asset=asset,
                    score=score,
                    matched_by="fts5",
                    explanation=(
                        self._explanation(asset, clean_query, "fts5", relevance, scope)
                        if explain
                        else None
                    ),
                )
            )
        return sorted(scored, key=lambda result: result.score, reverse=True)[:limit]

    def _substring_search(
        self,
        *,
        query: str,
        kinds: Sequence[AssetKind] | None,
        statuses: Sequence[AssetStatus] | None,
        scope: Scope | None,
        limit: int,
        as_of: str,
        include_expired: bool,
        metadata: dict[str, Any] | None,
        explain: bool,
    ) -> list[SearchResult]:
        """Portable fallback for CJK and punctuation-heavy queries.

        SQLite's default unicode61 tokenizer does not perform language-aware CJK
        segmentation. The fallback keeps the zero-dependency install useful and
        can later be replaced by an optional tokenizer or vector provider.
        """
        terms = self._search_terms(query)
        text_clauses: list[str] = []
        parameters: list[Any] = []
        for term in terms:
            wildcard = f"%{term}%"
            text_clauses.append("(name LIKE ? OR description LIKE ? OR content LIKE ?)")
            parameters.extend((wildcard, wildcard, wildcard))
        clauses = [f"({' OR '.join(text_clauses)})"]
        if kinds:
            clauses.append(f"kind IN ({','.join('?' for _ in kinds)})")
            parameters.extend(kind.value for kind in kinds)
        if statuses:
            clauses.append(f"status IN ({','.join('?' for _ in statuses)})")
            parameters.extend(status.value for status in statuses)
        scope_clause, scope_params = self._scope_clause(scope)
        if scope_clause:
            clauses.append(scope_clause)
            parameters.extend(scope_params)
        self._append_metadata_clauses(clauses, parameters, metadata)
        if not include_expired:
            clauses.append("valid_from <= ?")
            clauses.append("(valid_until IS NULL OR valid_until > ?)")
            parameters.extend((as_of, as_of))
        parameters.append(max(20, min(limit * 5, 200)))
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM assets WHERE {' AND '.join(clauses)} "
                "ORDER BY confidence DESC, updated_at DESC LIMIT ?",
                parameters,
            ).fetchall()
        results: list[SearchResult] = []
        normalized_query = normalize_text(query)
        for row in rows:
            asset = self._row_to_asset(row)
            haystack = normalize_text(f"{asset.name} {asset.description} {asset.content}")
            matched = sum(term in haystack for term in terms)
            coverage = matched / max(1, len(terms))
            phrase_bonus = 0.15 if normalized_query and normalized_query in haystack else 0.0
            relevance = min(1.0, coverage + phrase_bonus)
            results.append(
                SearchResult(
                    asset=asset,
                    score=self._combined_score(asset, relevance, scope),
                    matched_by="substring",
                    explanation=(
                        self._explanation(asset, query, "substring", relevance, scope)
                        if explain
                        else None
                    ),
                )
            )
        return sorted(results, key=lambda result: result.score, reverse=True)[:limit]

    def save_feedback(self, feedback: Feedback) -> Feedback:
        with self.connect() as connection:
            connection.execute(
                """INSERT OR REPLACE INTO feedback
                   (id, run_id, task_key, outcome, score, notes, scope_json,
                    scope_key, trace_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    feedback.id,
                    feedback.run_id,
                    feedback.task_key,
                    feedback.outcome,
                    feedback.score,
                    feedback.notes,
                    json.dumps(feedback.scope.to_dict(), ensure_ascii=False),
                    feedback.scope.key(),
                    json.dumps(list(feedback.trace), ensure_ascii=False),
                    feedback.created_at,
                ),
            )
        return feedback

    def list_feedback(
        self, *, task_key: str | None = None, outcome: str | None = None, limit: int = 100
    ) -> list[Feedback]:
        clauses: list[str] = []
        params: list[Any] = []
        if task_key:
            clauses.append("task_key = ?")
            params.append(task_key)
        if outcome:
            clauses.append("outcome = ?")
            params.append(outcome)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        params.append(max(1, min(limit, 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM feedback{where} ORDER BY created_at DESC LIMIT ?", params
            ).fetchall()
        return [
            Feedback(
                id=row["id"], run_id=row["run_id"], task_key=row["task_key"],
                outcome=row["outcome"], score=row["score"], notes=row["notes"],
                scope=Scope.from_dict(json.loads(row["scope_json"])),
                trace=tuple(json.loads(row["trace_json"])), created_at=row["created_at"],
            )
            for row in rows
        ]

    def list_audit(self, *, action: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if action:
            clauses.append("action = ?")
            parameters.append(action)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        parameters.append(max(1, min(limit, 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM audit_log{where} ORDER BY sequence DESC LIMIT ?",
                parameters,
            ).fetchall()
        return [
            {
                "sequence": row["sequence"],
                "action": row["action"],
                "asset_id": row["asset_id"],
                "actor": row["actor"],
                "details": json.loads(row["details_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def record_audit(
        self,
        action: str,
        *,
        asset_id: str | None = None,
        actor: str = "system",
        details: dict[str, Any] | None = None,
    ) -> None:
        with self.connect() as connection:
            self._audit(connection, action, asset_id, actor, details or {})

    def scope_delete(self, scope: Scope, *, apply: bool, actor: str) -> dict[str, Any]:
        """Preview or delete assets in one exact scope, preserving shared Evidence."""
        if scope.is_empty():
            raise ValueError("scope deletion requires at least one scope dimension")
        scope_key = scope.key()
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM assets WHERE scope_key = ? ORDER BY id", (scope_key,)
            ).fetchall()
            assets = [self._row_to_asset(row) for row in rows]
            asset_ids = [asset.id for asset in assets]
            evidence_candidates = sorted(
                {evidence_id for asset in assets for evidence_id in asset.evidence_ids}
            )
            deletable_evidence: list[str] = []
            for evidence_id in evidence_candidates:
                references = connection.execute(
                    "SELECT id, evidence_json FROM assets WHERE evidence_json LIKE ?",
                    (f'%"{evidence_id}"%',),
                ).fetchall()
                if not any(
                    str(row["id"]) not in asset_ids
                    and evidence_id in json.loads(row["evidence_json"])
                    for row in references
                ):
                    deletable_evidence.append(evidence_id)
            if apply and asset_ids:
                connection.execute("BEGIN IMMEDIATE")
                placeholders = ",".join("?" for _ in asset_ids)
                connection.execute(
                    f"DELETE FROM assets_fts WHERE asset_id IN ({placeholders})", asset_ids
                )
                connection.execute(
                    f"DELETE FROM embeddings WHERE asset_id IN ({placeholders})", asset_ids
                )
                connection.execute(f"DELETE FROM assets WHERE id IN ({placeholders})", asset_ids)
                for evidence_id in deletable_evidence:
                    connection.execute("DELETE FROM evidence WHERE id = ?", (evidence_id,))
                self._audit(
                    connection,
                    "scope_delete",
                    None,
                    actor,
                    {
                        "scope": scope.to_dict(),
                        "asset_count": len(asset_ids),
                        "evidence_count": len(deletable_evidence),
                    },
                )
        return {
            "applied": apply,
            "scope": scope.to_dict(),
            "asset_count": len(asset_ids),
            "asset_ids": asset_ids,
            "evidence_count": len(deletable_evidence),
            "evidence_ids": deletable_evidence,
        }

    def retention(
        self,
        *,
        archived_before: str | None,
        rejected_before: str | None,
        feedback_before: str | None,
        audit_before: str | None,
        apply: bool,
        actor: str,
    ) -> dict[str, Any]:
        """Preview or apply age-based cleanup without touching active assets."""
        asset_conditions: list[str] = []
        asset_parameters: list[str] = []
        if archived_before:
            asset_conditions.append("(status = ? AND updated_at < ?)")
            asset_parameters.extend((AssetStatus.ARCHIVED.value, archived_before))
        if rejected_before:
            asset_conditions.append("(status = ? AND updated_at < ?)")
            asset_parameters.extend((AssetStatus.REJECTED.value, rejected_before))
        with self.connect() as connection:
            candidate_asset_ids = [
                str(row["id"])
                for row in connection.execute(
                    "SELECT id FROM assets"
                    + (
                        " WHERE " + " OR ".join(asset_conditions)
                        if asset_conditions
                        else " WHERE 0"
                    ),
                    asset_parameters,
                ).fetchall()
            ]
            candidate_set = set(candidate_asset_ids)
            surviving_rows = connection.execute(
                "SELECT id, metadata_json FROM assets"
            ).fetchall()
            metadata_by_id = {
                str(row["id"]): json.loads(row["metadata_json"])
                for row in surviving_rows
            }
            protected = {
                linked
                for row in surviving_rows
                if str(row["id"]) not in candidate_set
                for linked in (
                    json.loads(row["metadata_json"]).get("supersedes"),
                    json.loads(row["metadata_json"]).get("superseded_by"),
                )
                if isinstance(linked, str)
            }
            pending = list(protected & candidate_set)
            while pending:
                current_id = pending.pop()
                metadata = metadata_by_id.get(current_id, {})
                for field in ("supersedes", "superseded_by"):
                    linked = metadata.get(field)
                    if (
                        isinstance(linked, str)
                        and linked in candidate_set
                        and linked not in protected
                    ):
                        protected.add(linked)
                        pending.append(linked)
            asset_ids = sorted(candidate_set - protected)
            evidence_candidates = {
                evidence_id
                for row in connection.execute(
                    "SELECT id, evidence_json FROM assets"
                ).fetchall()
                if str(row["id"]) in asset_ids
                for evidence_id in json.loads(row["evidence_json"])
            }
            surviving_evidence = {
                evidence_id
                for row in connection.execute(
                    "SELECT id, evidence_json FROM assets"
                ).fetchall()
                if str(row["id"]) not in asset_ids
                for evidence_id in json.loads(row["evidence_json"])
            }
            evidence_ids = sorted(evidence_candidates - surviving_evidence)
            feedback_query = (
                "SELECT id FROM feedback WHERE created_at < ?"
                if feedback_before
                else "SELECT id FROM feedback WHERE 0"
            )
            feedback_ids = [
                str(row["id"])
                for row in connection.execute(
                    feedback_query,
                    (feedback_before,) if feedback_before else (),
                ).fetchall()
            ]
            audit_query = (
                "SELECT sequence FROM audit_log WHERE created_at < ?"
                if audit_before
                else "SELECT sequence FROM audit_log WHERE 0"
            )
            audit_sequences = [
                int(row["sequence"])
                for row in connection.execute(
                    audit_query,
                    (audit_before,) if audit_before else (),
                ).fetchall()
            ]
            if apply:
                connection.execute("BEGIN IMMEDIATE")
                if asset_ids:
                    placeholders = ",".join("?" for _ in asset_ids)
                    connection.execute(
                        f"DELETE FROM assets_fts WHERE asset_id IN ({placeholders})", asset_ids
                    )
                    connection.execute(
                        f"DELETE FROM embeddings WHERE asset_id IN ({placeholders})", asset_ids
                    )
                    connection.execute(
                        f"DELETE FROM assets WHERE id IN ({placeholders})", asset_ids
                    )
                if evidence_ids:
                    placeholders = ",".join("?" for _ in evidence_ids)
                    connection.execute(
                        f"DELETE FROM evidence WHERE id IN ({placeholders})", evidence_ids
                    )
                if feedback_ids:
                    placeholders = ",".join("?" for _ in feedback_ids)
                    connection.execute(
                        f"DELETE FROM feedback WHERE id IN ({placeholders})", feedback_ids
                    )
                if audit_sequences:
                    placeholders = ",".join("?" for _ in audit_sequences)
                    connection.execute(
                        f"DELETE FROM audit_log WHERE sequence IN ({placeholders})",
                        audit_sequences,
                    )
                self._audit(
                    connection,
                    "retention",
                    None,
                    actor,
                    {
                        "assets": len(asset_ids),
                        "evidence": len(evidence_ids),
                        "feedback": len(feedback_ids),
                        "audit": len(audit_sequences),
                    },
                )
        return {
            "applied": apply,
            "asset_count": len(asset_ids),
            "asset_ids": asset_ids,
            "protected_asset_count": len(protected & candidate_set),
            "evidence_count": len(evidence_ids),
            "feedback_count": len(feedback_ids),
            "audit_count": len(audit_sequences),
        }

    def stats(self) -> dict[str, Any]:
        with self.connect() as connection:
            asset_rows = connection.execute(
                "SELECT kind, status, COUNT(*) AS count FROM assets GROUP BY kind, status"
            ).fetchall()
            evidence_count = int(connection.execute("SELECT COUNT(*) FROM evidence").fetchone()[0])
            feedback_count = int(connection.execute("SELECT COUNT(*) FROM feedback").fetchone()[0])
            audit_count = int(connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0])
            embedding_count = int(
                connection.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0]
            )
        return {
            "database": str(self.path),
            "database_bytes": self.path.stat().st_size if self.path.exists() else 0,
            "schema_version": self.schema_version(),
            "assets": {
                f"{row['kind']}.{row['status']}": int(row["count"]) for row in asset_rows
            },
            "evidence_count": evidence_count,
            "feedback_count": feedback_count,
            "audit_count": audit_count,
            "embedding_count": embedding_count,
        }

    def get_embedding(
        self, asset_id: str, provider: str, content_sha256: str
    ) -> tuple[float, ...] | None:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT vector_json, dimensions FROM embeddings
                   WHERE asset_id = ? AND provider = ? AND content_sha256 = ?""",
                (asset_id, provider, content_sha256),
            ).fetchone()
        if row is None:
            return None
        value = json.loads(row["vector_json"])
        if not isinstance(value, list) or len(value) != int(row["dimensions"]):
            return None
        return tuple(float(item) for item in value)

    def save_embedding(
        self,
        asset_id: str,
        provider: str,
        content_sha256: str,
        vector: Sequence[float],
    ) -> None:
        values = tuple(float(item) for item in vector)
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO embeddings
                   (asset_id, provider, content_sha256, dimensions, vector_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(asset_id, provider) DO UPDATE SET
                     content_sha256=excluded.content_sha256,
                     dimensions=excluded.dimensions,
                     vector_json=excluded.vector_json,
                     updated_at=excluded.updated_at""",
                (
                    asset_id,
                    provider,
                    content_sha256,
                    len(values),
                    json.dumps(values),
                    utc_now(),
                ),
            )

    def clear_embeddings(
        self,
        *,
        provider: str | None = None,
        asset_ids: Sequence[str] | None = None,
    ) -> int:
        if asset_ids is not None and not asset_ids:
            return 0
        clauses: list[str] = []
        parameters: list[str] = []
        if provider is not None:
            clauses.append("provider = ?")
            parameters.append(provider)
        if asset_ids is not None:
            placeholders = ",".join("?" for _ in asset_ids)
            clauses.append(f"asset_id IN ({placeholders})")
            parameters.extend(asset_ids)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connect() as connection:
            cursor = connection.execute(f"DELETE FROM embeddings{where}", parameters)
        return int(cursor.rowcount)

    def orphan_evidence(self) -> list[str]:
        with self.connect() as connection:
            asset_rows = connection.execute("SELECT evidence_json FROM assets").fetchall()
            evidence_rows = connection.execute("SELECT id FROM evidence").fetchall()
        used = {
            evidence_id
            for row in asset_rows
            for evidence_id in json.loads(row["evidence_json"])
        }
        return sorted(str(row["id"]) for row in evidence_rows if row["id"] not in used)

    def delete_orphan_evidence(self, *, actor: str = "gc") -> list[str]:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            asset_rows = connection.execute("SELECT evidence_json FROM assets").fetchall()
            evidence_rows = connection.execute("SELECT id FROM evidence").fetchall()
            used = {
                evidence_id
                for row in asset_rows
                for evidence_id in json.loads(row["evidence_json"])
            }
            identifiers = sorted(
                str(row["id"]) for row in evidence_rows if row["id"] not in used
            )
            if not identifiers:
                return []
            placeholders = ",".join("?" for _ in identifiers)
            connection.execute(f"DELETE FROM evidence WHERE id IN ({placeholders})", identifiers)
            self._audit(
                connection,
                "gc_evidence",
                None,
                actor,
                {"deleted": identifiers},
            )
        return identifiers

    def delete_asset(self, asset_id: str, *, actor: str = "system") -> None:
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            connection.execute("DELETE FROM assets_fts WHERE asset_id = ?", (asset_id,))
            connection.execute("DELETE FROM embeddings WHERE asset_id = ?", (asset_id,))
            if cursor.rowcount == 0:
                raise AssetNotFoundError(f"asset not found: {asset_id}")
            self._audit(connection, "delete", asset_id, actor, {})

    @staticmethod
    def _fts_query(query: str) -> str:
        terms = SQLiteStore._search_terms(query)
        return " OR ".join(f'"{term.replace(chr(34), " ")}"' for term in terms)

    @staticmethod
    def _search_terms(query: str) -> list[str]:
        normalized = normalize_text(query)
        raw_terms = [term for term in re.findall(r"[\w\-\.]+", normalized) if term]
        terms: list[str] = []
        for term in raw_terms:
            if term not in terms:
                terms.append(term)
            cjk = "".join(char for char in term if "\u3400" <= char <= "\u9fff")
            if len(cjk) >= 4:
                for index in range(len(cjk) - 1):
                    gram = cjk[index : index + 2]
                    if gram not in terms:
                        terms.append(gram)
        return terms or [normalized]

    @staticmethod
    def _valid_at(asset: Asset, as_of: str) -> bool:
        return asset.valid_from <= as_of and (
            asset.valid_until is None or asset.valid_until > as_of
        )

    @staticmethod
    def _scope_match_score(asset_scope: Scope, query_scope: Scope | None) -> float:
        if query_scope is None:
            return 1.0 if asset_scope.is_empty() else 0.5
        query_values = query_scope.to_dict()
        asset_values = asset_scope.to_dict()
        exact = sum(
            asset_values[key] is not None and asset_values[key] == query_values[key]
            for key in asset_values
        )
        return exact / max(1, query_scope.specificity())

    @staticmethod
    def _recency_score(updated_at: str) -> float:
        try:
            from datetime import datetime

            updated = datetime.fromisoformat(updated_at)
            now = datetime.fromisoformat(utc_now())
            age_days = max(0.0, (now - updated).total_seconds() / 86400.0)
            return math.exp(-age_days / 180.0)
        except ValueError:
            return 0.5

    @classmethod
    def _quality_score(cls, asset: Asset, scope: Scope | None) -> float:
        return round(
            0.60 * asset.confidence
            + 0.25 * cls._scope_match_score(asset.scope, scope)
            + 0.15 * cls._recency_score(asset.updated_at),
            6,
        )

    @classmethod
    def _combined_score(cls, asset: Asset, relevance: float, scope: Scope | None) -> float:
        return round(
            0.55 * relevance
            + 0.25 * asset.confidence
            + 0.15 * cls._scope_match_score(asset.scope, scope)
            + 0.05 * cls._recency_score(asset.updated_at),
            6,
        )

    @staticmethod
    def _metadata_matches(asset: Asset, filters: dict[str, Any]) -> bool:
        return all(asset.metadata.get(key) == value for key, value in filters.items())

    @staticmethod
    def _validate_metadata_filters(metadata: dict[str, Any] | None) -> None:
        for key, value in (metadata or {}).items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", key):
                raise ValueError(
                    "metadata filter keys must be top-level identifiers using letters, "
                    "numbers, underscores, or hyphens"
                )
            if not isinstance(value, (str, int, float, bool)) and value is not None:
                raise ValueError("metadata filters must use scalar JSON values")

    @staticmethod
    def _append_metadata_clauses(
        clauses: list[str],
        parameters: list[Any],
        metadata: dict[str, Any] | None,
        *,
        alias: str = "assets",
    ) -> None:
        for key, value in (metadata or {}).items():
            clauses.append(f"json_extract({alias}.metadata_json, ?) IS ?")
            parameters.extend((f'$."{key}"', value))

    @classmethod
    def _explanation(
        cls,
        asset: Asset,
        query: str,
        matched_by: str,
        relevance: float,
        scope: Scope | None,
    ) -> dict[str, Any]:
        terms = cls._search_terms(query) if query else []
        normalized_fields = {
            "name": normalize_text(asset.name),
            "description": normalize_text(asset.description),
            "content": normalize_text(asset.content),
        }
        matched_fields = [
            field
            for field, text in normalized_fields.items()
            if any(term in text for term in terms)
        ]
        matched_terms = [
            term for term in terms if any(term in text for text in normalized_fields.values())
        ]
        scope_score = cls._scope_match_score(asset.scope, scope)
        recency = cls._recency_score(asset.updated_at)
        if matched_by == "recent":
            score_components = {
                "relevance": 0.0,
                "confidence": round(0.60 * asset.confidence, 6),
                "scope": round(0.25 * scope_score, 6),
                "recency": round(0.15 * recency, 6),
            }
        else:
            score_components = {
                "relevance": round(0.55 * relevance, 6),
                "confidence": round(0.25 * asset.confidence, 6),
                "scope": round(0.15 * scope_score, 6),
                "recency": round(0.05 * recency, 6),
            }
        return {
            "matched_by": matched_by,
            "matched_terms": matched_terms,
            "matched_fields": matched_fields,
            "scope": {
                "asset": asset.scope.to_dict(),
                "query": scope.to_dict() if scope else None,
                "match": "exact" if scope_score == 1.0 else "inherited",
            },
            "score_components": score_components,
        }

    @staticmethod
    def _scope_clause(scope: Scope | None, alias: str = "assets") -> tuple[str, list[str]]:
        if scope is None:
            return "", []
        clauses: list[str] = []
        params: list[str] = []
        for key, value in scope.to_dict().items():
            expression = f"json_extract({alias}.scope_json, '$.{key}')"
            if value is not None:
                # A broader asset (NULL at this dimension) is visible inside a
                # narrower context. A narrower asset never leaks outward.
                clauses.append(f"({expression} IS NULL OR {expression} = ?)")
                params.append(value)
            else:
                clauses.append(f"{expression} IS NULL")
        return " AND ".join(clauses), params

    @staticmethod
    def _asset_parameters(asset: Asset) -> tuple[Any, ...]:
        return (
            asset.id, asset.kind.value, asset.subtype, asset.name, asset.description,
            asset.content, asset.status.value,
            json.dumps(asset.scope.to_dict(), ensure_ascii=False), asset.scope.key(),
            asset.confidence, asset.sensitivity.value,
            json.dumps(list(asset.evidence_ids), ensure_ascii=False),
            json.dumps(asset.metadata, ensure_ascii=False), asset.version,
            asset.valid_from, asset.valid_until, asset.created_at, asset.updated_at,
        )

    def _write_asset(self, connection: sqlite3.Connection, asset: Asset) -> None:
        connection.execute(
            """INSERT INTO assets (
                   id, kind, subtype, name, description, content, status,
                   scope_json, scope_key, confidence, sensitivity,
                   evidence_json, metadata_json, version, valid_from,
                   valid_until, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   kind=excluded.kind, subtype=excluded.subtype,
                   name=excluded.name, description=excluded.description,
                   content=excluded.content, status=excluded.status,
                   scope_json=excluded.scope_json, scope_key=excluded.scope_key,
                   confidence=excluded.confidence, sensitivity=excluded.sensitivity,
                   evidence_json=excluded.evidence_json,
                   metadata_json=excluded.metadata_json, version=excluded.version,
                   valid_from=excluded.valid_from, valid_until=excluded.valid_until,
                   updated_at=excluded.updated_at""",
            self._asset_parameters(asset),
        )
        connection.execute("DELETE FROM assets_fts WHERE asset_id = ?", (asset.id,))
        if asset.status not in {AssetStatus.ARCHIVED, AssetStatus.REJECTED}:
            connection.execute(
                "INSERT INTO assets_fts(asset_id, name, description, content) VALUES (?, ?, ?, ?)",
                (asset.id, asset.name, asset.description, asset.content),
            )

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> Asset:
        return Asset.from_dict(
            {
                "id": row["id"], "kind": row["kind"], "subtype": row["subtype"],
                "name": row["name"], "description": row["description"],
                "content": row["content"], "status": row["status"],
                "scope": json.loads(row["scope_json"]), "confidence": row["confidence"],
                "sensitivity": row["sensitivity"],
                "evidence_ids": json.loads(row["evidence_json"]),
                "metadata": json.loads(row["metadata_json"]), "version": row["version"],
                "valid_from": row["valid_from"], "valid_until": row["valid_until"],
                "created_at": row["created_at"], "updated_at": row["updated_at"],
            }
        )

    @staticmethod
    def _audit(
        connection: sqlite3.Connection,
        action: str,
        asset_id: str | None,
        actor: str,
        details: dict[str, Any],
    ) -> None:
        connection.execute(
            "INSERT INTO audit_log(action, asset_id, actor, details_json) VALUES (?, ?, ?, ?)",
            (action, asset_id, actor, json.dumps(details, ensure_ascii=False)),
        )
