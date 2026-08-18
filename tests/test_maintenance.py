from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pam.config import PAMConfig
from pam.models import Evidence, Scope
from pam.service import PAMService
from pam.store import SCHEMA_VERSION


class MaintenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / ".pam"
        self.service = PAMService(PAMConfig.defaults(self.home))
        self.service.initialize()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_schema_migration_creates_local_backup_and_indexes(self) -> None:
        with self.service.store.connect() as connection:
            connection.execute("UPDATE schema_meta SET version = 1")
            connection.execute("DROP INDEX IF EXISTS idx_assets_updated_at")
        result = self.service.store.migrate()
        self.assertTrue(result["migrated"])
        self.assertEqual(result["from"], 1)
        self.assertEqual(result["to"], SCHEMA_VERSION)
        backup = Path(str(result["backup"]))
        self.assertTrue(backup.is_file())
        self.assertTrue(backup.is_relative_to(self.home))
        with closing(sqlite3.connect(self.service.store.path)) as connection:
            indexes = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )}
        self.assertIn("idx_assets_updated_at", indexes)

    def test_static_schema_v1_fixture_migrates_without_data_loss(self) -> None:
        fixture_home = Path(self.temporary.name) / "fixture-home"
        fixture_home.mkdir()
        database = fixture_home / "pam.db"
        sql = (Path(__file__).parent / "fixtures" / "schema_v1.sql").read_text("utf-8")
        with closing(sqlite3.connect(database)) as connection:
            connection.executescript(sql)
        service = PAMService(PAMConfig.defaults(fixture_home))
        service.initialize()
        self.assertEqual(service.store.schema_version(), SCHEMA_VERSION)
        self.assertEqual(
            service.store.get_asset("asset_fixture_v1").content,
            "Schema v1 data survives migration.",
        )

    def test_integrity_report_and_fts_repair(self) -> None:
        memory = self.service.remember("Uses FastAPI")
        duplicate = self.service.remember("Uses SQLite")
        with self.service.store.connect() as connection:
            connection.execute("DELETE FROM assets_fts WHERE asset_id = ?", (duplicate.id,))
            connection.execute(
                "INSERT INTO assets_fts(asset_id, name, description, content) "
                "SELECT asset_id, name, description, content FROM assets_fts WHERE asset_id = ?",
                (memory.id,),
            )
        report = self.service.store.integrity_report()
        self.assertFalse(report["ok"])
        self.assertIn(duplicate.id, report["missing_fts_ids"])
        self.assertIn(memory.id, report["duplicate_fts_ids"])
        self.service.store.rebuild_fts()
        self.assertTrue(self.service.store.integrity_report()["ok"])

    def test_stats_audit_and_orphan_gc(self) -> None:
        self.service.remember("Uses SQLite")
        orphan = Evidence(source_type="test", source_ref="orphan", excerpt="unused")
        self.service.store.save_evidence(orphan)
        self.assertIn(orphan.id, self.service.store.orphan_evidence())
        stats = self.service.store.stats()
        self.assertEqual(stats["schema_version"], SCHEMA_VERSION)
        self.assertGreaterEqual(stats["evidence_count"], 1)
        audit = self.service.store.list_audit(limit=10)
        self.assertTrue(any(item["action"] == "save" for item in audit))
        self.assertEqual(self.service.store.delete_orphan_evidence(), [orphan.id])

    def test_recall_explanation_and_metadata_filter(self) -> None:
        expected = self.service.remember(
            "Project uses FastAPI",
            scope=Scope(project_id="pam"),
            metadata={"environment": "production"},
        )
        self.service.remember(
            "Project uses FastAPI",
            scope=Scope(project_id="other"),
            metadata={"environment": "development"},
        )
        results = self.service.recall(
            "FastAPI",
            scope=Scope(project_id="pam"),
            metadata={"environment": "production"},
            explain=True,
        )
        self.assertEqual([item.asset.id for item in results], [expected.id])
        assert results[0].explanation is not None
        self.assertIn("content", results[0].explanation["matched_fields"])
        components = results[0].explanation["score_components"]
        self.assertAlmostEqual(sum(components.values()), results[0].score, places=5)

        recent = self.service.recall("", scope=Scope(project_id="pam"), explain=True)
        assert recent[0].explanation is not None
        recent_components = recent[0].explanation["score_components"]
        self.assertAlmostEqual(sum(recent_components.values()), recent[0].score, places=5)
        with self.assertRaisesRegex(ValueError, "top-level"):
            self.service.recall("FastAPI", metadata={"nested.key": "value"})
        with self.assertRaisesRegex(ValueError, "scalar"):
            self.service.recall("FastAPI", metadata={"environment": {"name": "prod"}})


if __name__ == "__main__":
    unittest.main()
