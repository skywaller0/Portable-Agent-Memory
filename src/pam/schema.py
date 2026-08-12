"""Stable Canonical Asset Schema 1.0 and strict document validation."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pam.models import Asset

CANONICAL_SCHEMA_VERSION = "1.0"
CANONICAL_ASSET_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://portable-agent-memory.dev/schema/asset-1.0.json",
    "title": "Portable Agent Memory Canonical Asset",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "id", "kind", "name", "content", "status", "scope", "confidence",
        "sensitivity", "evidence_ids", "metadata", "version", "valid_from",
        "created_at", "updated_at",
    ],
    "properties": {
        "id": {"type": "string", "pattern": "^asset_[A-Za-z0-9_-]+$"},
        "kind": {"enum": ["memory", "role", "skill"]},
        "subtype": {"type": ["string", "null"]},
        "name": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "content": {"type": "string", "minLength": 1},
        "status": {"enum": ["candidate", "active", "archived", "rejected"]},
        "scope": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                name: {"type": ["string", "null"]}
                for name in (
                    "organization_id", "user_id", "project_id", "agent_id", "session_id"
                )
            },
        },
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "sensitivity": {"enum": ["public", "normal", "sensitive", "restricted"]},
        "evidence_ids": {
            "type": "array",
            "items": {"type": "string"},
            "uniqueItems": True,
        },
        "metadata": {"type": "object"},
        "version": {"type": "integer", "minimum": 1},
        "valid_from": {"type": "string", "format": "date-time"},
        "valid_until": {"type": ["string", "null"], "format": "date-time"},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
    },
}


def validate_asset_document(value: dict[str, Any]) -> Asset:
    if not isinstance(value, dict):
        raise ValueError("Canonical Asset must be a JSON object")
    known = set(CANONICAL_ASSET_SCHEMA["properties"])
    unknown = sorted(set(value) - known)
    if unknown:
        raise ValueError(f"unknown Canonical Asset fields: {', '.join(unknown)}")
    missing = sorted(set(CANONICAL_ASSET_SCHEMA["required"]) - set(value))
    if missing:
        raise ValueError(f"missing Canonical Asset fields: {', '.join(missing)}")
    identifier = value["id"]
    if not isinstance(identifier, str) or not re.fullmatch(r"asset_[A-Za-z0-9_-]+", identifier):
        raise ValueError("Canonical Asset id has an invalid format")
    for name in ("name", "content"):
        if not isinstance(value[name], str) or not value[name].strip():
            raise ValueError(f"Canonical Asset {name} must be a non-empty string")
    if "description" in value and not isinstance(value["description"], str):
        raise ValueError("Canonical Asset description must be a string")
    if "subtype" in value and value["subtype"] is not None and not isinstance(
        value["subtype"], str
    ):
        raise ValueError("Canonical Asset subtype must be a string or null")
    scope = value["scope"]
    if not isinstance(scope, dict):
        raise ValueError("Canonical Asset scope must be an object")
    scope_fields = {
        "organization_id", "user_id", "project_id", "agent_id", "session_id"
    }
    unknown_scope = sorted(set(scope) - scope_fields)
    if unknown_scope:
        raise ValueError(f"unknown Scope fields: {', '.join(unknown_scope)}")
    if any(item is not None and not isinstance(item, str) for item in scope.values()):
        raise ValueError("Scope values must be strings or null")
    confidence = value["confidence"]
    if (
        not isinstance(confidence, (int, float))
        or isinstance(confidence, bool)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Canonical Asset confidence must be a number between 0 and 1")
    evidence_ids = value["evidence_ids"]
    if (
        not isinstance(evidence_ids, list)
        or not all(isinstance(item, str) for item in evidence_ids)
        or len(evidence_ids) != len(set(evidence_ids))
    ):
        raise ValueError("Canonical Asset evidence_ids must contain unique strings")
    if not isinstance(value["metadata"], dict):
        raise ValueError("Canonical Asset metadata must be an object")
    version = value["version"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("Canonical Asset version must be a positive integer")
    for name in ("valid_from", "created_at", "updated_at"):
        _validate_datetime(value[name], name)
    if value.get("valid_until") is not None:
        _validate_datetime(value["valid_until"], "valid_until")
    try:
        return Asset.from_dict(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"invalid Canonical Asset: {error}") from error


def _validate_datetime(value: Any, name: str) -> None:
    if not isinstance(value, str):
        raise ValueError(f"Canonical Asset {name} must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"Canonical Asset {name} is not valid ISO 8601") from error
    if parsed.tzinfo is None:
        raise ValueError(f"Canonical Asset {name} must include a timezone")
