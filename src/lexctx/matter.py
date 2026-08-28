from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

from .model import FORMAT_CHECKER, load_schema


MATTER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
FACT_STATES = {"observed", "reported", "inferred", "disputed", "unknown"}
CLAIM_STATES = {"candidate", "supported", "contested", "rejected", "resolved"}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, records: list[dict[str, Any]], key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records.sort(key=lambda record: str(record.get(key, "")))
    path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False, sort_keys=True) for record in records)
        + ("\n" if records else ""),
        encoding="utf-8",
    )


class MatterWorkspace:
    """Case facts and evidence kept separate from legal authorities."""

    def __init__(self, root: Path, manifest: dict[str, Any]) -> None:
        self.root = root
        self.manifest = manifest

    @classmethod
    def initialize(cls, output_path: str | Path, matter_id: str, jurisdiction: str) -> MatterWorkspace:
        if not MATTER_ID_RE.fullmatch(matter_id):
            raise ValueError("Matter ID must be 2-64 lowercase letters, digits, or hyphens")
        root = Path(output_path).resolve()
        if root.exists() and any(root.iterdir()):
            raise FileExistsError(f"Refusing to initialize non-empty directory: {root}")
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        root.chmod(0o700)
        (root / ".gitignore").write_text("*\n!.gitignore\n", encoding="utf-8")
        for directory in ("catalog", "evidence/objects/sha256", "records", "outputs"):
            (root / directory).mkdir(parents=True, exist_ok=True)
        manifest = {
            "schema_version": "1.0",
            "id": matter_id,
            "jurisdiction": jurisdiction,
            "created_at": datetime.now(UTC).isoformat(),
            "privacy": "private-by-default",
        }
        (root / "matter.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        for relative in ("catalog/evidence.jsonl", "records/facts.jsonl", "records/events.jsonl", "records/claims.jsonl"):
            (root / relative).write_text("", encoding="utf-8")
        return cls(root, manifest)

    @classmethod
    def load(cls, root: str | Path) -> MatterWorkspace:
        matter_root = Path(root).resolve()
        manifest = json.loads((matter_root / "matter.json").read_text(encoding="utf-8"))
        return cls(matter_root, manifest)

    def add_evidence(
        self,
        *,
        evidence_id: str,
        title: str,
        input_path: str | Path,
        kind: str,
        occurred_at: str | None,
    ) -> dict[str, Any]:
        privacy_issues = self._privacy_issues()
        if privacy_issues:
            raise PermissionError(privacy_issues[0]["message"])
        source = Path(input_path).resolve()
        content = source.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        catalog_path = self.root / "catalog" / "evidence.jsonl"
        records = _read_jsonl(catalog_path)
        existing = next((item for item in records if item.get("id") == evidence_id), None)
        if existing is not None:
            if existing.get("sha256") == digest:
                return existing
            raise ValueError(
                f"Evidence ID {evidence_id!r} already identifies different bytes; use a new ID"
            )
        suffix = source.suffix.lower() if source.suffix and len(source.suffix) <= 12 else ".bin"
        destination = self.root / "evidence" / "objects" / "sha256" / digest[:2] / f"{digest}{suffix}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copyfile(source, destination)
        record = {
            "id": evidence_id,
            "title": title,
            "kind": kind,
            "occurred_at": occurred_at,
            "captured_at": datetime.now(UTC).isoformat(),
            "original_filename": source.name,
            "media_type": mimetypes.guess_type(source.name)[0] or "application/octet-stream",
            "content_path": destination.relative_to(self.root).as_posix(),
            "sha256": digest,
            "byte_size": len(content),
        }
        records.append(record)
        _write_jsonl(catalog_path, records, "id")
        return record

    def validate(self) -> list[dict[str, str]]:
        issues = self._privacy_issues()
        manifest_validator = jsonschema.Draft202012Validator(
            load_schema("matter.schema.json"),
            format_checker=FORMAT_CHECKER,
        )
        for error in manifest_validator.iter_errors(self.manifest):
            issues.append({"code": "matter.schema_invalid", "path": "matter.json", "message": error.message})
        evidence_records = _read_jsonl(self.root / "catalog" / "evidence.jsonl")
        evidence_validator = jsonschema.Draft202012Validator(
            load_schema("matter-evidence.schema.json"),
            format_checker=FORMAT_CHECKER,
        )
        evidence_ids: set[str] = set()
        for record in evidence_records:
            evidence_id = record.get("id")
            path = f"catalog/evidence.jsonl#{evidence_id}"
            for error in evidence_validator.iter_errors(record):
                issues.append({"code": "evidence.schema_invalid", "path": path, "message": error.message})
            if not isinstance(evidence_id, str) or not evidence_id:
                issues.append({"code": "evidence.id_missing", "path": path})
                continue
            if evidence_id in evidence_ids:
                issues.append({"code": "evidence.id_duplicate", "path": path})
            evidence_ids.add(evidence_id)
            raw_content_path = record.get("content_path")
            if not isinstance(raw_content_path, str) or not raw_content_path:
                continue
            content_path = (self.root / raw_content_path).resolve()
            if self.root not in content_path.parents or not content_path.is_file():
                issues.append({"code": "evidence.file_missing", "path": path})
                continue
            actual_hash = hashlib.sha256(content_path.read_bytes()).hexdigest()
            if actual_hash != record.get("sha256"):
                issues.append({"code": "evidence.hash_mismatch", "path": path})
            expected_prefix = f"evidence/objects/sha256/{actual_hash[:2]}/{actual_hash}"
            if not str(record.get("content_path", "")).startswith(expected_prefix):
                issues.append({"code": "evidence.not_content_addressed", "path": path})
            if content_path.stat().st_size != record.get("byte_size"):
                issues.append({"code": "evidence.size_mismatch", "path": path})
        facts = _read_jsonl(self.root / "records" / "facts.jsonl")
        self._validate_records(issues, facts, "fact", evidence_ids, FACT_STATES, "matter-fact.schema.json")
        events = _read_jsonl(self.root / "records" / "events.jsonl")
        self._validate_records(
            issues,
            events,
            "event",
            evidence_ids,
            None,
            "matter-event.schema.json",
            required=("id", "text", "occurred_at", "evidence_ids"),
        )
        claims = _read_jsonl(self.root / "records" / "claims.jsonl")
        self._validate_records(issues, claims, "claim", evidence_ids, CLAIM_STATES, "matter-claim.schema.json")
        return issues

    def _privacy_issues(self) -> list[dict[str, str]]:
        issues: list[dict[str, str]] = []
        ignore_path = self.root / ".gitignore"
        if not ignore_path.is_file() or ignore_path.read_text(encoding="utf-8") != "*\n!.gitignore\n":
            issues.append(
                {
                    "code": "matter.gitignore_missing",
                    "path": ".gitignore",
                    "message": "Matter root requires a deny-all Git ignore file",
                }
            )
        if os.name != "nt" and stat.S_IMODE(self.root.stat().st_mode) & 0o077:
            issues.append(
                {
                    "code": "matter.permissions_open",
                    "path": ".",
                    "message": "Matter root must not grant group or other permissions",
                }
            )
        return issues

    @staticmethod
    def _validate_records(
        issues: list[dict[str, str]],
        records: list[dict[str, Any]],
        record_kind: str,
        evidence_ids: set[str],
        allowed_states: set[str] | None,
        schema_name: str,
        required: tuple[str, ...] = ("id", "state", "text", "evidence_ids"),
    ) -> None:
        seen: set[str] = set()
        validator = jsonschema.Draft202012Validator(
            load_schema(schema_name),
            format_checker=FORMAT_CHECKER,
        )
        for record in records:
            record_id = record.get("id")
            path = f"records/{record_kind}s.jsonl#{record_id}"
            for error in validator.iter_errors(record):
                issues.append(
                    {
                        "code": f"{record_kind}.schema_invalid",
                        "path": path,
                        "message": error.message,
                    }
                )
            for field in required:
                if record.get(field) in (None, ""):
                    issues.append({"code": f"{record_kind}.field_missing", "path": path, "message": field})
            if not isinstance(record_id, str) or not record_id:
                issues.append({"code": f"{record_kind}.id_invalid", "path": path})
            elif record_id in seen:
                issues.append({"code": f"{record_kind}.id_duplicate", "path": path})
            else:
                seen.add(record_id)
            if allowed_states is not None and record.get("state") not in allowed_states:
                issues.append({"code": f"{record_kind}.state_invalid", "path": path})
            references = record.get("evidence_ids", [])
            if not isinstance(references, list):
                issues.append({"code": f"{record_kind}.evidence_invalid", "path": path})
                continue
            for evidence_id in references:
                if evidence_id not in evidence_ids:
                    issues.append({"code": f"{record_kind}.evidence_missing", "path": path})