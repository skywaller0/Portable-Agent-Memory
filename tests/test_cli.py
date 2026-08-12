from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path

from pam.cli import main
from pam.store import SCHEMA_VERSION


class CLITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / ".pam"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def invoke(self, *arguments: str) -> tuple[int, object]:
        output = StringIO()
        with redirect_stdout(output):
            code = main(["--home", str(self.home), *arguments])
        text = output.getvalue().strip()
        return code, json.loads(text) if text else None

    def test_revise_history_and_historical_recall(self) -> None:
        code, old_value = self.invoke(
            "remember", "Alice uses Java", "--user-id", "alice"
        )
        self.assertEqual(code, 0)
        self.assertIsInstance(old_value, dict)
        assert isinstance(old_value, dict)

        code, new_value = self.invoke(
            "revise", str(old_value["id"]), "Alice uses Python", "--reason", "changed"
        )
        self.assertEqual(code, 0)
        self.assertIsInstance(new_value, dict)
        assert isinstance(new_value, dict)

        code, history = self.invoke("history", str(new_value["id"]))
        self.assertEqual(code, 0)
        self.assertIsInstance(history, list)
        assert isinstance(history, list)
        self.assertEqual([item["id"] for item in history], [old_value["id"], new_value["id"]])

        _, current = self.invoke("recall", "Java", "--user-id", "alice")
        self.assertEqual(current, [])
        _, historical = self.invoke(
            "recall", "Java", "--include-history", "--user-id", "alice"
        )
        self.assertIsInstance(historical, list)
        assert isinstance(historical, list)
        self.assertEqual(historical[0]["asset"]["id"], old_value["id"])

    def test_ingest_langgraph_json_file(self) -> None:
        trace_file = Path(self.temporary.name) / "trace.json"
        trace_file.write_text(
            json.dumps({"messages": [{"role": "assistant", "content": "done"}]}),
            encoding="utf-8",
        )
        code, feedback = self.invoke(
            "ingest-trace",
            "langgraph",
            str(trace_file),
            "run-1",
            "fix-api",
            "--project-id",
            "pam",
        )
        self.assertEqual(code, 0)
        self.assertIsInstance(feedback, dict)
        assert isinstance(feedback, dict)
        self.assertEqual(feedback["run_id"], "run-1")
        self.assertEqual(feedback["trace"][0]["action"], "assistant_response")

    def test_conflict_resolution_and_evidence_commands(self) -> None:
        _, active = self.invoke(
            "remember",
            "Runtime is Python 3.11",
            "--conflict-key",
            "runtime",
            "--project-id",
            "pam",
        )
        _, candidate = self.invoke(
            "remember",
            "Runtime is Python 3.12",
            "--conflict-key",
            "runtime",
            "--project-id",
            "pam",
        )
        assert isinstance(active, dict)
        assert isinstance(candidate, dict)
        self.assertEqual(candidate["status"], "candidate")

        code, resolved = self.invoke(
            "resolve-conflict",
            str(candidate["id"]),
            str(active["id"]),
            "--reason",
            "upgraded",
        )
        self.assertEqual(code, 0)
        assert isinstance(resolved, dict)
        self.assertEqual(resolved["status"], "active")

        code, evidence = self.invoke(
            "evidence",
            str(resolved["id"]),
            str(resolved["evidence_ids"][0]),
        )
        self.assertEqual(code, 0)
        assert isinstance(evidence, dict)
        self.assertEqual(evidence["id"], resolved["evidence_ids"][0])

    def test_agentpack_cli_rejects_duplicate_import_by_default(self) -> None:
        _, memory = self.invoke("remember", "Portable CLI fact")
        assert isinstance(memory, dict)
        pack = Path(self.temporary.name) / "cli.agentpack"
        code, _ = self.invoke("export", str(pack))
        self.assertEqual(code, 0)
        code, _ = self.invoke("import", str(pack))
        self.assertEqual(code, 1)
        code, result = self.invoke("import", str(pack), "--on-conflict", "overwrite")
        self.assertEqual(code, 0)
        assert isinstance(result, dict)
        self.assertIn(memory["id"], result["asset_ids"])

    def test_maintenance_and_batch_commands(self) -> None:
        batch = Path(self.temporary.name) / "memories.jsonl"
        batch.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "content": "Batch fact one",
                            "scope": {"project_id": "pam"},
                            "metadata": {"source": "batch"},
                        }
                    ),
                    json.dumps({"content": "Batch fact two"}),
                ]
            ),
            encoding="utf-8",
        )
        code, imported = self.invoke("batch-remember", str(batch))
        self.assertEqual(code, 0)
        assert isinstance(imported, dict)
        self.assertEqual(len(imported["created"]), 2)
        _, stats = self.invoke("stats")
        assert isinstance(stats, dict)
        self.assertEqual(stats["assets"]["memory.active"], 2)
        _, audit = self.invoke("audit", "--limit", "10")
        assert isinstance(audit, list)
        self.assertGreaterEqual(len(audit), 2)
        _, conflicts = self.invoke("conflicts")
        self.assertEqual(conflicts, [])
        _, gc = self.invoke("gc")
        assert isinstance(gc, dict)
        self.assertTrue(gc["dry_run"])

    def test_migrate_reports_original_schema_and_backup(self) -> None:
        self.invoke("stats")
        database = self.home / "pam.db"
        with closing(sqlite3.connect(database)) as connection:
            connection.execute("UPDATE schema_meta SET version = 1")
            connection.execute("DROP INDEX IF EXISTS idx_assets_updated_at")
            connection.commit()
        code, result = self.invoke("migrate")
        self.assertEqual(code, 0)
        assert isinstance(result, dict)
        self.assertEqual(result["from"], 1)
        self.assertEqual(result["to"], SCHEMA_VERSION)
        self.assertTrue(Path(result["backup"]).is_file())

    def test_local_config_backup_and_embedding_commands(self) -> None:
        code, updated = self.invoke("config", "set", "retrieval_mode", "hybrid")
        self.assertEqual(code, 0)
        self.assertEqual(updated, {"updated": "retrieval_mode", "value": "hybrid"})
        code, value = self.invoke("config", "get", "retrieval_mode")
        self.assertEqual(code, 0)
        self.assertEqual(value, {"retrieval_mode": "hybrid"})
        code, home = self.invoke("config", "get", "home")
        self.assertEqual(code, 0)
        self.assertEqual(home, {"home": str(self.home.resolve())})
        code, shown = self.invoke("config", "show")
        self.assertEqual(code, 0)
        assert isinstance(shown, dict)
        self.assertEqual(shown["retrieval_mode"], "hybrid")

        self.invoke("remember", "Cache this local fact")
        code, rebuilt = self.invoke("embedding-rebuild")
        self.assertEqual(code, 0)
        assert isinstance(rebuilt, dict)
        self.assertEqual(rebuilt["rebuilt"], 1)
        code, backup = self.invoke("backup", "create", "--label", "cli")
        self.assertEqual(code, 0)
        assert isinstance(backup, dict)
        self.assertTrue(backup["valid"])
        code, backups = self.invoke("backup", "list")
        self.assertEqual(code, 0)
        assert isinstance(backups, list)
        self.assertEqual(backups[0]["sha256"], backup["sha256"])

        _, later = self.invoke("remember", "Created after CLI backup")
        assert isinstance(later, dict)
        code, _ = self.invoke("restore", str(backup["path"]))
        self.assertEqual(code, 2)
        code, restored = self.invoke("restore", str(backup["path"]), "--yes")
        self.assertEqual(code, 0)
        assert isinstance(restored, dict)
        self.assertTrue(restored["integrity"]["ok"])
        code, _ = self.invoke("show", str(later["id"]))
        self.assertEqual(code, 1)

    def test_replay_template_and_executable_replay_cli(self) -> None:
        _, skill = self.invoke("skill", "cli-replay", "Run checked command")
        assert isinstance(skill, dict)
        suite = Path(self.temporary.name) / "suite.json"
        code, created = self.invoke("replay-template", str(suite))
        self.assertEqual(code, 0)
        self.assertEqual(created, {"created": str(suite.resolve())})
        value = json.loads(suite.read_text(encoding="utf-8"))
        value["cases"] = [
            {
                "name": "pass",
                "command": [sys.executable, "-c", "print('ok')"],
                "stdout_contains": ["ok"],
            }
        ]
        suite.write_text(json.dumps(value), encoding="utf-8")
        code, replayed = self.invoke("skill-replay", str(skill["id"]), "--file", str(suite))
        self.assertEqual(code, 0)
        assert isinstance(replayed, dict)
        self.assertTrue(replayed["metadata"]["skill_replay"]["accepted"])

    def test_backup_initializes_a_fresh_home(self) -> None:
        code, backup = self.invoke("backup", "create", "--label", "fresh")
        self.assertEqual(code, 0)
        assert isinstance(backup, dict)
        self.assertTrue(backup["valid"])
        self.assertEqual(backup["schema_version"], SCHEMA_VERSION)

    def test_skill_cli_lifecycle_and_recall_explain(self) -> None:
        _, candidate = self.invoke("skill", "review", "1. Read\n2. Test")
        assert isinstance(candidate, dict)
        _, active = self.invoke("promote", str(candidate["id"]))
        assert isinstance(active, dict)
        _, revision = self.invoke(
            "skill-revise",
            str(active["id"]),
            "1. Read\n2. Secure\n3. Test",
            "--reason",
            "security",
        )
        assert isinstance(revision, dict)
        _, diff = self.invoke("skill-diff", str(revision["id"]))
        assert isinstance(diff, dict)
        self.assertIn("+2. Secure", diff["diff"])
        _, revised = self.invoke("promote", str(revision["id"]))
        assert isinstance(revised, dict)
        _, history = self.invoke("skill-history", str(revised["id"]))
        assert isinstance(history, list)
        self.assertEqual(len(history), 2)

        self.invoke(
            "remember",
            "Production uses FastAPI",
            "--project-id",
            "pam",
        )
        _, recalled = self.invoke(
            "recall", "FastAPI", "--project-id", "pam", "--explain"
        )
        assert isinstance(recalled, list)
        self.assertIn("explanation", recalled[0])


if __name__ == "__main__":
    unittest.main()
