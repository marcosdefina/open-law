from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .model import JurisdictionPack


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _hash_value(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def build_snapshot(pack: JurisdictionPack) -> dict[str, Any]:
    pack.require_valid()
    nodes = {node_id: _hash_value(node) for node_id, node in sorted(pack.nodes.items())}
    context: dict[str, str] = {}
    for relative_path in sorted(pack.manifest.get("context_layers", [])):
        context_path = (pack.root / relative_path).resolve()
        if pack.root not in context_path.parents or not context_path.is_file():
            raise FileNotFoundError(f"Missing context layer: {relative_path}")
        context[relative_path] = hashlib.sha256(context_path.read_bytes()).hexdigest()
    evaluations: dict[str, str] = {}
    for relative_path in sorted(pack.manifest.get("evaluation_files", [])):
        evaluation_path = (pack.root / relative_path).resolve()
        if pack.root not in evaluation_path.parents or not evaluation_path.is_file():
            raise FileNotFoundError(f"Missing evaluation file: {relative_path}")
        evaluations[relative_path] = hashlib.sha256(evaluation_path.read_bytes()).hexdigest()
    sources: dict[str, dict[str, str]] = {}
    for source_id, source in sorted(pack.sources.items()):
        content_path = (pack.root / source["content_path"]).resolve()
        content_hash = hashlib.sha256(content_path.read_bytes()).hexdigest()
        sources[source_id] = {
            "record_sha256": _hash_value(source),
            "content_sha256": content_hash,
        }
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "pack_id": pack.manifest["id"],
        "manifest_sha256": _hash_value(pack.manifest),
        "context": context,
        "evaluations": evaluations,
        "nodes": nodes,
        "sources": sources,
    }
    payload["snapshot_sha256"] = _hash_value(payload)
    return payload


def verify_snapshot(snapshot: dict[str, Any]) -> bool:
    expected = snapshot.get("snapshot_sha256")
    payload = {key: value for key, value in snapshot.items() if key != "snapshot_sha256"}
    return isinstance(expected, str) and expected == _hash_value(payload)


def _diff_mapping(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[str]]:
    before_ids = set(before)
    after_ids = set(after)
    return {
        "added": sorted(after_ids - before_ids),
        "removed": sorted(before_ids - after_ids),
        "changed": sorted(key for key in before_ids & after_ids if before[key] != after[key]),
    }


def compare_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    context_drift = _diff_mapping(before.get("context", {}), after.get("context", {}))
    evaluation_drift = _diff_mapping(before.get("evaluations", {}), after.get("evaluations", {}))
    node_drift = _diff_mapping(before.get("nodes", {}), after.get("nodes", {}))
    source_drift = _diff_mapping(before.get("sources", {}), after.get("sources", {}))
    manifest_changed = before.get("manifest_sha256") != after.get("manifest_sha256")
    changed = (
        manifest_changed
        or any(context_drift.values())
        or any(evaluation_drift.values())
        or any(node_drift.values())
        or any(source_drift.values())
    )
    return {
        "status": "drift" if changed else "clean",
        "manifest_changed": manifest_changed,
        "context": context_drift,
        "evaluations": evaluation_drift,
        "nodes": node_drift,
        "sources": source_drift,
        "before_snapshot_sha256": before.get("snapshot_sha256"),
        "after_snapshot_sha256": after.get("snapshot_sha256"),
    }


def write_snapshot(pack: JurisdictionPack, output_path: str | Path) -> dict[str, Any]:
    snapshot = build_snapshot(pack)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return snapshot