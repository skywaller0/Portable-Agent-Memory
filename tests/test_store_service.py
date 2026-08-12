from __future__ import annotations

import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pam.config import PAMConfig
from pam.errors import InvalidTransitionError, PermissionDeniedError
from pam.models import AssetKind, AssetStatus, Evidence, Feedback, MemoryKind, Scope
from pam.service import PAMService


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name)
        self.service = PAMService(PAMConfig.defaults(self.home))
        self.service.initialize()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_scope_isolation_and_recall(self) -> None:
        self.service.remember(
            "Alice prefers Python", scope=Scope(user_id="alice"), memory_kind=MemoryKind.PREFERENCE
        )
        self.service.remember(
            "Bob prefers Go", scope=Scope(user_id="bob"), memory_kind=MemoryKind.PREFERENCE
        )
        alice = self.service.recall("Python", scope=Scope(user_id="alice"))
        leaked = self.service.recall("Python", scope=Scope(user_id="bob"))
        self.assertEqual(len(alice), 1)
        self.assertEqual(leaked, [])

    def test_parent_scope_is_visible_but_child_scope_does_not_leak(self) -> None:
        self.service.remember("Alice prefers concise answers", scope=Scope(user_id="alice"))
        self.service.remember(
            "Project alpha uses FastAPI", scope=Scope(user_id="alice", project_id="alpha")
        )
        inherited = self.service.recall(
            "concise", scope=Scope(user_id="alice", project_id="alpha")
        )
        leaked = self.service.recall(
            "FastAPI", scope=Scope(user_id="alice", project_id="beta")
        )
        self.assertEqual(len(inherited), 1)
        self.assertEqual(leaked, [])

    def test_cjk_substring_recall(self) -> None:
        self.service.remember("用户喜欢简洁回答", scope=Scope(user_id="alice"))
        results = self.service.recall("简洁", scope=Scope(user_id="alice"))
        self.assertEqual(len(results), 1)
        self.assertIn(results[0].matched_by, {"fts5", "substring"})

    def test_duplicate_memory_merges_evidence_and_versions(self) -> None:
        scope = Scope(user_id="alice", project_id="pam")
        first = self.service.remember("  Prefers Python  ", scope=scope, confidence=0.7)
        second = self.service.remember("prefers python", scope=scope, confidence=0.9)
        self.assertEqual(first.id, second.id)
        self.assertEqual(second.version, 2)
        self.assertEqual(second.confidence, 0.9)
        self.assertEqual(second.metadata["duplicate_count"], 2)
        memories = self.service.store.list_assets(kinds=[AssetKind.MEMORY], scope=scope)
        self.assertEqual(len(memories), 1)

    def test_legacy_memory_without_fingerprint_is_deduplicated(self) -> None:
        scope = Scope(project_id="legacy")
        memory = self.service.remember("Legacy fact", scope=scope)
        legacy = replace(memory, metadata={}, version=memory.version + 1)
        self.service.store.save_asset(legacy)
        duplicate = self.service.remember(" legacy fact ", scope=scope)
        self.assertEqual(duplicate.id, memory.id)
        self.assertIn("fingerprint", duplicate.metadata)

    def test_memory_revision_preserves_history_and_current_recall(self) -> None:
        scope = Scope(user_id="alice")
        old = self.service.remember("Alice uses Java", scope=scope)
        new = self.service.revise_memory(
            old.id,
            "Alice now uses Python",
            reason="The user changed their primary language",
        )
        self.assertNotEqual(old.id, new.id)
        self.assertEqual(self.service.store.get_asset(old.id).status, AssetStatus.ARCHIVED)
        self.assertEqual(
            self.service.memory_history(new.id),
            [self.service.store.get_asset(old.id), new],
        )
        self.assertEqual(self.service.recall("Java", scope=scope), [])
        current = self.service.recall("Python", scope=scope)
        self.assertEqual([item.asset.id for item in current], [new.id])
        history_results = self.service.recall(
            "Alice uses", scope=scope, include_history=True
        )
        self.assertEqual({item.asset.id for item in history_results}, {old.id, new.id})

    def test_memory_revision_rejects_unchanged_content(self) -> None:
        memory = self.service.remember("Alice uses Python")
        with self.assertRaisesRegex(ValueError, "must differ"):
            self.service.revise_memory(memory.id, "  alice uses python  ")
        unchanged = self.service.store.get_asset(memory.id)
        self.assertEqual(unchanged.status, AssetStatus.ACTIVE)
        self.assertNotIn("supersedes", unchanged.metadata)

    def test_revision_does_not_reuse_an_unrelated_duplicate(self) -> None:
        scope = Scope(user_id="alice")
        target = self.service.remember("Primary language is Java", scope=scope)
        existing = self.service.remember("Primary language is Python", scope=scope)
        revised = self.service.revise_memory(target.id, "Primary language is Python")
        self.assertNotEqual(revised.id, existing.id)
        self.assertEqual(revised.metadata["supersedes"], target.id)
        self.assertEqual(self.service.memory_history(revised.id)[-1].id, revised.id)

    def test_superseded_memory_cannot_be_reactivated(self) -> None:
        old = self.service.remember("Primary language is Java")
        self.service.revise_memory(old.id, "Primary language is Python")
        with self.assertRaisesRegex(InvalidTransitionError, "superseded"):
            self.service.transition(old.id, AssetStatus.ACTIVE)

    def test_expired_memory_is_not_recalled(self) -> None:
        asset = self.service.remember("Temporary launch date")
        expired = replace(
            asset,
            valid_until=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
            version=asset.version + 1,
        )
        self.service.store.save_asset(expired)
        self.assertEqual(self.service.recall("launch date"), [])

    def test_search_prefers_exact_scope_and_confidence(self) -> None:
        broad = self.service.remember(
            "Run tests before merging", scope=Scope(user_id="alice"), confidence=0.95
        )
        exact = self.service.remember(
            "Run tests before merging",
            scope=Scope(user_id="alice", project_id="pam"),
            confidence=0.8,
        )
        results = self.service.recall(
            "run tests merging", scope=Scope(user_id="alice", project_id="pam")
        )
        self.assertEqual({item.asset.id for item in results}, {broad.id, exact.id})
        self.assertEqual(results[0].asset.id, exact.id)

    def test_conflict_key_creates_reviewable_candidate(self) -> None:
        scope = Scope(user_id="alice")
        active = self.service.remember(
            "Primary language is Java",
            scope=scope,
            conflict_key="primary-language",
        )
        candidate = self.service.remember(
            "Primary language is Python",
            scope=scope,
            conflict_key="primary-language",
        )
        self.assertEqual(active.status, AssetStatus.ACTIVE)
        self.assertEqual(candidate.status, AssetStatus.CANDIDATE)
        self.assertEqual(candidate.metadata["conflicts_with"], [active.id])
        with self.assertRaisesRegex(InvalidTransitionError, "resolved"):
            self.service.transition(candidate.id, AssetStatus.ACTIVE)

    def test_resolve_conflict_creates_revision_chain(self) -> None:
        scope = Scope(project_id="pam")
        active = self.service.remember(
            "Runtime is Python 3.11", scope=scope, conflict_key="python-runtime"
        )
        candidate = self.service.remember(
            "Runtime is Python 3.12", scope=scope, conflict_key="python-runtime"
        )
        resolved = self.service.resolve_memory_conflict(
            candidate.id, active.id, reason="runtime upgraded"
        )
        self.assertEqual(resolved.status, AssetStatus.ACTIVE)
        self.assertEqual(resolved.metadata["supersedes"], active.id)
        self.assertNotIn("conflicts_with", resolved.metadata)
        self.assertEqual(
            [item.id for item in self.service.memory_history(resolved.id)],
            [active.id, candidate.id],
        )

    def test_concurrent_duplicate_memory_is_atomic(self) -> None:
        scope = Scope(project_id="concurrent")
        barrier = threading.Barrier(8)

        def remember(index: int) -> str:
            barrier.wait()
            return self.service.remember(
                "The API uses FastAPI",
                scope=scope,
                evidence=Evidence(
                    source_type="test", source_ref=f"run-{index}", excerpt="FastAPI"
                ),
            ).id

        with ThreadPoolExecutor(max_workers=8) as executor:
            identifiers = list(executor.map(remember, range(8)))
        self.assertEqual(len(set(identifiers)), 1)
        stored = self.service.store.get_asset(identifiers[0])
        self.assertEqual(stored.metadata["duplicate_count"], 8)
        self.assertEqual(len(stored.evidence_ids), 8)

    def test_role_requires_explicit_promotion(self) -> None:
        role = self.service.create_role("reviewer", "Always run tests.")
        with self.assertRaises(PermissionDeniedError):
            self.service.transition(role.id, AssetStatus.ACTIVE)
        active = self.service.transition(role.id, AssetStatus.ACTIVE, approved=True)
        self.assertEqual(active.status, AssetStatus.ACTIVE)
        self.assertEqual(active.version, 2)

    def test_skill_revision_diff_history_and_rollback(self) -> None:
        skill = self.service.create_skill("review", "1. Read code\n2. Run tests")
        active = self.service.transition(skill.id, AssetStatus.ACTIVE, approved=True)
        candidate = self.service.revise_skill(
            active.id,
            "1. Read code\n2. Check security\n3. Run tests",
            reason="add security review",
        )
        diff = self.service.skill_diff(candidate.id)
        self.assertIn("+2. Check security", diff["diff"])
        revised = self.service.transition(candidate.id, AssetStatus.ACTIVE, approved=True)
        self.assertEqual(
            [item.id for item in self.service.skill_history(revised.id)],
            [active.id, revised.id],
        )
        rollback = self.service.rollback_skill(revised.id, active.id)
        self.assertEqual(rollback.status, AssetStatus.CANDIDATE)
        self.assertEqual(rollback.metadata["rollback_of"], active.id)

    def test_failed_feedback_is_rendered_as_skill_anti_pattern(self) -> None:
        for index in range(3):
            self.service.feedback(
                Feedback(
                    run_id=f"success-{index}",
                    task_key="deploy-api",
                    outcome="success",
                    trace=({"action": "run tests"},),
                )
            )
        self.service.feedback(
            Feedback(
                run_id="failure-1",
                task_key="deploy-api",
                outcome="failure",
                notes="Do not deploy before tests pass",
            )
        )
        candidate = self.service.distill_candidates()[0]
        self.assertIn("Avoid from failed runs", candidate.content)
        self.assertIn("Do not deploy before tests pass", candidate.content)

    def test_distillation_deduplicates_candidates(self) -> None:
        for index in range(3):
            self.service.feedback(
                Feedback(
                    run_id=f"run_{index}",
                    task_key="debug fastapi",
                    outcome="success",
                    score=0.9,
                    scope=Scope(project_id="api"),
                    trace=(
                        {"action": "inspect logs"},
                        {"action": "run tests"},
                    ),
                )
            )
        created = self.service.distill_candidates()
        duplicate = self.service.distill_candidates()
        self.assertEqual(len(created), 1)
        self.assertEqual(duplicate, [])
        self.assertEqual(created[0].kind, AssetKind.SKILL)
        self.assertIn("inspect logs", created[0].content)

    def test_forget_removes_from_retrieval(self) -> None:
        asset = self.service.remember("temporary fact")
        self.service.forget(asset.id)
        self.assertEqual(self.service.recall("temporary"), [])


if __name__ == "__main__":
    unittest.main()
