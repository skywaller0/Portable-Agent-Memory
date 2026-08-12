from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pam.config import PAMConfig
from pam.errors import ConfigValidationError, PermissionDeniedError
from pam.models import AssetStatus, Scope
from pam.service import PAMService


class V05Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / "home"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_config_rejects_unknown_wrong_type_and_external_data_path(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.initialize()
        path = self.home / "config.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["unknown"] = True
        path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(ConfigValidationError):
            PAMConfig.load(self.home)
        raw.pop("unknown")
        raw["allow_mcp_writes"] = 1
        path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(ConfigValidationError):
            PAMConfig.load(self.home)
        raw["allow_mcp_writes"] = True
        raw["database_path"] = str(self.home.parent / "outside.db")
        path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(ConfigValidationError):
            PAMConfig.load(self.home)

    def test_skill_validation_gate_and_audited_override(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.require_skill_validation = True
        config.validator_commands = {
            "pass": [sys.executable, "-c", "print('validated')"]
        }
        service = PAMService(config)
        service.initialize()
        skill = service.create_skill("safe", "Do the safe thing")
        with self.assertRaises(PermissionDeniedError):
            service.transition(skill.id, AssetStatus.ACTIVE, approved=True)
        validated = service.validate_skill(skill.id, "pass")
        self.assertTrue(validated.metadata["skill_validation"]["passed"])
        active = service.transition(validated.id, AssetStatus.ACTIVE, approved=True)
        self.assertEqual(active.status, AssetStatus.ACTIVE)

        override = service.create_skill("override", "Reviewed manually")
        with self.assertRaises(PermissionDeniedError):
            service.transition(
                override.id,
                AssetStatus.ACTIVE,
                approved=True,
                validation_override=True,
            )
        service.transition(
            override.id,
            AssetStatus.ACTIVE,
            approved=True,
            validation_override=True,
            override_reason="validator unavailable during recovery",
        )
        self.assertTrue(service.store.list_audit(action="skill_validation_override"))

    def test_failed_or_stale_skill_validation_cannot_promote(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.require_skill_validation = True
        config.validator_commands = {"fail": [sys.executable, "-c", "raise SystemExit(2)"]}
        service = PAMService(config)
        service.initialize()
        skill = service.create_skill("unsafe", "Initial")
        failed = service.validate_skill(skill.id, "fail")
        with self.assertRaises(PermissionDeniedError):
            service.transition(failed.id, AssetStatus.ACTIVE, approved=True)
        stale = replace(failed, content="Changed after validation", version=failed.version + 1)
        service.store.save_asset(stale)
        with self.assertRaises(PermissionDeniedError):
            service.transition(stale.id, AssetStatus.ACTIVE, approved=True)

    def test_scope_delete_rejects_empty_scope(self) -> None:
        service = PAMService(PAMConfig.defaults(self.home))
        service.initialize()
        with self.assertRaises(ValueError):
            service.store.scope_delete(Scope(), apply=False, actor="test")

    def test_retention_is_dry_run_and_preserves_live_history_chain(self) -> None:
        config = PAMConfig.defaults(self.home)
        config.retention_archived_days = 1
        config.retention_rejected_days = 1
        service = PAMService(config)
        service.initialize()
        old = service.remember("old fact")
        current = service.revise_memory(old.id, "current fact")
        rejected = service.create_skill("rejected", "never active")
        rejected = service.transition(rejected.id, AssetStatus.REJECTED)
        ancient = (datetime.now(UTC) - timedelta(days=10)).isoformat()
        archived = service.store.get_asset(old.id)
        service.store.save_asset(replace(archived, updated_at=ancient))
        service.store.save_asset(replace(rejected, updated_at=ancient))

        preview = service.retention(apply=False)
        self.assertNotIn(old.id, preview["asset_ids"])
        self.assertIn(rejected.id, preview["asset_ids"])
        self.assertEqual(service.store.get_asset(rejected.id).id, rejected.id)

        applied = service.retention(apply=True)
        self.assertEqual(applied["asset_ids"], [rejected.id])
        self.assertEqual(
            [item.id for item in service.memory_history(current.id)], [old.id, current.id]
        )
