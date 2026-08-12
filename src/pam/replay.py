"""Executable, local Skill replay suites."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self


@dataclass(frozen=True, slots=True)
class ReplayCase:
    name: str
    command: tuple[str, ...]
    expected_exit_code: int = 0
    stdout_contains: tuple[str, ...] = ()
    stderr_contains: tuple[str, ...] = ()
    timeout_seconds: int | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        allowed = {
            "name", "command", "expected_exit_code", "stdout_contains",
            "stderr_contains", "timeout_seconds",
        }
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise ValueError(f"unknown replay case fields: {', '.join(unknown)}")
        name = value.get("name")
        command = value.get("command")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("replay case name must be a non-empty string")
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(item, str) and item for item in command)
        ):
            raise ValueError("replay case command must be a non-empty string array")
        expected = value.get("expected_exit_code", 0)
        timeout = value.get("timeout_seconds")
        if not isinstance(expected, int) or isinstance(expected, bool):
            raise ValueError("expected_exit_code must be an integer")
        if timeout is not None and (
            not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 1
        ):
            raise ValueError("timeout_seconds must be a positive integer")
        stdout = _string_list(value.get("stdout_contains", []), "stdout_contains")
        stderr = _string_list(value.get("stderr_contains", []), "stderr_contains")
        return cls(
            name=name,
            command=tuple(command),
            expected_exit_code=expected,
            stdout_contains=stdout,
            stderr_contains=stderr,
            timeout_seconds=timeout,
        )


@dataclass(frozen=True, slots=True)
class ReplaySuite:
    name: str
    cases: tuple[ReplayCase, ...]
    version: str = "1.0"
    description: str = ""

    @classmethod
    def load(cls, path: str | Path) -> tuple[Self, str]:
        source = Path(path)
        raw = source.read_bytes()
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ValueError(f"invalid replay suite JSON: {error}") from error
        if not isinstance(value, dict):
            raise ValueError("replay suite root must be a JSON object")
        unknown = sorted(set(value) - {"version", "name", "description", "cases"})
        if unknown:
            raise ValueError(f"unknown replay suite fields: {', '.join(unknown)}")
        if value.get("version", "1.0") != "1.0":
            raise ValueError(f"unsupported replay suite version: {value.get('version')}")
        name = value.get("name")
        description = value.get("description", "")
        cases = value.get("cases")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("replay suite name must be a non-empty string")
        if not isinstance(description, str):
            raise ValueError("replay suite description must be a string")
        if not isinstance(cases, list) or not cases:
            raise ValueError("replay suite must contain at least one case")
        parsed: list[ReplayCase] = []
        for number, case in enumerate(cases, 1):
            if not isinstance(case, dict):
                raise ValueError(f"replay case {number} must be an object")
            parsed.append(ReplayCase.from_dict(case))
        if len({case.name for case in parsed}) != len(parsed):
            raise ValueError("replay case names must be unique")
        return (
            cls(name=name, description=description, cases=tuple(parsed)),
            hashlib.sha256(raw).hexdigest(),
        )


def run_replay_suite(
    suite: ReplaySuite,
    *,
    cwd: Path,
    default_timeout: int,
    output_limit: int,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for case in suite.cases:
        timeout = case.timeout_seconds or default_timeout
        try:
            completed = subprocess.run(
                case.command,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
                check=False,
            )
            stdout = completed.stdout[-output_limit:]
            stderr = completed.stderr[-output_limit:]
            checks = {
                "exit_code": completed.returncode == case.expected_exit_code,
                "stdout": all(item in completed.stdout for item in case.stdout_contains),
                "stderr": all(item in completed.stderr for item in case.stderr_contains),
            }
            results.append(
                {
                    "name": case.name,
                    "command": list(case.command),
                    "passed": all(checks.values()),
                    "timed_out": False,
                    "exit_code": completed.returncode,
                    "expected_exit_code": case.expected_exit_code,
                    "checks": checks,
                    "stdout": stdout,
                    "stderr": stderr,
                    "timeout_seconds": timeout,
                }
            )
        except subprocess.TimeoutExpired as error:
            results.append(
                {
                    "name": case.name,
                    "command": list(case.command),
                    "passed": False,
                    "timed_out": True,
                    "exit_code": None,
                    "expected_exit_code": case.expected_exit_code,
                    "checks": {"exit_code": False, "stdout": False, "stderr": False},
                    "stdout": _output(error.stdout, output_limit),
                    "stderr": _output(error.stderr, output_limit),
                    "timeout_seconds": timeout,
                }
            )
        except OSError as error:
            results.append(
                {
                    "name": case.name,
                    "command": list(case.command),
                    "passed": False,
                    "timed_out": False,
                    "exit_code": None,
                    "expected_exit_code": case.expected_exit_code,
                    "checks": {"exit_code": False, "stdout": False, "stderr": False},
                    "stdout": "",
                    "stderr": str(error)[-output_limit:],
                    "timeout_seconds": timeout,
                }
            )
    return results


def replay_suite_template(python_executable: str) -> dict[str, Any]:
    return {
        "version": "1.0",
        "name": "local-regression",
        "description": "Commands that verify this Skill in the local project.",
        "cases": [
            {
                "name": "project-tests",
                "command": [python_executable, "-m", "pytest", "-q"],
                "expected_exit_code": 0,
                "stdout_contains": [],
                "stderr_contains": [],
                "timeout_seconds": 120,
            }
        ],
    }


def _string_list(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{name} must be a string array")
    return tuple(value)


def _output(value: str | bytes | None, limit: int) -> str:
    if value is None:
        return ""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    return text[-limit:]
