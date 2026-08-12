from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from pam.agentpack import AgentPack
from pam.config import PAMConfig
from pam.errors import AssetNotFoundError, PackValidationError
from pam.models import AssetStatus, Evidence, Scope
from pam.service import PAMService


class AgentPackTests(unittest.TestCase):
    def test_static_agentpack_1_0_fixture_remains_compatible(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload: dict[str, str] = {
                "manifest.json": json.dumps(
                    {
                        "format": "portable-agent-memory-agentpack",
                        "version": "1.0",
                        "created_at": "2026-01-01T00:00:00+00:00",
                        "asset_count": 1,
                        "counts": {"memory": 1, "role": 0, "skill": 0},
                    }
                ),
                "memorys/assets.jsonl": json.dumps(
                    json.loads(
                        (
                            Path(__file__).parent
                            / "fixtures"
                            / "agentpack_1_0_asset.json"
                        ).read_text("utf-8")
                    ),
                    separators=(",", ":"),
                )
                + "\n",
                "roles/assets.jsonl": "",
                "skills/assets.jsonl": "",
            }
            checksums = {
                name: hashlib.sha256(content.encode()).hexdigest()
                for name, content in payload.items()
            }
            pack = root / "fixture.agentpack"
            with zipfile.ZipFile(pack, "w") as archive:
                for name, content in payload.items():
                    archive.writestr(name, content)
                archive.writestr("checksums.json", json.dumps(checksums))
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            imported = AgentPack(target.store).import_pack(pack)
            self.assertEqual(imported[0].id, "asset_agentpack_v1_fixture")

    def test_explicit_empty_export_stays_empty(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            service = PAMService(PAMConfig.defaults(Path(directory) / "home"))
            service.initialize()
            service.remember("This must not be exported.")
            pack = AgentPack(service.store).export(Path(directory) / "empty.agentpack", assets=[])
            target = PAMService(PAMConfig.defaults(Path(directory) / "target"))
            target.initialize()
            self.assertEqual(AgentPack(target.store).import_pack(pack), [])

    def test_export_import_with_evidence(self) -> None:
        with (
            tempfile.TemporaryDirectory() as source_dir,
            tempfile.TemporaryDirectory() as target_dir,
        ):
            source = PAMService(PAMConfig.defaults(Path(source_dir)))
            source.initialize()
            memory = source.remember(
                "The project uses Python.",
                scope=Scope(project_id="pam"),
                evidence=Evidence(source_type="test", source_ref="run-1", excerpt="uses Python"),
            )
            skill = source.create_skill("run-tests", "Run all tests and report failures.")
            source.transition(skill.id, AssetStatus.ACTIVE, approved=True)
            pack = AgentPack(source.store).export(Path(source_dir) / "portable.agentpack")

            target = PAMService(PAMConfig.defaults(Path(target_dir)))
            target.initialize()
            imported = AgentPack(target.store).import_pack(pack)
            self.assertEqual({item.id for item in imported}, {memory.id, skill.id})
            self.assertEqual(target.store.get_evidence(memory.evidence_ids[0]).source_ref, "run-1")

    def test_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evil.agentpack"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("../outside.txt", "bad")
            service = PAMService(PAMConfig.defaults(Path(directory) / "home"))
            service.initialize()
            with self.assertRaises(PackValidationError):
                AgentPack(service.store).import_pack(path)

    def test_rejects_windows_style_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evil-windows.agentpack"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("..\\outside.txt", "bad")
            service = PAMService(PAMConfig.defaults(Path(directory) / "home"))
            service.initialize()
            with self.assertRaises(PackValidationError):
                AgentPack(service.store).preview(path)

    def test_export_includes_memory_history_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            old = source.remember("Runtime is Python 3.11")
            current = source.revise_memory(old.id, "Runtime is Python 3.12")
            pack = AgentPack(source.store).export(root / "history.agentpack")

            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            imported = AgentPack(target.store).import_pack(pack)
            self.assertEqual({item.id for item in imported}, {old.id, current.id})
            self.assertEqual(
                [item.id for item in target.memory_history(current.id)],
                [old.id, current.id],
            )

    def test_import_rejects_existing_ids_without_partial_writes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            memory = source.remember("Portable fact")
            pack = AgentPack(source.store).export(root / "portable.agentpack")

            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            AgentPack(target.store).import_pack(pack)
            before = target.store.list_assets(limit=100)
            with self.assertRaisesRegex(PackValidationError, "already exist"):
                AgentPack(target.store).import_pack(pack)
            after = target.store.list_assets(limit=100)
            self.assertEqual(before, after)
            self.assertEqual(after[0].id, memory.id)

    def test_import_overwrite_is_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            memory = source.remember("Portable fact")
            pack = AgentPack(source.store).export(root / "portable.agentpack")
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            AgentPack(target.store).import_pack(pack)
            imported = AgentPack(target.store).import_pack(pack, on_conflict="overwrite")
            self.assertEqual([item.id for item in imported], [memory.id])

    def test_export_without_history_is_self_contained(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            old = source.remember("Runtime is Python 3.11")
            current = source.revise_memory(old.id, "Runtime is Python 3.12")
            pack = AgentPack(source.store).export(
                root / "current.agentpack", include_history=False
            )
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            imported = AgentPack(target.store).import_pack(pack)
            self.assertEqual([item.id for item in imported], [current.id])
            self.assertNotIn("supersedes", imported[0].metadata)

    def test_export_import_preserves_skill_history(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            candidate = source.create_skill("review", "1. Read\n2. Test")
            active = source.transition(candidate.id, AssetStatus.ACTIVE, approved=True)
            revision = source.revise_skill(active.id, "1. Read\n2. Secure\n3. Test")
            current = source.transition(revision.id, AssetStatus.ACTIVE, approved=True)
            pack = AgentPack(source.store).export(root / "skill-history.agentpack")
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            AgentPack(target.store).import_pack(pack)
            self.assertEqual(
                [item.id for item in target.skill_history(current.id)],
                [active.id, current.id],
            )

    def test_import_rejects_active_conflict_key_collision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            incoming = source.remember(
                "Runtime is Python 3.12",
                scope=Scope(project_id="pam"),
                conflict_key="runtime",
            )
            pack = AgentPack(source.store).export(root / "collision.agentpack")
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            target.remember(
                "Runtime is Python 3.11",
                scope=Scope(project_id="pam"),
                conflict_key="runtime",
            )
            with self.assertRaisesRegex(PackValidationError, "active memory"):
                AgentPack(target.store).import_pack(pack)
            with self.assertRaisesRegex(PackValidationError, "active memory"):
                AgentPack(target.store).import_pack(pack, on_conflict="overwrite")
            with self.assertRaises(AssetNotFoundError):
                target.store.get_asset(incoming.id)

    def test_preview_is_read_only_and_reports_existing_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = PAMService(PAMConfig.defaults(root / "source"))
            source.initialize()
            memory = source.remember("Preview fact")
            pack = AgentPack(source.store).export(root / "preview.agentpack")
            target = PAMService(PAMConfig.defaults(root / "target"))
            target.initialize()
            preview = AgentPack(target.store).preview(pack)
            self.assertTrue(preview["valid"])
            self.assertEqual(preview["new_asset_ids"], [memory.id])
            self.assertEqual(target.store.list_assets(), [])
            AgentPack(target.store).import_pack(pack)
            existing = AgentPack(target.store).preview(pack)
            self.assertTrue(existing["would_reject"])
            self.assertEqual(existing["existing_asset_ids"], [memory.id])

    def test_rejects_pack_over_total_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pack = root / "large.agentpack"
            with zipfile.ZipFile(pack, "w") as archive:
                archive.writestr("payload.bin", b"x" * 1024)
            service = PAMService(PAMConfig.defaults(root / "home"))
            service.initialize()
            with self.assertRaisesRegex(PackValidationError, "total size"):
                AgentPack(service.store, max_total_size=100).preview(pack)

    def test_rejects_suspicious_compression_ratio(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pack = root / "ratio.agentpack"
            with zipfile.ZipFile(pack, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("payload.bin", b"0" * 10000)
            service = PAMService(PAMConfig.defaults(root / "home"))
            service.initialize()
            with self.assertRaisesRegex(PackValidationError, "compression ratio"):
                AgentPack(service.store, max_compression_ratio=2.0).preview(pack)


if __name__ == "__main__":
    unittest.main()
