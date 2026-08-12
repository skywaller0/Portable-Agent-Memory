from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from pam.config import default_home
from pam.models import Asset, AssetKind, Scope


class ModelTests(unittest.TestCase):
    def test_asset_round_trip(self) -> None:
        original = Asset(
            kind=AssetKind.MEMORY,
            name="Python preference",
            content="The user prefers Python.",
            scope=Scope(user_id="alice", project_id="demo"),
            confidence=0.9,
            evidence_ids=("ev_1",),
        )
        restored = Asset.from_dict(original.to_dict())
        self.assertEqual(original, restored)

    def test_invalid_confidence(self) -> None:
        with self.assertRaises(ValueError):
            Asset(kind=AssetKind.MEMORY, name="x", content="y", confidence=1.2)

    def test_scope_key_is_stable(self) -> None:
        self.assertEqual(Scope(user_id="u", project_id="p").key(), "*:u:p:*:*")

    def test_default_home_is_inside_repository(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(default_home(), Path(__file__).resolve().parents[1] / ".pam")


if __name__ == "__main__":
    unittest.main()
