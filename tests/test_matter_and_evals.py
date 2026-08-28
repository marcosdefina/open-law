from __future__ import annotations

import json
import stat
import tempfile
import unittest
from pathlib import Path

from lexctx import JurisdictionPack
from lexctx.evals import run_evaluations
from lexctx.matter import MatterWorkspace


PROJECT_ROOT = Path(__file__).parents[1]


class MatterAndEvaluationTests(unittest.TestCase):
    def test_matter_evidence_and_fact_references_validate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            matter = MatterWorkspace.initialize(root, "example-matter", "czech")
            self.assertEqual("*\n!.gitignore\n", (root / ".gitignore").read_text(encoding="utf-8"))
            self.assertEqual(0o700, stat.S_IMODE(root.stat().st_mode))
            source = Path(temp_dir) / "notice.txt"
            source.write_text("Notice delivered on 2026-01-02.\n", encoding="utf-8")
            matter.add_evidence(
                evidence_id="E001",
                title="Delivery notice",
                input_path=source,
                kind="notice",
                occurred_at="2026-01-02",
            )
            fact = {
                "id": "F001",
                "state": "observed",
                "text": "Notice was delivered on 2026-01-02.",
                "evidence_ids": ["E001"],
            }
            (root / "records" / "facts.jsonl").write_text(json.dumps(fact) + "\n", encoding="utf-8")

            self.assertEqual([], MatterWorkspace.load(root).validate())

    def test_missing_fact_evidence_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            MatterWorkspace.initialize(root, "example-matter", "czech")
            fact = {
                "id": "F001",
                "state": "reported",
                "text": "An event was reported.",
                "evidence_ids": ["E404"],
            }
            (root / "records" / "facts.jsonl").write_text(json.dumps(fact) + "\n", encoding="utf-8")

            issues = MatterWorkspace.load(root).validate()

        self.assertIn("fact.evidence_missing", {issue["code"] for issue in issues})

    def test_matter_evidence_id_cannot_be_rebound(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            matter = MatterWorkspace.initialize(root, "example-matter", "czech")
            first = Path(temp_dir) / "first.txt"
            second = Path(temp_dir) / "second.txt"
            first.write_text("First.\n", encoding="utf-8")
            second.write_text("Second.\n", encoding="utf-8")
            matter.add_evidence(
                evidence_id="E001",
                title="First",
                input_path=first,
                kind="document",
                occurred_at=None,
            )

            with self.assertRaisesRegex(ValueError, "new ID"):
                matter.add_evidence(
                    evidence_id="E001",
                    title="Second",
                    input_path=second,
                    kind="document",
                    occurred_at=None,
                )
            self.assertEqual(
                1,
                len(list((root / "evidence" / "objects" / "sha256").glob("*/*"))),
            )

    def test_events_and_duplicate_fact_ids_are_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            MatterWorkspace.initialize(root, "example-matter", "czech")
            duplicate = {"id": "F001", "state": "reported", "text": "Fact", "evidence_ids": []}
            (root / "records" / "facts.jsonl").write_text(
                json.dumps(duplicate) + "\n" + json.dumps(duplicate) + "\n",
                encoding="utf-8",
            )
            event = {"id": "EV001", "text": "Event", "occurred_at": "2026-01-01", "evidence_ids": ["missing"]}
            (root / "records" / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")

            issues = MatterWorkspace.load(root).validate()

        codes = {issue["code"] for issue in issues}
        self.assertIn("fact.id_duplicate", codes)
        self.assertIn("event.evidence_missing", codes)

    def test_removed_privacy_controls_fail_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            MatterWorkspace.initialize(root, "example-matter", "czech")
            (root / ".gitignore").unlink()
            root.chmod(0o755)

            issues = MatterWorkspace.load(root).validate()

        codes = {issue["code"] for issue in issues}
        self.assertIn("matter.gitignore_missing", codes)
        if __import__("os").name != "nt":
            self.assertIn("matter.permissions_open", codes)

    def test_removed_privacy_controls_block_ingestion(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            matter = MatterWorkspace.initialize(root, "example-matter", "czech")
            source = Path(temp_dir) / "private.txt"
            source.write_text("Private evidence.\n", encoding="utf-8")
            (root / ".gitignore").unlink()
            root.chmod(0o755)

            with self.assertRaises(PermissionError):
                matter.add_evidence(
                    evidence_id="E001",
                    title="Private evidence",
                    input_path=source,
                    kind="document",
                    occurred_at=None,
                )

            self.assertEqual([], list((root / "evidence" / "objects" / "sha256").glob("*/*")))

    def test_invalid_event_types_and_dates_fail_schema_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "matter"
            MatterWorkspace.initialize(root, "example-matter", "czech")
            event = {
                "id": "EV001",
                "text": 42,
                "occurred_at": "not-a-date",
                "evidence_ids": [],
            }
            (root / "records" / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")

            issues = MatterWorkspace.load(root).validate()

        self.assertIn("event.schema_invalid", {issue["code"] for issue in issues})

    def test_czech_routing_baseline(self) -> None:
        pack = JurisdictionPack.load(PROJECT_ROOT / "packs" / "czech")

        report = run_evaluations(pack, PROJECT_ROOT / "packs" / "czech" / "evals" / "routing.jsonl")

        self.assertEqual(0, report["failed"], report)
        self.assertTrue(all(result["actual_rank"] == 1 for result in report["results"]), report)


if __name__ == "__main__":
    unittest.main()