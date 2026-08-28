from __future__ import annotations

import json
import re
from pathlib import Path


PACK_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")


def initialize_jurisdiction(
    output_path: str | Path,
    pack_id: str,
    name: str,
    language: str,
) -> Path:
    if not PACK_ID_RE.fullmatch(pack_id):
        raise ValueError("Pack ID must be 2-32 lowercase letters, digits, or hyphens")
    root = Path(output_path).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Refusing to initialize non-empty directory: {root}")
    for directory in ("tree", "catalog", "evidence", "baselines", "context", "research"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": "1.0",
        "id": pack_id,
        "name": name,
        "language": language,
        "root_node_ids": [pack_id],
        "coverage": "scaffold",
    }
    (root / "pack.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    root_node = {
        "id": pack_id,
        "kind": "jurisdiction",
        "level": 0,
        "title": name,
        "summary": "Jurisdiction overview pending primary-source research.",
        "parent_id": None,
        "child_ids": [],
        "coverage": "scaffold",
    }
    (root / "tree" / "nodes.jsonl").write_text(
        json.dumps(root_node, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    (root / "catalog" / "sources.jsonl").write_text("", encoding="utf-8")
    (root / "research" / "README.md").write_text(
        "# Research Inbox\n\nStore reviewed source-candidate notes here. Canonical sources belong in `catalog/sources.jsonl`.\n",
        encoding="utf-8",
    )
    return root