"""Application service that enforces PAM lifecycle and governance rules."""

from __future__ import annotations

import difflib
import hashlib
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pam.config import PAMConfig
from pam.distill import Distiller, RuleBasedDistiller
from pam.embedding import EmbeddingProvider, HashingEmbeddingProvider, cosine_similarity
from pam.errors import InvalidTransitionError, PermissionDeniedError, SkillValidationError
from pam.models import (
    Asset,
    AssetKind,
    AssetStatus,
    Evidence,
    Feedback,
    MemoryKind,
    Scope,
    SearchResult,
    Sensitivity,
    normalize_text,
    utc_now,
)
from pam.replay import ReplaySuite, run_replay_suite
from pam.risk import assess_prompt_injection
from pam.store import SQLiteStore
from pam.store_protocol import DataGovernanceStore, EmbeddingCacheStore, Store

ALLOWED_TRANSITIONS: dict[AssetStatus, set[AssetStatus]] = {
    AssetStatus.CANDIDATE: {AssetStatus.ACTIVE, AssetStatus.REJECTED, AssetStatus.ARCHIVED},
    AssetStatus.ACTIVE: {AssetStatus.ARCHIVED},
    AssetStatus.ARCHIVED: {AssetStatus.ACTIVE},
    AssetStatus.REJECTED: set(),
}


