from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import ClassVar

from pam.config import PAMConfig
from pam.errors import AssetNotFoundError, InvalidTransitionError, PermissionDeniedError
from pam.models import AssetStatus, Scope
from pam.replay import ReplaySuite, run_replay_suite
from pam.service import PAMService


class CountingEmbeddingProvider:
    name = "counting"
    dimensions = 64

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, text: str) -> tuple[float, ...]:
        self.calls += 1
        vector = [0.0] * self.dimensions
        vector[len(text) % self.dimensions] = 1.0
        return tuple(vector)


class LocalCoreTests(unittest.TestCase):
    temporary: ClassVar[tempfile.TemporaryDirectory[str]]

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.home = self.root / ".pam"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_embedding_cache_hits_invalidates_and_rebuilds_one_scope(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.retrieval_mode = "hybrid"
        provider = CountingEmbeddingProvider()
        service = PAMService(config, embedding_provider=provider)
        service.initialize()
        first = service.remember("Alpha uses Python", scope=Scope(project_id="alpha"))
        second = service.remember("Beta uses Go", scope=Scope(project_id="beta"))

        service.recall("Python", scope=Scope(project_id="alpha"))
        self.assertEqual(provider.calls, 2)
        service.recall("Python", scope=Scope(project_id="alpha"))
        self.assertEqual(provider.calls, 3)

        changed = replace(first, content="Alpha uses Rust", version=first.version + 1)
        service.store.save_asset(changed)
        service.recall("Rust", scope=Scope(project_id="alpha"))
        self.assertEqual(provider.calls, 5)
        service.recall("Go", scope=Scope(project_id="beta"))
        self.assertEqual(service.store.stats()["embedding_count"], 2)

        historical = service.remember("Old cached value", scope=Scope(project_id="alpha"))
        service.recall("Old", scope=Scope(project_id="alpha"))
        service.store.save_asset(
            replace(
                historical,
                status=AssetStatus.ARCHIVED,
                version=historical.version + 1,
            )
        )
        self.assertEqual(service.store.stats()["embedding_count"], 3)

        before = provider.calls
        result = service.rebuild_embeddings(scope=Scope(project_id="alpha"))
        self.assertEqual(result["cleared"], 2)
        self.assertEqual(result["rebuilt"], 1)
        self.assertEqual(provider.calls, before + 1)
        self.assertEqual(service.store.stats()["embedding_count"], 2)

        service.forget(second.id)
        self.assertEqual(service.store.stats()["embedding_count"], 1)

        scoped = service.remember("Scoped cache", scope=Scope(project_id="cleanup"))
        service.recall("Scoped", scope=Scope(project_id="cleanup"))
        self.assertEqual(service.store.stats()["embedding_count"], 2)
        service.store.scope_delete(
            Scope(project_id="cleanup"), apply=True, actor="test"
        )
        self.assertEqual(service.store.stats()["embedding_count"], 1)
        with self.assertRaises(AssetNotFoundError):
            service.store.get_asset(scoped.id)

    def test_backup_verify_restore_and_protection_backup(self) -> None:
        service = PAMService(PAMConfig.defaults(self.home))
        service.initialize()
        retained = service.remember("Retained before backup")
        backup = service.store.backup(label="checkpoint")
        removed = service.remember("Created after backup")

        report = service.store.verify_backup(backup)
        self.assertTrue(report["valid"])
        self.assertEqual(report["schema_version"], service.store.schema_version())
        restored = service.store.restore_backup(backup, actor="test")
        self.assertEqual(service.store.get_asset(retained.id).id, retained.id)
        with self.assertRaises(AssetNotFoundError):
            service.store.get_asset(removed.id)
        protection = Path(str(restored["pre_restore_backup"]))
        self.assertTrue(protection.is_file())
        self.assertTrue(service.store.verify_backup(protection)["valid"])
        self.assertTrue(service.store.list_audit(action="restore"))

        corrupt = self.home / "backups" / "corrupt.db"
        corrupt.write_bytes(b"not sqlite")
        self.assertFalse(service.store.verify_backup(corrupt)["valid"])
        outside = self.root / "outside.db"
        outside.write_bytes(backup.read_bytes())
        with self.assertRaisesRegex(ValueError, "backups directory"):
            service.store.verify_backup(outside)
        with self.assertRaises(ValueError):
            service.store.backup(label="part/../../outside")

        invalid = service.store.backup(label="semantic-invalid")
        connection = sqlite3.connect(invalid)
        try:
            connection.execute(
                "UPDATE assets SET evidence_json = ? WHERE id = ?",
                ('["ev_missing"]', retained.id),
            )
            connection.commit()
        finally:
            connection.close()
        invalid_report = service.store.verify_backup(invalid)
        self.assertFalse(invalid_report["valid"])
        before_restore = service.store.get_asset(retained.id)
        with self.assertRaisesRegex(ValueError, "backup validation failed"):
            service.store.restore_backup(invalid, actor="test")
        self.assertEqual(service.store.get_asset(retained.id).version, before_restore.version)

    def test_lifecycle_transition_is_compare_and_swap(self) -> None:
        service = PAMService(PAMConfig.defaults(self.home))
        service.initialize()
        candidate = service.create_role("race", "race test")
        barrier = threading.Barrier(2)
        results: list[str] = []
        errors: list[type[Exception]] = []

        def worker(status: AssetStatus) -> None:
            worker_service = PAMService(PAMConfig.load(self.home))
            worker_service.initialize()
            original = worker_service.store.get_asset

            def delayed(asset_id: str):
                value = original(asset_id)
                barrier.wait()
                return value

            worker_service.store.get_asset = delayed  # type: ignore[method-assign]
            try:
                results.append(
                    worker_service.transition(
                        candidate.id, status, approved=True, actor=status.value
                    ).status.value
                )
            except Exception as error:
                errors.append(type(error))

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(worker, AssetStatus.ACTIVE),
                executor.submit(worker, AssetStatus.REJECTED),
            ]
            for future in futures:
                future.result()
        self.assertEqual(len(results), 1)
        self.assertEqual(errors, [InvalidTransitionError])

    def test_executable_replay_records_details_and_stale_result_blocks_promotion(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.project_path = self.root
        config.require_skill_replay = True
        service = PAMService(config)
        service.initialize()
        skill = service.create_skill("local-check", "Run the verified local procedure")
        suite_path = self.root / "replay.json"
        suite_path.write_text(
            json.dumps(
                {
                    "version": "1.0",
                    "name": "local-checks",
                    "cases": [
                        {
                            "name": "passes",
                            "command": [sys.executable, "-c", "print('ready')"],
                            "stdout_contains": ["ready"],
                        },
                        {
                            "name": "assertion-fails",
                            "command": [sys.executable, "-c", "print('actual')"],
                            "stdout_contains": ["expected"],
                        },
                        {
                            "name": "missing-command",
                            "command": [str(self.root / "missing-executable")],
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        replayed = service.execute_skill_replay(skill.id, suite_path, actor="test")
        replay = replayed.metadata["skill_replay"]
        self.assertEqual((replay["passed"], replay["total"]), (1, 3))
        self.assertFalse(replay["accepted"])
        self.assertEqual(len(replay["cases"]), 3)
        self.assertTrue(service.store.list_audit(action="skill_replay_execute"))

        passing = json.loads(suite_path.read_text(encoding="utf-8"))
        passing["cases"] = passing["cases"][:1]
        suite_path.write_text(json.dumps(passing), encoding="utf-8")
        replayed = service.execute_skill_replay(skill.id, suite_path, actor="test")
        self.assertTrue(replayed.metadata["skill_replay"]["accepted"])
        stale = replace(
            replayed,
            content="Changed after replay",
            version=replayed.version + 1,
        )
        service.store.save_asset(stale)
        with self.assertRaisesRegex(PermissionDeniedError, "accepted replay"):
            service.transition(stale.id, AssetStatus.ACTIVE, approved=True)

    def test_replay_schema_validation_and_timeout(self) -> None:
        duplicate = self.root / "duplicate.json"
        duplicate.write_text(
            json.dumps(
                {
                    "name": "invalid",
                    "cases": [
                        {"name": "same", "command": [sys.executable, "-c", "pass"]},
                        {"name": "same", "command": [sys.executable, "-c", "pass"]},
                    ],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "unique"):
            ReplaySuite.load(duplicate)

        timeout = self.root / "timeout.json"
        timeout.write_text(
            json.dumps(
                {
                    "name": "timeout",
                    "cases": [
                        {
                            "name": "slow",
                            "command": [sys.executable, "-c", "import time; time.sleep(3)"],
                            "timeout_seconds": 1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        suite, _ = ReplaySuite.load(timeout)
        result = run_replay_suite(suite, cwd=self.root, default_timeout=5, output_limit=100)
        self.assertTrue(result[0]["timed_out"])

    def test_replay_suite_must_stay_in_project(self) -> None:
        project = self.root / "project"
        project.mkdir()
        config = PAMConfig.defaults(self.home)
        config.project_path = project
        service = PAMService(config)
        service.initialize()
        skill = service.create_skill("contained", "Only project-local replay files")
        outside = self.root / "outside.json"
        outside.write_text(
            json.dumps(
                {
                    "name": "outside",
                    "cases": [{"name": "pass", "command": [sys.executable, "-c", "pass"]}],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(PermissionDeniedError, "project_path"):
            service.execute_skill_replay(skill.id, outside)


if __name__ == "__main__":
    unittest.main()
