from __future__ import annotations

import unittest
import json
import shutil
import tempfile
from pathlib import Path

from lexctx import JurisdictionPack, route_context
from lexctx.model import PackValidationError


FIXTURE = Path(__file__).parent / "fixtures" / "minimal-pack"


class NavigationTests(unittest.TestCase):
    def test_route_returns_progressive_levels_of_detail(self) -> None:
        routes = route_context(JurisdictionPack.load(FIXTURE), "repair covered defect", limit=1)

        self.assertEqual(
            ["jurisdiction", "domain", "topic", "rule", "authority", "provision"],
            [layer["kind"] for layer in routes[0]["layers"]],
        )
        self.assertEqual("xx.act-1.s1", routes[0]["matched_node_id"])

    def test_invalid_pack_cannot_be_routed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["coverage"] = "wishful"
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

            with self.assertRaises(PackValidationError):
                route_context(JurisdictionPack.load(copied), "repair")


if __name__ == "__main__":
    unittest.main()