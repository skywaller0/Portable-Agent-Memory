from __future__ import annotations

import unittest

from pam.compiler import AssetCompiler
from pam.models import Asset, AssetKind, AssetStatus


class CompilerTests(unittest.TestCase):
    def test_agent_skills_ignores_candidates(self) -> None:
        active = Asset(
            kind=AssetKind.SKILL,
            name="Debug FastAPI",
            description="Debug FastAPI failures.",
            content="# Workflow\n\nRun tests.",
            status=AssetStatus.ACTIVE,
        )
        candidate = Asset(
            kind=AssetKind.SKILL,
            name="Unsafe Candidate",
            content="Do not publish.",
            status=AssetStatus.CANDIDATE,
        )
        compilation = AssetCompiler().compile([active, candidate], "agent-skills")
        self.assertIn("skills/debug-fastapi/SKILL.md", compilation.files)
        self.assertNotIn("skills/unsafe-candidate/SKILL.md", compilation.files)
        self.assertIn("name: debug-fastapi", compilation.files["skills/debug-fastapi/SKILL.md"])


if __name__ == "__main__":
    unittest.main()
