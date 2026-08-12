from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pam.models import Asset, AssetKind, AssetStatus, Evidence, Scope
from pam.store import SQLiteStore
from pam.store_protocol import DataGovernanceStore, MaintenanceStore, Store


class SQLiteStoreContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(Path(self.temporary.name) / "pam.db")
        self.store.initialize()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_implements_structural_contract_and_capabilities(self) -> None:
        self.assertIsInstance(self.store, Store)
        self.assertIsInstance(self.store, MaintenanceStore)
        self.assertIsInstance(self.store, DataGovernanceStore)
        self.assertTrue(self.store.capabilities.transactions)
        self.assertTrue(self.store.capabilities.scope_deletion)

    def test_asset_evidence_search_and_audit_contract(self) -> None:
        evidence = self.store.save_evidence(Evidence(excerpt="portable memory"))
        asset = self.store.save_asset(
            Asset(
                kind=AssetKind.MEMORY,
                name="portable",
                content="portable memory",
                status=AssetStatus.ACTIVE,
                evidence_ids=(evidence.id,),
            )
        )
        self.assertEqual(self.store.get_asset(asset.id), asset)
        self.assertEqual(self.store.get_evidence(evidence.id), evidence)
        self.assertEqual(self.store.search("portable")[0].asset.id, asset.id)
        self.assertTrue(self.store.list_audit())

    def test_scope_delete_is_exact_and_preserves_shared_evidence(self) -> None:
        evidence = self.store.save_evidence(Evidence(excerpt="shared"))
        target = self.store.save_asset(
            Asset(
                kind=AssetKind.MEMORY,
                name="target",
                content="target",
                status=AssetStatus.ACTIVE,
                scope=Scope(project_id="one"),
                evidence_ids=(evidence.id,),
            )
        )
        survivor = self.store.save_asset(
            Asset(
                kind=AssetKind.MEMORY,
                name="survivor",
                content="survivor",
                status=AssetStatus.ACTIVE,
                scope=Scope(project_id="two"),
                evidence_ids=(evidence.id,),
            )
        )
        preview = self.store.scope_delete(
            Scope(project_id="one"), apply=False, actor="test"
        )
        self.assertEqual(preview["asset_ids"], [target.id])
        self.assertEqual(preview["evidence_count"], 0)
        self.store.scope_delete(Scope(project_id="one"), apply=True, actor="test")
        self.assertEqual(self.store.get_asset(survivor.id), survivor)
        self.assertEqual(self.store.get_evidence(evidence.id), evidence)
