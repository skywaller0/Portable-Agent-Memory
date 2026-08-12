"""Generic JSON and JSONL trace adapter for custom agent runtimes."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pam.adapters.base import content_text, json_safe, value_at
from pam.models import Feedback, Scope


class GenericJSONTraceAdapter:
    framework = "jsonl"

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
        payload = self._load(run)
        if isinstance(payload, Mapping):
            events = payload.get("events", payload.get("trace", [payload]))
        else:
            events = payload
        if not isinstance(events, Sequence) or isinstance(events, (str, bytes, bytearray)):
            raise ValueError("generic trace must be a JSON array or contain events/trace")
        trace: list[dict[str, Any]] = []
        for event in events:
            action = value_at(event, "action") or value_at(event, "type") or "event"
            summary = (
                value_at(event, "summary")
                or value_at(event, "message")
                or content_text(value_at(event, "content"))
            )
            item = json_safe(event)
            normalized = dict(item) if isinstance(item, dict) else {"value": item}
            normalized["action"] = str(action)
            normalized["summary"] = str(summary or action)
            trace.append(normalized)
        if not trace:
            raise ValueError("generic trace did not contain any events")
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
    def _load(run: Any) -> Any:
        if not isinstance(run, str):
            return run
        try:
            return json.loads(run)
        except json.JSONDecodeError:
            events = []
            for number, line in enumerate(run.splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise ValueError(f"invalid JSONL at line {number}") from error
            return events
