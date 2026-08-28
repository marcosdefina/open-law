from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from lexctx import JurisdictionPack, build_snapshot, compare_snapshots
from lexctx.evidence import verify_snapshot, write_snapshot


FIXTURE = Path(__file__).parent / "fixtures" / "minimal-pack"


class EvidenceTests(unittest.TestCase):
    def test_snapshot_is_self_verifying_and_stable(self) -> None:
        pack = JurisdictionPack.load(FIXTURE)

        first = build_snapshot(pack)
        second = build_snapshot(pack)

        self.assertEqual(first, second)
        self.assertTrue(verify_snapshot(first))
        self.assertEqual("clean", compare_snapshots(first, second)["status"])

    def test_changed_evidence_is_reported_as_source_drift(self) -> None:
        before = build_snapshot(JurisdictionPack.load(FIXTURE))
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            old_evidence = copied / "evidence" / "objects" / "sha256" / "3f" / "3f25b393ab3d727f336d076f6d436f3dd30abb9a171357060919c03040e77ea6.txt"
            content = old_evidence.read_bytes() + b"Changed.\n"
            digest = hashlib.sha256(content).hexdigest()
            evidence = copied / "evidence" / "objects" / "sha256" / digest[:2] / f"{digest}.txt"
            evidence.parent.mkdir(parents=True)
            evidence.write_bytes(content)
            catalog_path = copied / "catalog" / "sources.jsonl"
            source = json.loads(catalog_path.read_text(encoding="utf-8"))
            source["content_path"] = evidence.relative_to(copied).as_posix()
            source["sha256"] = digest
            source["byte_size"] = len(content)
            catalog_path.write_text(json.dumps(source) + "\n", encoding="utf-8")
            after = build_snapshot(JurisdictionPack.load(copied))

        report = compare_snapshots(before, after)

        self.assertEqual("drift", report["status"])
        self.assertEqual(["xx-act-1"], report["sources"]["changed"])

    def test_changed_context_layer_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            context_dir = copied / "context"
            context_dir.mkdir()
            context_file = context_dir / "overview.md"
            context_file.write_text("Overview.\n", encoding="utf-8")
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["context_layers"] = ["context/overview.md"]
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            before = build_snapshot(JurisdictionPack.load(copied))
            context_file.write_text("Changed overview.\n", encoding="utf-8")
            after = build_snapshot(JurisdictionPack.load(copied))

        report = compare_snapshots(before, after)

        self.assertEqual(["context/overview.md"], report["context"]["changed"])

    def test_changed_evaluation_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            eval_dir = copied / "evals"
            eval_dir.mkdir()
            eval_file = eval_dir / "routing.jsonl"
            eval_file.write_text(
                '{"id":"one","query":"repair","expected_node_id":"xx.act-1.s1"}\n',
                encoding="utf-8",
            )
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["evaluation_files"] = ["evals/routing.jsonl"]
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            before = build_snapshot(JurisdictionPack.load(copied))
            eval_file.write_text(
                '{"id":"two","query":"defect","expected_node_id":"xx.act-1.s1"}\n',
                encoding="utf-8",
            )
            after = build_snapshot(JurisdictionPack.load(copied))

        report = compare_snapshots(before, after)

        self.assertEqual(["evals/routing.jsonl"], report["evaluations"]["changed"])

    def test_invalid_pack_cannot_be_baselined(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            source = copied / "evidence" / "objects" / "sha256" / "3f" / "3f25b393ab3d727f336d076f6d436f3dd30abb9a171357060919c03040e77ea6.txt"
            source.write_text("Changed.\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Jurisdiction pack is invalid"):
                write_snapshot(JurisdictionPack.load(copied), Path(temp_dir) / "baseline.json")

            with self.assertRaisesRegex(ValueError, "Jurisdiction pack is invalid"):
                build_snapshot(JurisdictionPack.load(copied))


if __name__ == "__main__":
    unittest.main()