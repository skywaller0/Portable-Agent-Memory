"""Minimal adapter boundary for importing framework-specific run traces."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from typing import Any, Protocol

from pam.models import AssetKind, Feedback, Scope, SearchResult


class TraceAdapter(Protocol):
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
    ) -> Feedback: ...


def render_recall_context(results: Sequence[SearchResult]) -> str:
    """Render ranked PAM results as framework-neutral prompt context."""
    headings = {
        AssetKind.ROLE: "Roles",
        AssetKind.MEMORY: "Relevant memories",
        AssetKind.SKILL: "Available skills",
    }
    sections = ["# Portable Agent Context"]
    for kind in (AssetKind.ROLE, AssetKind.MEMORY, AssetKind.SKILL):
        selected = [result for result in results if result.asset.kind is kind]
        if not selected:
            continue
        sections.append(f"\n## {headings[kind]}")
        for result in selected:
            asset = result.asset
            sections.append(
                f"\n### {asset.name}\n\n{asset.content.rstrip()}\n"
                f"\n_Source: {asset.id} v{asset.version}; confidence "
                f"{asset.confidence:.2f}; recall score {result.score:.3f}_"
            )
    return "\n".join(sections).rstrip() + "\n"


def value_at(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def json_safe(value: Any) -> Any:
    """Convert framework objects into JSON-compatible diagnostic values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [json_safe(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return json_safe(asdict(value))
    if hasattr(value, "model_dump"):
        return json_safe(value.model_dump())
    if hasattr(value, "to_dict"):
        return json_safe(value.to_dict())
    return str(value)


def content_text(content: Any, *, max_length: int = 500) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        text = content
    elif isinstance(content, Sequence) and not isinstance(content, (bytes, bytearray)):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
                continue
            text_value = value_at(part, "text")
            if text_value is None:
                text_value = value_at(part, "content")
            if text_value is not None:
                parts.append(str(text_value))
        text = "\n".join(parts)
    else:
        text = str(content)
    compact = " ".join(text.split())
    return compact[:max_length] + ("…" if len(compact) > max_length else "")


def normalize_messages(messages: Sequence[Any]) -> list[dict[str, Any]]:
    """Normalize common message objects without importing a framework SDK."""
    normalized: list[dict[str, str]] = []
    for message in messages:
        role = value_at(message, "role") or value_at(message, "type") or "unknown"
        if role == "human":
            role = "user"
        elif role == "ai":
            role = "assistant"
        item: dict[str, Any] = {
            "role": str(role),
            "content": content_text(value_at(message, "content")),
        }
        name = value_at(message, "name")
        if name:
            item["name"] = str(name)
        tool_calls = value_at(message, "tool_calls")
        if tool_calls:
            item["tool_calls"] = json_safe(tool_calls)
        status = value_at(message, "status")
        if status:
            item["status"] = str(status)
        normalized.append(item)
    return normalized


def load_trace_payload(run: Any) -> Any:
    """Accept framework objects, dictionaries, or JSON strings."""
    if isinstance(run, str):
        try:
            return json.loads(run)
        except json.JSONDecodeError as error:
            raise ValueError("trace payload string must contain valid JSON") from error
    return run
