"""LangGraph state and message trace adapter with no LangGraph dependency."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pam.adapters.base import (
    json_safe,
    load_trace_payload,
    normalize_messages,
    render_recall_context,
    value_at,
)
from pam.models import Feedback, Scope, SearchResult


class LangGraphTraceAdapter:
    """Convert a LangGraph state snapshot or result into PAM Feedback.

    Supports dictionaries such as ``{"messages": [...]}`` and LangChain message
    objects via duck typing. PAM does not import LangGraph or langchain-core.
    """

    framework = "langgraph"

    def to_feedback(
        self,
        run: Any,
        *,
        scope: Scope,
        run_id: str,
        task_key: str,
        outcome: str = "success",
        score: float | None = None,
        notes: str = "",
    ) -> Feedback:
        payload = load_trace_payload(run)
        messages = value_at(payload, "messages", [])
        if not isinstance(messages, (list, tuple)):
            raise ValueError("LangGraph trace must contain a messages sequence")
        normalized = normalize_messages(messages)
        trace: list[dict[str, Any]] = []
        for message in normalized:
            role = str(message["role"])
            content = str(message.get("content", ""))
            if role == "user" and content:
                trace.append(
                    {"action": "user_request", "summary": f"User request: {content}"}
                )
            for call in message.get("tool_calls", []):
                name = value_at(call, "name") or value_at(value_at(call, "function", {}), "name")
                arguments = value_at(call, "args")
                if arguments is None:
                    arguments = value_at(call, "arguments")
                if arguments is None:
                    arguments = value_at(value_at(call, "function", {}), "arguments")
                trace.append(
                    {
                        "action": "tool_call",
                        "tool": str(name or "unknown"),
                        "arguments": json_safe(arguments),
                        "summary": f"Call tool {name or 'unknown'}",
                    }
                )
            if role == "tool":
                name = str(message.get("name", "unknown"))
                trace.append(
                    {
                        "action": "tool_result",
                        "tool": name,
                        "status": message.get("status", "completed"),
                        "summary": (
                            f"Tool {name}: {content}" if content else f"Tool {name} completed"
                        ),
                    }
                )
            elif role == "assistant" and content:
                trace.append(
                    {"action": "assistant_response", "summary": f"Assistant response: {content}"}
                )
        if not trace:
            raise ValueError("LangGraph trace did not contain usable messages")
        return Feedback(
            run_id=run_id,
            task_key=task_key,
            outcome=outcome,
            score=score,
            notes=notes,
            scope=scope,
            trace=tuple(trace),
        )


class LangGraphAdapter(LangGraphTraceAdapter):
    """Bidirectional LangGraph boundary for recall context and run traces."""

    def to_state(self, results: Sequence[SearchResult]) -> dict[str, Any]:
        """Return fields that can be merged into a LangGraph state dictionary."""
        return {
            "pam_context": render_recall_context(results),
            "pam_assets": [result.to_dict() for result in results],
        }
