"""CrewAI result adapter with no CrewAI dependency."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pam.adapters.base import content_text, json_safe, render_recall_context, value_at
from pam.models import Feedback, Scope, SearchResult


class CrewAITraceAdapter:
    framework = "crewai"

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
        tasks = value_at(run, "tasks_output", value_at(run, "tasks", []))
        if not isinstance(tasks, Sequence) or isinstance(tasks, (str, bytes, bytearray)):
            raise ValueError("CrewAI trace must contain tasks_output or tasks")
        trace: list[dict[str, Any]] = []
        for task in tasks:
            description = content_text(value_at(task, "description", value_at(task, "name")))
            output = content_text(value_at(task, "raw", value_at(task, "output")))
            trace.append(
                {
                    "action": "crew_task",
                    "agent": str(value_at(task, "agent", "unknown")),
                    "summary": f"{description}: {output}".strip(": "),
                    "metadata": json_safe(value_at(task, "metadata", {})),
                }
            )
        final = content_text(value_at(run, "raw", value_at(run, "output")))
        if final:
            trace.append({"action": "crew_output", "summary": final})
        if not trace:
            raise ValueError("CrewAI trace did not contain usable task output")
        return Feedback(
            run_id=run_id,
            task_key=task_key,
            outcome=outcome,
            score=score,
            notes=notes,
            scope=scope,
            trace=tuple(trace),
        )


class CrewAIAdapter(CrewAITraceAdapter):
    def to_context(self, results: Sequence[SearchResult]) -> dict[str, Any]:
        return {
            "context": render_recall_context(results),
            "assets": [result.to_dict() for result in results],
        }
