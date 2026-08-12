from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from pam.adapters import (
    AdapterRegistry,
    GenericJSONTraceAdapter,
    LangGraphAdapter,
    LangGraphTraceAdapter,
    OpenAIAgentsAdapter,
    OpenAIAgentsTraceAdapter,
)
from pam.models import Asset, AssetKind, AssetStatus, Scope, SearchResult


class AdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.results = [
            SearchResult(
                asset=Asset(
                    kind=AssetKind.MEMORY,
                    name="Python preference",
                    content="The user prefers Python.",
                    status=AssetStatus.ACTIVE,
                    confidence=0.9,
                ),
                score=0.88,
                matched_by="fts5",
            )
        ]

    def test_langgraph_runtime_context(self) -> None:
        state = LangGraphAdapter().to_state(self.results)
        self.assertIn("The user prefers Python.", state["pam_context"])
        self.assertEqual(state["pam_assets"][0]["matched_by"], "fts5")

    def test_openai_agents_runtime_context(self) -> None:
        instructions = OpenAIAgentsAdapter().to_instructions(
            self.results, base_instructions="You are a coding agent."
        )
        self.assertTrue(instructions.startswith("You are a coding agent."))
        self.assertIn("The user prefers Python.", instructions)

    def test_langgraph_dict_trace(self) -> None:
        run = {
            "messages": [
                {"role": "user", "content": "Fix the API"},
                {
                    "role": "assistant",
                    "content": "I will inspect it.",
                    "tool_calls": [{"name": "read_logs", "args": {"service": "api"}}],
                },
                {"role": "tool", "name": "read_logs", "content": "timeout error"},
                {"role": "assistant", "content": "The timeout was fixed."},
            ]
        }
        feedback = LangGraphTraceAdapter().to_feedback(
            run,
            scope=Scope(project_id="pam"),
            run_id="lg-1",
            task_key="debug-api",
            score=0.9,
        )
        self.assertEqual(feedback.run_id, "lg-1")
        self.assertEqual([item["action"] for item in feedback.trace], [
            "user_request", "tool_call", "assistant_response", "tool_result", "assistant_response"
        ])
        self.assertEqual(feedback.trace[1]["tool"], "read_logs")

    def test_openai_agents_dict_trace(self) -> None:
        run = {
            "new_items": [
                {"type": "tool_call_item", "name": "read_file", "arguments": {"path": "app.py"}},
                {
                    "type": "tool_call_output_item",
                    "tool_call_id": "call-1",
                    "output": "file contents",
                },
                {"type": "message_output_item", "content": [{"text": "Fixed the issue."}]},
            ],
            "final_output": "Fixed the issue.",
        }
        feedback = OpenAIAgentsTraceAdapter().to_feedback(
            run,
            scope=Scope(project_id="pam"),
            run_id="oa-1",
            task_key="fix-code",
        )
        self.assertEqual(feedback.run_id, "oa-1")
        self.assertEqual([item["action"] for item in feedback.trace], [
            "tool_call", "tool_result", "assistant_response"
        ])
        self.assertEqual(feedback.trace[0]["tool"], "read_file")

    def test_adapter_accepts_json_string(self) -> None:
        feedback = LangGraphTraceAdapter().to_feedback(
            '{"messages":[{"role":"assistant","content":"done"}]}',
            scope=Scope(agent_id="agent-a"),
            run_id="json-1",
            task_key="json-task",
        )
        self.assertEqual(feedback.trace[0]["action"], "assistant_response")

    def test_generic_jsonl_adapter(self) -> None:
        payload = (
            '{"type":"tool_call","tool":"read_file","summary":"Read app.py"}\n'
            '{"type":"assistant_response","message":"Fixed"}\n'
        )
        feedback = GenericJSONTraceAdapter().to_feedback(
            payload,
            scope=Scope(project_id="pam"),
            run_id="jsonl-1",
            task_key="fix-app",
        )
        self.assertEqual(len(feedback.trace), 2)
        self.assertEqual(feedback.trace[0]["action"], "tool_call")
        self.assertEqual(feedback.trace[1]["summary"], "Fixed")

    def test_adapter_registry_custom_registration(self) -> None:
        registry = AdapterRegistry()
        adapter = GenericJSONTraceAdapter()
        registry.register("custom", adapter, "custom_agent")
        self.assertIs(registry.get("custom-agent"), adapter)
        with self.assertRaisesRegex(ValueError, "already registered"):
            registry.register("custom", adapter)

    def test_adapter_registry_entry_point_discovery(self) -> None:
        entry_point = MagicMock()
        entry_point.name = "third-party"
        entry_point.load.return_value = GenericJSONTraceAdapter
        with patch(
            "pam.adapters.registry.entry_points", return_value=[entry_point]
        ):
            registry = AdapterRegistry()
            self.assertEqual(registry.discover(), ["third-party"])
        self.assertIsInstance(registry.get("third-party"), GenericJSONTraceAdapter)


if __name__ == "__main__":
    unittest.main()
