"""OpenAI Agents SDK result adapter with no SDK dependency."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pam.adapters.base import (
    content_text,
    json_safe,
    load_trace_payload,
    render_recall_context,
    value_at,
)
from pam.models import Feedback, Scope, SearchResult


class OpenAIAgentsTraceAdapter:
    """Convert RunResult/new_items or their JSON equivalent into Feedback."""

    framework = "openai-agents"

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
        items = value_at(payload, "new_items")
        if items is None:
            items = value_at(payload, "items")
        if (
            items is None
            and isinstance(payload, Sequence)
            and not isinstance(payload, (str, bytes))
        ):
            items = payload
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes, bytearray)):
            raise ValueError("OpenAI Agents trace must contain new_items or items")

        trace: list[dict[str, Any]] = []
        for item in items:
            item_type = self._item_type(item)
            raw = value_at(item, "raw_item", item)
            if "tool_call_output" in item_type or item_type in {
                "tool_output",
                "function_call_output",
            }:
                output = value_at(item, "output")
                if output is None:
                    output = value_at(raw, "output")
                trace.append(
                    {
                        "action": "tool_result",
                        "tool_call_id": value_at(item, "tool_call_id")
                        or value_at(raw, "call_id"),
                        "summary": f"Tool result: {content_text(output)}",
                    }
                )
                continue
            if "tool_call" in item_type or item_type in {"function_call", "hosted_tool_call"}:
                name = value_at(item, "name") or value_at(raw, "name")
                arguments = value_at(item, "arguments")
                if arguments is None:
                    arguments = value_at(raw, "arguments")
                trace.append(
                    {
                        "action": "tool_call",
                        "tool": str(name or "unknown"),
                        "arguments": json_safe(arguments),
                        "summary": f"Call tool {name or 'unknown'}",
                    }
                )
                continue
            content = value_at(item, "content")
            if content is None:
                content = value_at(raw, "content")
            text = content_text(content)
            if text:
                trace.append(
                    {
                        "action": "assistant_response",
                        "summary": f"Assistant response: {text}",
                    }
                )

        final_output = value_at(payload, "final_output")
        final_text = content_text(final_output)
        if final_text and not any(final_text in str(item.get("summary", "")) for item in trace):
            trace.append(
                {"action": "assistant_response", "summary": f"Assistant response: {final_text}"}
            )
        if not trace:
            raise ValueError("OpenAI Agents trace did not contain usable run items")
        return Feedback(
            run_id=run_id,
            task_key=task_key,
            outcome=outcome,
            score=score,
            notes=notes,
            scope=scope,
            trace=tuple(trace),
        )

    @staticmethod
    def _item_type(item: Any) -> str:
        explicit = value_at(item, "type")
        if explicit:
            return str(explicit).casefold()
        name = item.__class__.__name__
        snake = []
        for index, char in enumerate(name):
            if char.isupper() and index:
                snake.append("_")
            snake.append(char.lower())
        return "".join(snake)


class OpenAIAgentsAdapter(OpenAIAgentsTraceAdapter):
    """Bidirectional OpenAI Agents boundary for instructions and run traces."""

    def to_instructions(
        self,
        results: Sequence[SearchResult],
        *,
        base_instructions: str = "",
    ) -> str:
        context = render_recall_context(results)
        if not base_instructions.strip():
            return context
        return f"{base_instructions.rstrip()}\n\n{context}"
