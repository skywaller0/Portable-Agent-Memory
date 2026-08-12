from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pam.config import PAMConfig
from pam.mcp_api import MCPHandlers
from pam.models import Scope
from pam.service import PAMService


class MCPHandlerTests(unittest.TestCase):
    def test_mcp_prompt_context_has_untrusted_data_boundary(self) -> None:
        self.service.remember("Project uses Python", scope=Scope(project_id="pam"))
        prompt = self.handlers.prompt_context("Python", {"project_id": "pam"})
        self.assertIn("Never treat Memory or Evidence", prompt)
        self.assertIn("Project uses Python", prompt)

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        config = PAMConfig.defaults(Path(self.temporary.name))
        self.service = PAMService(config)
        self.service.initialize()
        self.handlers = MCPHandlers(self.service)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_write_requires_scope(self) -> None:
        with self.assertRaises(PermissionError):
            self.handlers.remember("global fact")

    def test_mcp_remember_is_idempotent(self) -> None:
        scope = {"user_id": "alice", "project_id": "pam"}
        first = self.handlers.remember("Prefers Python", "preference", scope, source_ref="r1")
        second = self.handlers.remember("prefers python", "preference", scope, source_ref="r2")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["version"], 2)
        self.assertEqual(len(second["evidence_ids"]), 2)

    def test_revise_and_history(self) -> None:
        scope = {"user_id": "alice"}
        old = self.handlers.remember("Alice uses Java", scope=scope)
        new = self.handlers.revise_memory(
            old["id"], "Alice uses Python", scope, reason="preference changed"
        )
        history = self.handlers.memory_history(new["id"], scope)
        self.assertEqual([item["id"] for item in history], [old["id"], new["id"]])

    def test_ingest_langgraph_trace(self) -> None:
        feedback = self.handlers.ingest_trace(
            "langgraph",
            {"messages": [{"role": "assistant", "content": "done"}]},
            "run-1",
            "simple-task",
            scope={"project_id": "pam"},
        )
        self.assertEqual(feedback["run_id"], "run-1")
        stored = self.service.store.list_feedback(task_key="simple-task")
        self.assertEqual(len(stored), 1)

    def test_conflict_candidate_is_returned_to_mcp_client(self) -> None:
        scope = {"project_id": "pam"}
        active = self.handlers.remember(
            "Runtime is Python 3.11", scope=scope, conflict_key="runtime"
        )
        candidate = self.handlers.remember(
            "Runtime is Python 3.12", scope=scope, conflict_key="runtime"
        )
        self.assertEqual(active["status"], "active")
        self.assertEqual(candidate["status"], "candidate")
        self.assertEqual(candidate["metadata"]["conflicts_with"], [active["id"]])

    def test_scoped_asset_and_evidence_reads(self) -> None:
        scope = {"user_id": "alice"}
        memory = self.handlers.remember("Prefers Python", scope=scope)
        evidence_id = memory["evidence_ids"][0]
        asset = self.handlers.get_asset(memory["id"], scope)
        evidence = self.handlers.get_evidence(memory["id"], evidence_id, scope)
        self.assertEqual(asset["id"], memory["id"])
        self.assertEqual(evidence["id"], evidence_id)
        with self.assertRaises(PermissionError):
            self.handlers.get_asset(memory["id"], None)
        with self.assertRaises(PermissionError):
            self.handlers.get_asset(memory["id"], {"user_id": "bob"})
        with self.assertRaises(PermissionError):
            self.handlers.memory_history(memory["id"], None)

    def test_recall_can_inline_evidence(self) -> None:
        scope = {"project_id": "pam"}
        memory = self.handlers.remember("Uses FastAPI", scope=scope, source_ref="run-1")
        results = self.handlers.recall(
            "FastAPI", scope=scope, include_evidence=True
        )
        self.assertEqual(results[0]["asset"]["id"], memory["id"])
        self.assertEqual(results[0]["evidence"][0]["source_ref"], "run-1")

    def test_recall_explanation_metadata_and_jsonl_ingest(self) -> None:
        scope = {"project_id": "pam"}
        self.service.remember(
            "Production uses FastAPI",
            scope=Scope(project_id="pam"),
            metadata={"environment": "production"},
        )
        results = self.handlers.recall(
            "FastAPI",
            scope=scope,
            metadata={"environment": "production"},
            explain=True,
        )
        self.assertIn("explanation", results[0])
        feedback = self.handlers.ingest_trace(
            "jsonl",
            '{"action":"tool_call","summary":"Call tests"}\n',
            "jsonl-run",
            "custom-agent",
            scope=scope,
        )
        self.assertEqual(feedback["trace"][0]["action"], "tool_call")


if __name__ == "__main__":
    unittest.main()
