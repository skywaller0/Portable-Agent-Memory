"""Portable, integrity-checked AgentPack import and export."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any

from pam.compiler import AssetCompiler
from pam.errors import AssetNotFoundError, PackValidationError
from pam.models import Asset, AssetKind, AssetStatus, Evidence, Scope, utc_now
from pam.schema import CANONICAL_SCHEMA_VERSION, validate_asset_document
from pam.signing import sign_checksums, verify_signature
from pam.store_protocol import Store

PACK_VERSION = "1.1"
SUPPORTED_PACK_VERSIONS = {"1.0", PACK_VERSION}


class AgentPack:
    def __init__(
        self,
        store: Store,
        *,
        max_files: int = 5000,
        max_file_size: int = 10 * 1024 * 1024,
        max_total_size: int = 50 * 1024 * 1024,
        max_compression_ratio: float = 200.0,
        temporary_path: str | Path | None = None,
        trusted_public_key: str | Path | None = None,
        require_signature: bool = False,
    ) -> None:
        self.store = store
        self.max_files = max_files
        self.max_file_size = max_file_size
        self.max_total_size = max_total_size
        self.max_compression_ratio = max_compression_ratio
        self.temporary_path = Path(temporary_path) if temporary_path else None
        self.trusted_public_key = Path(trusted_public_key) if trusted_public_key else None
        self.require_signature = require_signature

    def export(
        self,
        destination: str | Path,
        *,
        assets: list[Asset] | None = None,
        include_candidates: bool = False,
        include_history: bool = True,
        signing_key: str | Path | None = None,
        publisher: str = "",
        evidence: list[Evidence] | None = None,
    ) -> Path:
        selected = (
            assets
            if assets is not None
            else self._list_all_assets(
                statuses=(
                    [AssetStatus.ACTIVE, AssetStatus.CANDIDATE]
                    if include_candidates
                    else [AssetStatus.ACTIVE]
                )
            )
        )
        selected = (
            self._expand_history(selected)
            if include_history
            else self._without_history_links(selected)
        )
        path = Path(destination)
        if path.suffix != ".agentpack":
            path = path.with_suffix(".agentpack")
        path.parent.mkdir(parents=True, exist_ok=True)

        temporary_root = self._temporary_root()
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="pam-pack-", dir=temporary_root
        ) as temporary:
            root = Path(temporary)
            self._write_payload(root, selected, evidence=evidence)
            checksums = self._checksums(root)
            (root / "checksums.json").write_text(
                json.dumps(checksums, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            if signing_key is not None:
                signature = sign_checksums(checksums, Path(signing_key), publisher)
                (root / "signature.json").write_text(
                    json.dumps(signature, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(root.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(root).as_posix())
        return path

    def migrate_pack(
        self,
        source: str | Path,
        destination: str | Path,
        *,
        signing_key: str | Path | None = None,
        publisher: str = "",
    ) -> Path:
        assets, evidence, manifest = self._read_pack(source)
        if manifest.get("version") == PACK_VERSION and signing_key is None:
            raise ValueError("AgentPack is already current; provide a signing key to repackage")
        return self.export(
            destination,
            assets=assets,
            include_history=True,
            signing_key=signing_key,
            publisher=publisher,
            evidence=evidence,
        )

    def import_pack(
        self,
        source: str | Path,
        *,
        on_conflict: str = "reject",
        actor: str = "agentpack-import",
    ) -> list[Asset]:
        imported, evidence, _ = self._read_pack(source)
        try:
            return self.store.import_bundle_atomic(
                imported,
                evidence,
                on_conflict=on_conflict,
                actor=actor,
            )
        except ValueError as error:
            raise PackValidationError(str(error)) from error

    def preview(self, source: str | Path) -> dict[str, Any]:
        assets, evidence, manifest = self._read_pack(source)
        existing_assets: list[str] = []
        existing_evidence: list[str] = []
        for asset in assets:
            try:
                self.store.get_asset(asset.id)
                existing_assets.append(asset.id)
            except AssetNotFoundError:
                pass
        for item in evidence:
            try:
                self.store.get_evidence(item.id)
                existing_evidence.append(item.id)
            except AssetNotFoundError:
                pass
        return {
            "valid": True,
            "manifest": manifest,
            "asset_count": len(assets),
            "evidence_count": len(evidence),
            "new_asset_ids": [asset.id for asset in assets if asset.id not in existing_assets],
            "existing_asset_ids": existing_assets,
            "existing_evidence_ids": existing_evidence,
            "would_reject": bool(existing_assets or existing_evidence),
        }

    def _read_pack(
        self, source: str | Path
    ) -> tuple[list[Asset], list[Evidence], dict[str, Any]]:
        path = Path(source)
        temporary_root = self._temporary_root()
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="pam-import-", dir=temporary_root
        ) as temporary:
            root = Path(temporary)
            with zipfile.ZipFile(path) as archive:
                self._safe_extract(archive, root)
            signature = self._validate(root)
            evidence: list[Evidence] = []
            evidence_dir = root / "evidence"
            if evidence_dir.exists():
                for file in evidence_dir.glob("*.json"):
                    evidence.append(Evidence.from_dict(json.loads(file.read_text("utf-8"))))
            imported: list[Asset] = []
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            for kind in AssetKind:
                directory = _asset_directory(kind, str(manifest.get("version")))
                file = root / directory / "assets.jsonl"
                if not file.exists():
                    continue
                for line in file.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    document = json.loads(line)
                    asset = (
                        Asset.from_dict(document)
                        if manifest.get("version") == "1.0"
                        else validate_asset_document(document)
                    )
                    imported.append(asset)
            self._validate_references(imported, evidence)
            if signature is not None:
                manifest["signature"] = signature
            if manifest.get("asset_count") != len(imported):
                raise PackValidationError("manifest asset_count does not match payload")
            actual_counts = {
                kind.value: sum(asset.kind is kind for asset in imported)
                for kind in AssetKind
            }
            if manifest.get("counts") != actual_counts:
                raise PackValidationError("manifest asset counts do not match payload")
            return imported, evidence, manifest

    def _temporary_root(self) -> Path:
        if self.temporary_path is not None:
            return self.temporary_path
        store_path = getattr(self.store, "path", None)
        if isinstance(store_path, Path):
            return store_path.parent / ".tmp"
        return Path.cwd() / ".pam" / ".tmp"

    def _expand_history(self, selected: list[Asset]) -> list[Asset]:
        by_id = {asset.id: asset for asset in selected}
        pending = list(selected)
        while pending:
            asset = pending.pop()
            if asset.kind not in {AssetKind.MEMORY, AssetKind.SKILL}:
                continue
            for field in ("supersedes", "superseded_by"):
                linked_id = asset.metadata.get(field)
                if not isinstance(linked_id, str) or linked_id in by_id:
                    continue
                try:
                    linked = self.store.get_asset(linked_id)
                except AssetNotFoundError as error:
                    raise PackValidationError(
                        f"memory history link is missing: {asset.id}.{field}={linked_id}"
                    ) from error
                by_id[linked.id] = linked
                pending.append(linked)
        return list(by_id.values())

    @staticmethod
    def _without_history_links(selected: list[Asset]) -> list[Asset]:
        sanitized: list[Asset] = []
        for asset in selected:
            if asset.kind not in {AssetKind.MEMORY, AssetKind.SKILL}:
                sanitized.append(asset)
                continue
            metadata = {
                key: value
                for key, value in asset.metadata.items()
                if key not in {"supersedes", "superseded_by"}
            }
            sanitized.append(replace(asset, metadata=metadata))
        return sanitized

    @staticmethod
    def _validate_references(assets: list[Asset], evidence: list[Evidence]) -> None:
        if len({asset.id for asset in assets}) != len(assets):
            raise PackValidationError("pack contains duplicate asset IDs")
        if len({item.id for item in evidence}) != len(evidence):
            raise PackValidationError("pack contains duplicate evidence IDs")
        asset_ids = {asset.id for asset in assets}
        assets_by_id = {asset.id: asset for asset in assets}
        evidence_ids = {item.id for item in evidence}
        for asset in assets:
            missing_evidence = set(asset.evidence_ids) - evidence_ids
            if missing_evidence:
                raise PackValidationError(
                    f"asset {asset.id} references missing evidence: "
                    f"{', '.join(sorted(missing_evidence))}"
                )
            if asset.kind not in {AssetKind.MEMORY, AssetKind.SKILL}:
                continue
            for field in ("supersedes", "superseded_by"):
                linked_id = asset.metadata.get(field)
                if linked_id is not None and linked_id not in asset_ids:
                    raise PackValidationError(
                        f"asset {asset.id} references missing history: {linked_id}"
                    )
            predecessor = asset.metadata.get("supersedes")
            if isinstance(predecessor, str):
                linked = assets_by_id[predecessor]
                if linked.metadata.get("superseded_by") != asset.id:
                    raise PackValidationError(
                        f"memory history is not reciprocal: {predecessor} -> {asset.id}"
                    )
            successor = asset.metadata.get("superseded_by")
            if isinstance(successor, str):
                linked = assets_by_id[successor]
                if linked.metadata.get("supersedes") != asset.id:
                    raise PackValidationError(
                        f"memory history is not reciprocal: {asset.id} -> {successor}"
                    )
        for asset in assets:
            if asset.kind not in {AssetKind.MEMORY, AssetKind.SKILL}:
                continue
            seen: set[str] = set()
            current = asset
            while isinstance(current.metadata.get("supersedes"), str):
                if current.id in seen:
                    raise PackValidationError("memory history contains a cycle")
                seen.add(current.id)
                current = assets_by_id[str(current.metadata["supersedes"])]
            if current.id in seen:
                raise PackValidationError("memory history contains a cycle")

    def _write_payload(
        self,
        root: Path,
        assets: list[Asset],
        *,
        evidence: list[Evidence] | None = None,
    ) -> None:
        manifest: dict[str, Any] = {
            "format": "portable-agent-memory-agentpack",
            "version": PACK_VERSION,
            "canonical_schema": CANONICAL_SCHEMA_VERSION,
            "created_at": utc_now(),
            "asset_count": len(assets),
            "counts": {kind.value: sum(item.kind is kind for item in assets) for kind in AssetKind},
        }
        (root / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        evidence_ids: set[str] = set()
        for kind in AssetKind:
            directory = root / _asset_directory(kind, PACK_VERSION)
            directory.mkdir(parents=True, exist_ok=True)
            lines = []
            for asset in assets:
                if asset.kind is kind:
                    lines.append(asset.to_json())
                    evidence_ids.update(asset.evidence_ids)
            (directory / "assets.jsonl").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
        evidence_dir = root / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        provided_evidence = {item.id: item for item in evidence or []}
        for evidence_id in sorted(evidence_ids):
            item = provided_evidence.get(evidence_id)
            if item is None:
                item = self.store.get_evidence(evidence_id)
            (evidence_dir / f"{evidence_id}.json").write_text(
                json.dumps(item.to_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        AssetCompiler().compile(assets, "agent-skills").write_to(root, manage_manifest=False)

    def _list_all_assets(
        self,
        *,
        statuses: list[AssetStatus],
        scope: Scope | None = None,
    ) -> list[Asset]:
        assets: list[Asset] = []
        offset = 0
        page_size = 1000
        while True:
            page = self.store.list_assets(
                statuses=statuses,
                scope=scope,
                limit=page_size,
                offset=offset,
            )
            assets.extend(page)
            if len(page) < page_size:
                return assets
            offset += len(page)

    @staticmethod
    def _checksums(root: Path) -> dict[str, str]:
        return {
            file.relative_to(root).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in sorted(root.rglob("*"))
            if file.is_file() and file.name not in {"checksums.json", "signature.json"}
        }

    def _safe_extract(self, archive: zipfile.ZipFile, root: Path) -> None:
        infos = archive.infolist()
        files = [info for info in infos if not info.is_dir()]
        if len(files) > self.max_files:
            raise PackValidationError(f"pack exceeds file limit: {self.max_files}")
        total_size = sum(info.file_size for info in files)
        if total_size > self.max_total_size:
            raise PackValidationError(f"pack exceeds total size limit: {self.max_total_size}")
        for info in infos:
            normalized_name = info.filename.replace("\\", "/")
            member = PurePosixPath(normalized_name)
            if (
                member.is_absolute()
                or ".." in member.parts
                or re.match(r"^[A-Za-z]:", normalized_name)
                or "\x00" in normalized_name
            ):
                raise PackValidationError(f"unsafe path in pack: {info.filename}")
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise PackValidationError(f"encrypted pack entry is not supported: {info.filename}")
            if info.file_size > self.max_file_size:
                raise PackValidationError(
                    f"pack entry exceeds size limit: {info.filename}"
                )
            ratio = info.file_size / max(1, info.compress_size)
            if ratio > self.max_compression_ratio:
                raise PackValidationError(
                    f"pack entry exceeds compression ratio limit: {info.filename}"
                )
            target = root.joinpath(*member.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                written = 0
                while chunk := source.read(1024 * 1024):
                    written += len(chunk)
                    if written > self.max_file_size:
                        raise PackValidationError(
                            f"pack entry exceeds size limit while extracting: {info.filename}"
                        )
                    output.write(chunk)

    def _validate(self, root: Path) -> dict[str, Any] | None:
        manifest_path = root / "manifest.json"
        checksum_path = root / "checksums.json"
        if not manifest_path.exists() or not checksum_path.exists():
            raise PackValidationError("pack is missing manifest.json or checksums.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("format") != "portable-agent-memory-agentpack":
            raise PackValidationError("unknown pack format")
        if manifest.get("version") not in SUPPORTED_PACK_VERSIONS:
            raise PackValidationError(f"unsupported pack version: {manifest.get('version')}")
        if (
            manifest.get("version") == PACK_VERSION
            and manifest.get("canonical_schema") != CANONICAL_SCHEMA_VERSION
        ):
            raise PackValidationError(
                f"unsupported Canonical Asset Schema: {manifest.get('canonical_schema')}"
            )
        expected: dict[str, str] = json.loads(checksum_path.read_text(encoding="utf-8"))
        actual = AgentPack._checksums(root)
        if expected != actual:
            raise PackValidationError("pack checksum validation failed")
        signature_path = root / "signature.json"
        if self.require_signature and not signature_path.exists():
            raise PackValidationError("AgentPack publisher signature is required")
        if not signature_path.exists():
            return None
        if self.trusted_public_key is None:
            if self.require_signature:
                raise PackValidationError("a trusted publisher public key is required")
            return {"present": True, "verified": False, "trusted": False}
        document = json.loads(signature_path.read_text(encoding="utf-8"))
        envelope = verify_signature(document, expected, self.trusted_public_key)
        return {"present": True, "verified": True, "trusted": True, **envelope}


def _asset_directory(kind: AssetKind, version: str) -> str:
    if kind is AssetKind.MEMORY:
        return "memorys" if version == "1.0" else "memories"
    return f"{kind.value}s"
