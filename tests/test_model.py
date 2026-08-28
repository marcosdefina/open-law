from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from lexctx import JurisdictionPack
from lexctx.model import PackValidationError


FIXTURE = Path(__file__).parent / "fixtures" / "minimal-pack"


class JurisdictionPackTests(unittest.TestCase):
    def test_valid_pack_has_no_issues(self) -> None:
        pack = JurisdictionPack.load(FIXTURE)

        self.assertEqual([], pack.validate())

    def test_broken_source_chain_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            node_path = copied / "tree" / "nodes.jsonl"
            nodes = [json.loads(line) for line in node_path.read_text(encoding="utf-8").splitlines()]
            nodes[-1]["citations"][0]["source_id"] = "missing-source"
            node_path.write_text(
                "\n".join(json.dumps(node, separators=(",", ":")) for node in nodes) + "\n",
                encoding="utf-8",
            )

            issues = JurisdictionPack.load(copied).validate()

        self.assertIn("citation.source_missing", {issue.code for issue in issues})

    def test_tampered_source_cannot_be_consumed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            evidence = copied / "evidence" / "objects" / "sha256" / "3f" / "3f25b393ab3d727f336d076f6d436f3dd30abb9a171357060919c03040e77ea6.txt"
            evidence.write_text("Tampered.\n", encoding="utf-8")
            pack = JurisdictionPack.load(copied)

            with self.assertRaises(PackValidationError) as raised:
                pack.source_content("xx-act-1")

        self.assertIn("source.hash_mismatch", {issue.code for issue in raised.exception.issues})

    def test_fabricated_locator_anchor_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            node_path = copied / "tree" / "nodes.jsonl"
            nodes = [json.loads(line) for line in node_path.read_text(encoding="utf-8").splitlines()]
            nodes[-1]["citations"][0]["anchors"] = ["Section 999999."]
            node_path.write_text(
                "\n".join(json.dumps(node, separators=(",", ":")) for node in nodes) + "\n",
                encoding="utf-8",
            )

            issues = JurisdictionPack.load(copied).validate()

        self.assertIn("citation.anchor_missing", {issue.code for issue in issues})

    def test_invalid_pack_coverage_is_rejected_by_runtime_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["coverage"] = "wishful"
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

            issues = JurisdictionPack.load(copied).validate()

        self.assertIn("schema.invalid", {issue.code for issue in issues})

    def test_invalid_source_timestamp_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            catalog_path = copied / "catalog" / "sources.jsonl"
            source = json.loads(catalog_path.read_text(encoding="utf-8"))
            source["retrieved_at"] = "yesterday"
            catalog_path.write_text(json.dumps(source) + "\n", encoding="utf-8")

            issues = JurisdictionPack.load(copied).validate()

        self.assertIn("schema.invalid", {issue.code for issue in issues})

    def test_malformed_citation_and_missing_file_report_issues_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            node_path = copied / "tree" / "nodes.jsonl"
            nodes = [json.loads(line) for line in node_path.read_text(encoding="utf-8").splitlines()]
            nodes[-1]["citations"] = [{"source_id": ["invalid"], "locator": 42, "anchors": "bad"}]
            node_path.write_text("\n".join(json.dumps(node) for node in nodes) + "\n", encoding="utf-8")
            source = copied / "evidence" / "objects" / "sha256" / "3f" / "3f25b393ab3d727f336d076f6d436f3dd30abb9a171357060919c03040e77ea6.txt"
            source.unlink()

            issues = JurisdictionPack.load(copied).validate()

        codes = {issue.code for issue in issues}
        self.assertIn("schema.invalid", codes)
        self.assertIn("source.file_missing", codes)


if __name__ == "__main__":
    unittest.main()