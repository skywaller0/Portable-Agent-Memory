"""Zero-dependency PAM example."""

from pathlib import Path

from pam import Feedback, MemoryKind, PAMService, Scope
from pam.config import PAMConfig

home = Path(".pam-example")
service = PAMService(PAMConfig.defaults(home))
service.initialize()

scope = Scope(user_id="alice", project_id="demo")
service.remember(
    "Alice prefers Python and requires tests for every change.",
    memory_kind=MemoryKind.PREFERENCE,
    scope=scope,
)

for index in range(3):
    service.feedback(
        Feedback(
            run_id=f"run-{index}",
            task_key="debug-fastapi",
            outcome="success",
            score=0.9,
            scope=scope,
            trace=(
                {"action": "Inspect logs"},
                {"action": "Create a minimal reproduction"},
                {"action": "Run tests"},
            ),
        )
    )

print([result.to_dict() for result in service.recall("Python", scope=scope)])
print([candidate.to_dict() for candidate in service.distill_candidates()])