class PAMService:
    def __init__(
        self,
        config: PAMConfig | None = None,
        store: Store | None = None,
        distiller: Distiller | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.config = config or PAMConfig.load()
        self.store = store or SQLiteStore(self.config.database_path)
        self.distiller = distiller or RuleBasedDistiller(self.config.skill_success_threshold)
        self.embedding_provider = embedding_provider or (
            HashingEmbeddingProvider(self.config.embedding_dimensions)
            if self.config.retrieval_mode == "hybrid"
            else None
        )

    @classmethod
    def at(cls, home: str | Path) -> PAMService:
        return cls(PAMConfig.load(Path(home)))

    def initialize(self) -> None:
        self.config.initialize()
        self.store.initialize()

    def remember(
        self,
        content: str,
        *,
        name: str | None = None,
        memory_kind: MemoryKind = MemoryKind.SEMANTIC,
        scope: Scope | None = None,
        confidence: float = 0.8,
        sensitivity: Sensitivity = Sensitivity.NORMAL,
        evidence: Evidence | None = None,
        metadata: dict[str, Any] | None = None,
        conflict_key: str | None = None,
        activate: bool = True,
        deduplicate: bool = True,
        actor: str = "user",
    ) -> Asset:
        normalized = normalize_text(content)
        if not normalized:
            raise ValueError("memory content must not be empty")
        target_scope = scope or Scope()
        fingerprint = self._memory_fingerprint(normalized)
        normalized_conflict_key = normalize_text(conflict_key or "") or None
        evidence_ids = (evidence.id,) if evidence else ()
        asset = Asset(
            kind=AssetKind.MEMORY,
            subtype=memory_kind.value,
            name=name or self._memory_name(content),
            description=f"{memory_kind.value.title()} memory",
            content=content,
            status=AssetStatus.ACTIVE if activate else AssetStatus.CANDIDATE,
            scope=target_scope,
            confidence=confidence,
            sensitivity=sensitivity,
            evidence_ids=evidence_ids,
            metadata={
                **(metadata or {}),
                "fingerprint": fingerprint,
                "duplicate_count": 1,
                "auto_generated_name": name is None,
                **(
                    {"conflict_key": normalized_conflict_key}
                    if normalized_conflict_key
                    else {}
                ),
            },
        )
        if deduplicate:
            return self.store.remember_memory_atomic(asset, evidence=evidence, actor=actor)
        if evidence:
            self.store.save_evidence(evidence)
        return self.store.save_asset(asset, actor=actor)

    def revise_memory(
        self,
        asset_id: str,
        new_content: str,
        *,
        evidence: Evidence | None = None,
        confidence: float | None = None,
        reason: str = "",
        actor: str = "user",
    ) -> Asset:
        """Supersede a memory while preserving the old version as history."""
        current = self.store.get_asset(asset_id)
        if current.kind is not AssetKind.MEMORY:
            raise ValueError("only memory assets can be revised")
        if current.status is not AssetStatus.ACTIVE:
            raise InvalidTransitionError("only active memories can be revised")
        if normalize_text(new_content) == normalize_text(current.content):
            raise ValueError("new memory content must differ from the current content")
        auto_generated_name = bool(
            current.metadata.get(
                "auto_generated_name",
                current.name == self._memory_name(current.content),
            )
        )
        normalized = normalize_text(new_content)
        evidence_ids: tuple[str, ...] = ()
        if evidence:
            evidence_ids = (evidence.id,)
        replacement = Asset(
            kind=AssetKind.MEMORY,
            subtype=current.subtype or MemoryKind.SEMANTIC.value,
            name=(
                self._memory_name(new_content)
                if auto_generated_name
                else current.name
            ),
            description=current.description,
            content=new_content,
            status=AssetStatus.ACTIVE,
            scope=current.scope,
            confidence=confidence if confidence is not None else current.confidence,
            sensitivity=current.sensitivity,
            evidence_ids=evidence_ids,
            metadata={
                "supersedes": current.id,
                "revision_reason": reason,
                "fingerprint": self._memory_fingerprint(normalized),
                "duplicate_count": 1,
                "auto_generated_name": auto_generated_name,
                **(
                    {"conflict_key": current.metadata["conflict_key"]}
                    if current.metadata.get("conflict_key")
                    else {}
                ),
            },
        )
        archived = replace(
            current,
            status=AssetStatus.ARCHIVED,
            valid_until=replacement.valid_from,
            version=current.version + 1,
            updated_at=replacement.valid_from,
            metadata={
                **current.metadata,
                "superseded_by": replacement.id,
                "revision_reason": reason,
            },
        )
        return self.store.save_memory_revision(
            archived, replacement, evidence=evidence, actor=actor
        )

    def resolve_memory_conflict(
        self,
        candidate_id: str,
        active_id: str,
        *,
        reason: str = "",
        actor: str = "user",
    ) -> Asset:
        """Approve one conflict candidate as the replacement of one active memory."""
        candidate = self.store.get_asset(candidate_id)
        current = self.store.get_asset(active_id)
        if candidate.kind is not AssetKind.MEMORY or current.kind is not AssetKind.MEMORY:
            raise ValueError("conflict resolution requires two memory assets")
        if candidate.status is not AssetStatus.CANDIDATE:
            raise InvalidTransitionError("conflict replacement must be a candidate")
        if current.status is not AssetStatus.ACTIVE:
            raise InvalidTransitionError("conflict target must be active")
        conflicts = candidate.metadata.get("conflicts_with")
        if not isinstance(conflicts, list) or active_id not in conflicts:
            raise InvalidTransitionError("candidate does not conflict with the selected memory")
        if len(conflicts) != 1:
            raise InvalidTransitionError(
                "candidate conflicts with multiple active memories; archive duplicates first"
            )
        if candidate.scope.key() != current.scope.key():
            raise PermissionDeniedError("conflicting memories must have identical scopes")
        now = utc_now()
        replacement_metadata = {
            key: value
            for key, value in candidate.metadata.items()
            if key not in {"conflicts_with", "requires_review"}
        }
        replacement = replace(
            candidate,
            status=AssetStatus.ACTIVE,
            valid_from=now,
            valid_until=None,
            version=candidate.version + 1,
            updated_at=now,
            metadata={
                **replacement_metadata,
                "supersedes": current.id,
                "revision_reason": reason,
                "resolved_by": actor,
            },
        )
        archived = replace(
            current,
            status=AssetStatus.ARCHIVED,
            valid_until=now,
            version=current.version + 1,
            updated_at=now,
            metadata={
                **current.metadata,
                "superseded_by": replacement.id,
                "revision_reason": reason,
            },
        )
        return self.store.save_memory_revision(archived, replacement, actor=actor)

    def memory_history(self, asset_id: str) -> list[Asset]:
        """Return a supersession chain ordered from oldest to newest."""
        start = self.store.get_asset(asset_id)
        if start.kind is not AssetKind.MEMORY:
            raise ValueError("asset is not a memory")
        backward_seen: set[str] = {start.id}
        current = start
        while predecessor := current.metadata.get("supersedes"):
            if not isinstance(predecessor, str) or predecessor in backward_seen:
                break
            backward_seen.add(predecessor)
            current = self.store.get_asset(predecessor)
        history: list[Asset] = []
        forward_seen: set[str] = set()
        while current.id not in forward_seen:
            forward_seen.add(current.id)
            history.append(current)
            successor = current.metadata.get("superseded_by")
            if not isinstance(successor, str) or successor in forward_seen:
                break
            current = self.store.get_asset(successor)
        return history

    def create_role(
        self,
        name: str,
        instructions: str,
        *,
        scope: Scope | None = None,
        description: str = "",
        confidence: float = 0.7,
        evidence_ids: tuple[str, ...] = (),
        actor: str = "user",
    ) -> Asset:
        return self.store.save_asset(
            Asset(
                kind=AssetKind.ROLE,
                subtype="persona",
                name=name,
                description=description or f"Portable role: {name}",
                content=instructions,
                scope=scope or Scope(),
                confidence=confidence,
                evidence_ids=evidence_ids,
                metadata={"requires_approval": True},
            ),
            actor=actor,
        )

    def create_skill(
        self,
        name: str,
        instructions: str,
        *,
        scope: Scope | None = None,
        description: str = "",
        confidence: float = 0.7,
        evidence_ids: tuple[str, ...] = (),
        actor: str = "user",
    ) -> Asset:
        return self.store.save_asset(
            Asset(
                kind=AssetKind.SKILL,
                subtype="procedural",
                name=name,
                description=description or f"Portable skill: {name}",
                content=instructions,
                scope=scope or Scope(),
                confidence=confidence,
                evidence_ids=evidence_ids,
                metadata={
                    "requires_approval": True,
                    "prompt_injection_risk": assess_prompt_injection(instructions),
                },
            ),
            actor=actor,
        )

    def revise_skill(
        self,
        asset_id: str,
        instructions: str,
        *,
        reason: str = "",
        actor: str = "user",
        rollback_of: str | None = None,
    ) -> Asset:
        current = self.store.get_asset(asset_id)
        if current.kind is not AssetKind.SKILL or current.status is not AssetStatus.ACTIVE:
            raise InvalidTransitionError("only an active skill can be revised")
        if normalize_text(instructions) == normalize_text(current.content):
            raise ValueError("new skill content must differ from the current content")
        candidate = Asset(
            kind=AssetKind.SKILL,
            subtype=current.subtype,
            name=current.name,
            description=current.description,
            content=instructions,
            status=AssetStatus.CANDIDATE,
            scope=current.scope,
            confidence=current.confidence,
            sensitivity=current.sensitivity,
            evidence_ids=current.evidence_ids,
            metadata={
                **{
                    key: value
                    for key, value in current.metadata.items()
                    if key not in {"supersedes", "superseded_by"}
                },
                "proposed_supersedes": current.id,
                "revision_reason": reason,
                "requires_approval": True,
                "prompt_injection_risk": assess_prompt_injection(instructions),
                **({"rollback_of": rollback_of} if rollback_of else {}),
            },
        )
        return self.store.save_asset(candidate, actor=actor)

    def skill_diff(self, asset_id: str) -> dict[str, Any]:
        candidate = self.store.get_asset(asset_id)
        predecessor_id = candidate.metadata.get("proposed_supersedes")
        if candidate.kind is not AssetKind.SKILL or not isinstance(predecessor_id, str):
            raise ValueError("skill is not a revision candidate")
        predecessor = self.store.get_asset(predecessor_id)
        diff = "\n".join(
            difflib.unified_diff(
                predecessor.content.splitlines(),
                candidate.content.splitlines(),
                fromfile=f"{predecessor.id}@v{predecessor.version}",
                tofile=f"{candidate.id}@candidate",
                lineterm="",
            )
        )
        return {
            "candidate": candidate.to_dict(),
            "predecessor": predecessor.to_dict(),
            "diff": diff,
        }

    def skill_history(self, asset_id: str) -> list[Asset]:
        start = self.store.get_asset(asset_id)
        if start.kind is not AssetKind.SKILL:
            raise ValueError("asset is not a skill")
        current = start
        seen: set[str] = set()
        while isinstance(current.metadata.get("supersedes"), str):
            if current.id in seen:
                raise InvalidTransitionError("skill history contains a cycle")
            seen.add(current.id)
            current = self.store.get_asset(str(current.metadata["supersedes"]))
        history: list[Asset] = []
        seen.clear()
        while current.id not in seen:
            seen.add(current.id)
            history.append(current)
            successor = current.metadata.get("superseded_by")
            if not isinstance(successor, str):
                break
            current = self.store.get_asset(successor)
        return history

    def rollback_skill(
        self,
        active_id: str,
        historical_id: str,
        *,
        reason: str = "rollback",
        actor: str = "user",
    ) -> Asset:
        current = self.store.get_asset(active_id)
        historical = self.store.get_asset(historical_id)
        if current.kind is not AssetKind.SKILL or historical.kind is not AssetKind.SKILL:
            raise ValueError("rollback requires skill assets")
        if current.status is not AssetStatus.ACTIVE:
            raise InvalidTransitionError("rollback target must be the active skill")
        if historical.id not in {item.id for item in self.skill_history(current.id)}:
            raise InvalidTransitionError("rollback source is not in the skill history")
        return self.revise_skill(
            current.id,
            historical.content,
            reason=reason,
            actor=actor,
            rollback_of=historical.id,
        )

    def validate_skill(
        self,
        asset_id: str,
        validator: str,
        *,
        actor: str = "human-cli",
    ) -> Asset:
        """Run one administrator-allowlisted command and attach its result."""
        candidate = self.store.get_asset(asset_id)
        if candidate.kind is not AssetKind.SKILL or candidate.status is not AssetStatus.CANDIDATE:
            raise SkillValidationError("only a Skill candidate can be validated")
        command = self.config.validator_commands.get(validator)
        if command is None:
            raise SkillValidationError(f"validator is not configured: {validator}")
        cwd = self.config.project_path.resolve()
        if self.config.restrict_validation_to_project:
            repository = self.config.project_path.resolve()
            try:
                cwd.relative_to(repository)
            except ValueError as error:
                raise SkillValidationError("validator cwd must stay inside project_path") from error
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.config.validation_timeout_seconds,
                shell=False,
                check=False,
            )
            exit_code: int | None = completed.returncode
            stdout = completed.stdout[-self.config.validation_output_limit :]
            stderr = completed.stderr[-self.config.validation_output_limit :]
            passed = completed.returncode == 0
            timed_out = False
        except subprocess.TimeoutExpired as error:
            exit_code = None
            stdout = _excerpt(error.stdout, self.config.validation_output_limit)
            stderr = _excerpt(error.stderr, self.config.validation_output_limit)
            passed = False
            timed_out = True
        result = {
            "validator": validator,
            "command": list(command),
            "cwd": str(cwd),
            "exit_code": exit_code,
            "passed": passed,
            "timed_out": timed_out,
            "stdout": stdout,
            "stderr": stderr,
            "validated_at": utc_now(),
            "candidate_version": candidate.version,
            "content_sha256": hashlib.sha256(candidate.content.encode("utf-8")).hexdigest(),
            "actor": actor,
        }
        evidence = Evidence(
            source_type="skill-validation",
            source_ref=validator,
            excerpt=(stdout or stderr or "validator produced no output")[:1000],
            actor=actor,
            metadata=result,
        )
        self.store.save_evidence(evidence)
        updated = replace(
            candidate,
            evidence_ids=tuple(dict.fromkeys((*candidate.evidence_ids, evidence.id))),
            version=candidate.version + 1,
            updated_at=utc_now(),
            metadata={**candidate.metadata, "skill_validation": result},
        )
        self.store.save_asset_if_version(
            updated, expected_version=candidate.version, actor=actor
        )
        self.store.record_audit(
            "skill_validate",
            asset_id=updated.id,
            actor=actor,
            details={"validator": validator, "passed": passed, "exit_code": exit_code},
        )
        return updated

    def record_skill_replay(
        self,
        asset_id: str,
        *,
        passed: int,
        total: int,
        suite: str,
        notes: str = "",
        actor: str = "human-cli",
    ) -> Asset:
        candidate = self.store.get_asset(asset_id)
        if candidate.kind is not AssetKind.SKILL or candidate.status is not AssetStatus.CANDIDATE:
            raise ValueError("only a Skill candidate can receive replay results")
        if total < 1 or passed < 0 or passed > total:
            raise ValueError("replay counts require 0 <= passed <= total and total >= 1")
        rate = passed / total
        result = {
            "suite": suite,
            "passed": passed,
            "total": total,
            "success_rate": round(rate, 6),
            "required_rate": self.config.skill_replay_success_threshold,
            "accepted": rate >= self.config.skill_replay_success_threshold,
            "notes": notes,
            "recorded_at": utc_now(),
            "content_sha256": hashlib.sha256(candidate.content.encode("utf-8")).hexdigest(),
            "actor": actor,
        }
        updated = replace(
            candidate,
            version=candidate.version + 1,
            updated_at=utc_now(),
            metadata={**candidate.metadata, "skill_replay": result},
        )
        self.store.save_asset_if_version(
            updated, expected_version=candidate.version, actor=actor
        )
        self.store.record_audit(
            "skill_replay",
            asset_id=asset_id,
            actor=actor,
            details={"suite": suite, "success_rate": result["success_rate"]},
        )
        return updated

    def execute_skill_replay(
        self,
        asset_id: str,
        suite_path: str | Path,
        *,
        actor: str = "human-cli",
    ) -> Asset:
        candidate = self.store.get_asset(asset_id)
        if candidate.kind is not AssetKind.SKILL or candidate.status is not AssetStatus.CANDIDATE:
            raise ValueError("only a Skill candidate can be replayed")
        suite_file = Path(suite_path).expanduser().resolve()
        try:
            suite_file.relative_to(self.config.project_path.resolve())
        except ValueError as error:
            raise PermissionDeniedError("replay suite must stay inside project_path") from error
        suite, suite_sha256 = ReplaySuite.load(suite_file)
        cases = run_replay_suite(
            suite,
            cwd=self.config.project_path.resolve(),
            default_timeout=self.config.validation_timeout_seconds,
            output_limit=self.config.validation_output_limit,
        )
        passed = sum(item["passed"] is True for item in cases)
        total = len(cases)
        rate = passed / total
        result = {
            "suite": suite.name,
            "suite_path": str(suite_file),
            "suite_sha256": suite_sha256,
            "description": suite.description,
            "passed": passed,
            "total": total,
            "success_rate": round(rate, 6),
            "required_rate": self.config.skill_replay_success_threshold,
            "accepted": rate >= self.config.skill_replay_success_threshold,
            "cases": cases,
            "recorded_at": utc_now(),
            "content_sha256": hashlib.sha256(candidate.content.encode("utf-8")).hexdigest(),
            "actor": actor,
        }
        evidence = Evidence(
            source_type="skill-replay",
            source_ref=str(suite_file),
            excerpt=f"Replay {suite.name}: {passed}/{total} passed",
            actor=actor,
            metadata={
                "suite_sha256": suite_sha256,
                "success_rate": result["success_rate"],
                "accepted": result["accepted"],
            },
        )
        self.store.save_evidence(evidence)
        updated = replace(
            candidate,
            evidence_ids=tuple(dict.fromkeys((*candidate.evidence_ids, evidence.id))),
            version=candidate.version + 1,
            updated_at=utc_now(),
            metadata={**candidate.metadata, "skill_replay": result},
        )
        self.store.save_asset_if_version(
            updated, expected_version=candidate.version, actor=actor
        )
        self.store.record_audit(
            "skill_replay_execute",
            asset_id=asset_id,
            actor=actor,
            details={
                "suite": suite.name,
                "suite_sha256": suite_sha256,
                "passed": passed,
                "total": total,
            },
        )
        return updated

    def review_skill(self, asset_id: str) -> dict[str, Any]:
        asset = self.store.get_asset(asset_id)
        if asset.kind is not AssetKind.SKILL:
            raise ValueError("asset is not a skill")
        risk = asset.metadata.get("prompt_injection_risk")
        if not isinstance(risk, dict):
            risk = assess_prompt_injection(asset.content)
        return {
            "asset": asset.to_dict(),
            "diff": self.skill_diff(asset_id).get("diff", "")
            if isinstance(asset.metadata.get("proposed_supersedes"), str)
            else "",
            "validation": asset.metadata.get("skill_validation"),
            "replay": asset.metadata.get("skill_replay"),
            "risk": risk,
            "evidence": [
                self.store.get_evidence(item).to_dict() for item in asset.evidence_ids
            ],
        }

    def recall(
        self,
        query: str,
        *,
        kinds: list[AssetKind] | None = None,
        scope: Scope | None = None,
        limit: int = 10,
        include_candidates: bool = False,
        as_of: str | None = None,
        include_history: bool = False,
        metadata: dict[str, Any] | None = None,
        explain: bool = False,
    ) -> list[SearchResult]:
        statuses = [AssetStatus.ACTIVE]
        if include_candidates:
            statuses.append(AssetStatus.CANDIDATE)
        if include_history:
            statuses.append(AssetStatus.ARCHIVED)
        results = self.store.search(
            query,
            kinds=kinds,
            statuses=statuses,
            scope=scope,
            limit=(max(limit * 5, 50) if self.embedding_provider else limit),
            as_of=as_of,
            include_expired=include_history and as_of is None,
            metadata=metadata,
            explain=explain,
        )
        if self.embedding_provider is None or not query.strip():
            return results
        candidate_assets = self.store.list_assets(
            kinds=kinds,
            statuses=statuses,
            scope=scope,
            limit=max(limit * 10, 100),
        )
        if metadata:
            candidate_assets = [
                asset
                for asset in candidate_assets
                if all(asset.metadata.get(key) == value for key, value in metadata.items())
            ]
        by_id = {result.asset.id: result for result in results}
        candidate_time = as_of or utc_now()
        for asset in candidate_assets:
            if asset.id in by_id:
                continue
            if not (include_history and as_of is None) and not (
                asset.valid_from <= candidate_time
                and (asset.valid_until is None or asset.valid_until > candidate_time)
            ):
                continue
            by_id[asset.id] = SearchResult(
                asset=asset,
                score=0.0,
                matched_by="embedding",
                explanation={"semantic_candidate": True} if explain else None,
            )
        query_vector = self.embedding_provider.embed(query)
        keyword_weight = self.config.hybrid_keyword_weight
        embedding_weight = self.config.hybrid_embedding_weight
        total_weight = keyword_weight + embedding_weight
        reranked: list[SearchResult] = []
        for result in by_id.values():
            asset = result.asset
            vector = self._asset_embedding(asset)
            semantic = cosine_similarity(query_vector, vector)
            score = (keyword_weight * result.score + embedding_weight * semantic) / total_weight
            explanation = dict(result.explanation or {}) if explain else None
            if explanation is not None:
                explanation["hybrid"] = {
                    "provider": self.embedding_provider.name,
                    "keyword_score": result.score,
                    "embedding_score": round(semantic, 6),
                    "keyword_weight": keyword_weight,
                    "embedding_weight": embedding_weight,
                }
            reranked.append(
                SearchResult(
                    asset=asset,
                    score=round(score, 6),
                    matched_by=f"hybrid:{result.matched_by}",
                    explanation=explanation,
                )
            )
        return sorted(reranked, key=lambda item: item.score, reverse=True)[:limit]

    def rebuild_embeddings(
        self,
        *,
        scope: Scope | None = None,
        include_history: bool = False,
    ) -> dict[str, Any]:
        if self.embedding_provider is None:
            raise ValueError("embedding rebuild requires retrieval_mode=hybrid")
        if not isinstance(self.store, EmbeddingCacheStore):
            raise NotImplementedError("the configured Store does not support embedding cache")
        statuses = [AssetStatus.ACTIVE, AssetStatus.CANDIDATE]
        if include_history:
            statuses.extend((AssetStatus.ARCHIVED, AssetStatus.REJECTED))
        assets = self._list_all_assets(statuses=statuses, scope=scope)
        cached_assets = self._list_all_assets(scope=scope)
        provider = self._embedding_cache_key()
        cleared = self.store.clear_embeddings(
            provider=provider,
            asset_ids=[asset.id for asset in cached_assets],
        )
        for asset in assets:
            self._asset_embedding(asset)
        return {
            "provider": provider,
            "cleared": cleared,
            "rebuilt": len(assets),
            "include_history": include_history,
        }

    def feedback(self, feedback: Feedback) -> Feedback:
        return self.store.save_feedback(feedback)

    def conflicts(self, *, scope: Scope | None = None, limit: int = 100) -> list[Asset]:
        candidates = self.store.list_assets(
            kinds=[AssetKind.MEMORY],
            statuses=[AssetStatus.CANDIDATE],
            scope=scope,
            limit=limit,
        )
        return [asset for asset in candidates if asset.metadata.get("conflicts_with")]

    def distill_candidates(self, *, actor: str = "distiller") -> list[Asset]:
        feedback = self.store.list_feedback(limit=1000)
        existing = self.store.list_assets(
            kinds=[AssetKind.SKILL],
            statuses=[AssetStatus.CANDIDATE, AssetStatus.ACTIVE],
            limit=1000,
        )
        existing_by_key: dict[tuple[Any, str], Asset] = {}
        for item in existing:
            if not item.metadata.get("task_key"):
                continue
            key = (item.metadata.get("task_key"), item.scope.key())
            selected = existing_by_key.get(key)
            if selected is None or item.status is AssetStatus.CANDIDATE:
                existing_by_key[key] = item
        created: list[Asset] = []
        for candidate in self.distiller.distill(feedback):
            key = (candidate.metadata.get("task_key"), candidate.scope.key())
            existing_asset = existing_by_key.get(key)
            if existing_asset is None:
                created.append(self.store.save_asset(candidate, actor=actor))
                existing_by_key[key] = candidate
                continue
            if existing_asset.status is AssetStatus.CANDIDATE:
                continue
            if normalize_text(existing_asset.content) == normalize_text(candidate.content):
                continue
            revision = replace(
                candidate,
                name=existing_asset.name,
                metadata={
                    **candidate.metadata,
                    "proposed_supersedes": existing_asset.id,
                    "revision_reason": "new feedback changed the distilled workflow",
                },
            )
            created.append(self.store.save_asset(revision, actor=actor))
            existing_by_key[key] = revision
        return created

    def transition(
        self,
        asset_id: str,
        status: AssetStatus,
        *,
        approved: bool = False,
        actor: str = "user",
        validation_override: bool = False,
        override_reason: str = "",
    ) -> Asset:
        current = self.store.get_asset(asset_id)
        if status not in ALLOWED_TRANSITIONS[current.status]:
            raise InvalidTransitionError(
                f"cannot transition {current.status.value} to {status.value}"
            )
        if (
            status is AssetStatus.ACTIVE
            and current.kind is AssetKind.MEMORY
            and current.metadata.get("superseded_by")
        ):
            raise InvalidTransitionError("a superseded memory cannot be reactivated")
        if (
            status is AssetStatus.ACTIVE
            and current.kind is AssetKind.MEMORY
            and current.metadata.get("conflicts_with")
        ):
            raise InvalidTransitionError(
                "a conflicting memory candidate must be resolved, not promoted"
            )
        if (
            status is AssetStatus.ACTIVE
            and current.kind in {AssetKind.ROLE, AssetKind.SKILL}
            and self.config.require_promotion_approval
            and not approved
        ):
            raise PermissionDeniedError("role and skill promotion requires explicit approval")
        if status is AssetStatus.ACTIVE and current.kind is AssetKind.SKILL:
            if validation_override and not override_reason.strip():
                raise PermissionDeniedError("validation override requires a reason")
            risk = current.metadata.get("prompt_injection_risk")
            if not isinstance(risk, dict):
                risk = assess_prompt_injection(current.content)
            risk_score = risk.get("score", 0.0)
            if (
                isinstance(risk_score, (int, float))
                and risk_score >= self.config.prompt_injection_block_threshold
                and not validation_override
            ):
                raise PermissionDeniedError(
                    "skill promotion blocked by prompt-injection risk; reviewed override required"
                )
            replay = current.metadata.get("skill_replay")
            replay_valid = (
                isinstance(replay, dict)
                and replay.get("accepted") is True
                and replay.get("content_sha256")
                == hashlib.sha256(current.content.encode("utf-8")).hexdigest()
            )
            if self.config.require_skill_replay and not replay_valid and not validation_override:
                raise PermissionDeniedError("skill promotion requires an accepted replay result")
            validation = current.metadata.get("skill_validation")
            valid_result = (
                isinstance(validation, dict)
                and validation.get("passed") is True
                and validation.get("candidate_version") in {current.version, current.version - 1}
                and validation.get("content_sha256")
                == hashlib.sha256(current.content.encode("utf-8")).hexdigest()
            )
            if self.config.require_skill_validation and not valid_result:
                if not validation_override:
                    raise PermissionDeniedError("skill promotion requires a passed validation")
        predecessor_id = current.metadata.get("proposed_supersedes")
        if (
            status is AssetStatus.ACTIVE
            and current.kind is AssetKind.SKILL
            and isinstance(predecessor_id, str)
        ):
            predecessor = self.store.get_asset(predecessor_id)
            if predecessor.status is not AssetStatus.ACTIVE:
                raise InvalidTransitionError("skill predecessor is no longer active")
            now = utc_now()
            metadata = dict(current.metadata)
            metadata.pop("proposed_supersedes", None)
            replacement = replace(
                current,
                status=AssetStatus.ACTIVE,
                version=current.version + 1,
                valid_from=now,
                updated_at=now,
                metadata={
                    **metadata,
                    "supersedes": predecessor.id,
                    "approved": approved,
                    "last_transition_actor": actor,
                    **(
                        {"validation_override": {"reason": override_reason, "actor": actor}}
                        if validation_override
                        else {}
                    ),
                },
            )
            archived = replace(
                predecessor,
                status=AssetStatus.ARCHIVED,
                valid_until=now,
                version=predecessor.version + 1,
                updated_at=now,
                metadata={**predecessor.metadata, "superseded_by": replacement.id},
            )
            result = self.store.save_asset_revision(archived, replacement, actor=actor)
            if validation_override:
                self._record_skill_override(result.id, actor, override_reason)
            return result
        promoted = replace(
            current,
            status=status,
            version=current.version + 1,
            updated_at=utc_now(),
            metadata={
                **current.metadata,
                "last_transition_actor": actor,
                "approved": approved,
                **(
                    {"validation_override": {"reason": override_reason, "actor": actor}}
                    if validation_override
                    else {}
                ),
            },
        )
        result = self.store.save_asset_if_version(
            promoted, expected_version=current.version, actor=actor
        )
        if status is AssetStatus.ACTIVE and current.kind is AssetKind.SKILL and validation_override:
            self._record_skill_override(result.id, actor, override_reason)
        return result

    def _list_all_assets(
        self,
        *,
        statuses: list[AssetStatus] | None = None,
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

    def _record_skill_override(self, asset_id: str, actor: str, reason: str) -> None:
        self.store.record_audit(
            "skill_governance_override",
            asset_id=asset_id,
            actor=actor,
            details={"reason": reason},
        )
        if self.config.require_skill_validation:
            self.store.record_audit(
                "skill_validation_override",
                asset_id=asset_id,
                actor=actor,
                details={"reason": reason},
            )

    def forget(self, asset_id: str, *, actor: str = "user") -> None:
        self.store.delete_asset(asset_id, actor=actor)

    def _embedding_cache_key(self) -> str:
        assert self.embedding_provider is not None
        return f"{self.embedding_provider.name}:{self.embedding_provider.dimensions}"

    def _asset_embedding(self, asset: Asset) -> tuple[float, ...]:
        assert self.embedding_provider is not None
        text = f"{asset.name}\n{asset.description}\n{asset.content}"
        content_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
        provider = self._embedding_cache_key()
        if isinstance(self.store, EmbeddingCacheStore):
            cached = self.store.get_embedding(asset.id, provider, content_sha256)
            if cached is not None:
                return cached
        vector = tuple(float(item) for item in self.embedding_provider.embed(text))
        if isinstance(self.store, EmbeddingCacheStore):
            self.store.save_embedding(asset.id, provider, content_sha256, vector)
        return vector

    def retention(self, *, apply: bool = False, actor: str = "human-cli") -> dict[str, Any]:
        if not isinstance(self.store, DataGovernanceStore):
            raise NotImplementedError("the configured Store does not support retention")
        now = datetime.now(UTC)

        def cutoff(days: int) -> str | None:
            return (now - timedelta(days=days)).isoformat() if days > 0 else None

        result = self.store.retention(
            archived_before=cutoff(self.config.retention_archived_days),
            rejected_before=cutoff(self.config.retention_rejected_days),
            feedback_before=cutoff(self.config.retention_feedback_days),
            audit_before=cutoff(self.config.retention_audit_days),
            apply=apply,
            actor=actor,
        )
        backup_dir = self.config.database_path.parent / "backups"
        backup_cutoff = now - timedelta(days=self.config.retention_backup_days)
        backups = sorted(
            path
            for path in backup_dir.glob("*.db")
            if self.config.retention_backup_days > 0
            and datetime.fromtimestamp(path.stat().st_mtime, UTC) < backup_cutoff
        ) if backup_dir.exists() else []
        if apply:
            for path in backups:
                path.unlink()
        result["backup_count"] = len(backups)
        result["backups"] = [str(path) for path in backups]
        return result

    @staticmethod
    def _memory_name(content: str) -> str:
        compact = " ".join(content.split())
        return compact[:72] + ("…" if len(compact) > 72 else "")

    @staticmethod
    def _memory_fingerprint(normalized_content: str) -> str:
        return hashlib.sha256(normalized_content.encode("utf-8")).hexdigest()


def _excerpt(value: str | bytes | None, limit: int) -> str:
    if value is None:
        return ""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    return text[-limit:]
