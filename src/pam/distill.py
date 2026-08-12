"""Deterministic experience-to-asset distillation.

The first release deliberately does not require an LLM. It turns repeated,
successful task traces into reviewable skill candidates. Model-backed
distillers can implement the same protocol later without changing storage.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Protocol

from pam.models import Asset, AssetKind, AssetStatus, Feedback


class Distiller(Protocol):
    def distill(self, feedback: Sequence[Feedback]) -> list[Asset]: ...


class RuleBasedDistiller:
    def __init__(self, success_threshold: int = 3) -> None:
        if success_threshold < 2:
            raise ValueError("success_threshold must be at least 2")
        self.success_threshold = success_threshold

    def distill(self, feedback: Sequence[Feedback]) -> list[Asset]:
        grouped: dict[tuple[str, str], list[Feedback]] = defaultdict(list)
        failed: dict[tuple[str, str], list[Feedback]] = defaultdict(list)
        for item in feedback:
            if item.outcome == "success":
                grouped[(item.task_key, item.scope.key())].append(item)
            elif item.outcome == "failure":
                failed[(item.task_key, item.scope.key())].append(item)

        candidates: list[Asset] = []
        for (task_key, _), successful in grouped.items():
            if len(successful) < self.success_threshold:
                continue
            steps = self._stable_steps(successful)
            notes = [item.notes.strip() for item in successful if item.notes.strip()]
            failures = failed.get((task_key, successful[0].scope.key()), [])
            anti_patterns = self._failure_patterns(failures)
            content = self._render_skill(task_key, steps, notes, anti_patterns)
            average_score = self._average_score(successful)
            candidates.append(
                Asset(
                    kind=AssetKind.SKILL,
                    subtype="procedural",
                    name=self._slug(task_key),
                    description=f"A candidate workflow distilled from repeated '{task_key}' runs.",
                    content=content,
                    status=AssetStatus.CANDIDATE,
                    scope=successful[0].scope,
                    confidence=average_score,
                    metadata={
                        "distiller": "rule-based-v1",
                        "task_key": task_key,
                        "success_count": len(successful),
                        "source_run_ids": [item.run_id for item in successful],
                        "failure_run_ids": [item.run_id for item in failures],
                        "failure_count": len(failures),
                        "requires_approval": True,
                    },
                )
            )
        return candidates

    @staticmethod
    def _stable_steps(feedback: Iterable[Feedback]) -> list[str]:
        frequencies: dict[str, int] = defaultdict(int)
        first_seen: dict[str, int] = {}
        position = 0
        total = 0
        for item in feedback:
            total += 1
            seen_in_run: set[str] = set()
            for event in item.trace:
                text = str(event.get("summary") or event.get("action") or "").strip()
                if not text or text in seen_in_run:
                    continue
                seen_in_run.add(text)
                frequencies[text] += 1
                first_seen.setdefault(text, position)
                position += 1
        minimum = max(2, (total + 1) // 2)
        return sorted(
            (step for step, count in frequencies.items() if count >= minimum),
            key=first_seen.__getitem__,
        )

    @staticmethod
    def _average_score(feedback: Sequence[Feedback]) -> float:
        scores = [item.score for item in feedback if item.score is not None]
        if not scores:
            return 0.7
        return max(0.0, min(1.0, sum(scores) / len(scores)))

    @staticmethod
    def _slug(value: str) -> str:
        cleaned = "-".join(
            part for part in "".join(ch.lower() if ch.isalnum() else " " for ch in value).split()
        )
        return cleaned or "distilled-skill"

    @staticmethod
    def _failure_patterns(feedback: Sequence[Feedback]) -> list[str]:
        patterns: list[str] = []
        for item in feedback:
            if item.notes.strip():
                patterns.append(item.notes.strip())
            for event in item.trace:
                text = str(event.get("summary") or event.get("action") or "").strip()
                if text:
                    patterns.append(text)
        return list(dict.fromkeys(patterns))[:10]

    @staticmethod
    def _render_skill(
        task_key: str,
        steps: Sequence[str],
        notes: Sequence[str],
        anti_patterns: Sequence[str],
    ) -> str:
        workflow = "\n".join(f"{index}. {step}" for index, step in enumerate(steps, 1))
        if not workflow:
            workflow = (
                "1. Inspect the current task and available evidence.\n"
                "2. Execute safely.\n"
                "3. Verify the outcome."
            )
        learned = "\n".join(f"- {note}" for note in dict.fromkeys(notes[:5]))
        learned_section = f"\n\n## Learned constraints\n\n{learned}" if learned else ""
        avoid = "\n".join(f"- {item}" for item in anti_patterns)
        avoid_section = f"\n\n## Avoid from failed runs\n\n{avoid}" if avoid else ""
        return (
            f"# {task_key}\n\n"
            "This is a reviewable workflow distilled from successful agent runs.\n\n"
            f"## Workflow\n\n{workflow}"
            f"{learned_section}\n\n"
            f"{avoid_section}\n\n"
            "## Verification\n\n"
            "Confirm the requested outcome, preserve evidence, and report failures explicitly.\n"
        )
