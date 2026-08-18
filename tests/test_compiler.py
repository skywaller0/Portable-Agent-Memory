from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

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

    def test_agent_skills_reject_slug_collisions(self) -> None:
        assets = [
            Asset(
                kind=AssetKind.SKILL,
                name="Build API",
                content="first",
                status=AssetStatus.ACTIVE,
            ),
            Asset(
                kind=AssetKind.SKILL,
                name="Build-API",
                content="second",
                status=AssetStatus.ACTIVE,
            ),
        ]
        with self.assertRaisesRegex(ValueError, "collide"):
            AssetCompiler().compile(assets, "agent-skills")

    def test_recompile_removes_files_from_previous_managed_snapshot(self) -> None:
        with TemporaryDirectory() as directory:
            output = Path(directory)
            asset = Asset(
                kind=AssetKind.SKILL,
                name="Retired Skill",
                content="old workflow",
                status=AssetStatus.ACTIVE,
            )
            AssetCompiler().compile([asset], "agent-skills").write_to(output)
            stale = output / "skills" / "retired-skill" / "SKILL.md"
            self.assertTrue(stale.is_file())
            AssetCompiler().compile([], "agent-skills").write_to(output)
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
