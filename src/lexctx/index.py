from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from .model import JurisdictionPack


TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _fragments(text: str) -> list[str]:
    paragraphs = [" ".join(block.split()) for block in re.split(r"\n\s*\n", text) if block.strip()]
    return paragraphs or ([" ".join(text.split())] if text.strip() else [])


def build_index(pack: JurisdictionPack, db_path: str | Path) -> dict[str, Any]:
    issues = pack.validate()
    if issues:
        raise ValueError(f"Cannot index invalid pack: {issues[0].code} {issues[0].path}")
    from .evidence import build_snapshot

    snapshot_hash = build_snapshot(pack)["snapshot_sha256"]
    destination = Path(db_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    connection = sqlite3.connect(destination)
    try:
        connection.executescript(
            """
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE VIRTUAL TABLE search USING fts5(
                record_kind UNINDEXED,
                record_id UNINDEXED,
                title,
                body,
                locator UNINDEXED,
                tokenize='unicode61 remove_diacritics 2'
            );
            """
        )
        connection.execute("INSERT INTO metadata VALUES (?, ?)", ("pack_id", pack.manifest["id"]))
        connection.execute("INSERT INTO metadata VALUES (?, ?)", ("snapshot_sha256", snapshot_hash))
        row_count = 0
        for node_id, node in sorted(pack.nodes.items()):
            path = " > ".join(layer["title"] for layer in pack._path_to_unchecked(node_id))
            body = " ".join(
                [node.get("summary", ""), " ".join(str(item) for item in node.get("keywords", []))]
            )
            connection.execute(
                "INSERT INTO search VALUES (?, ?, ?, ?, ?)",
                ("node", node_id, node["title"], body, path),
            )
            row_count += 1
        for source_id, source in sorted(pack.sources.items()):
            try:
                source_text = pack.source_content(source_id)
            except TypeError:
                continue
            for index, fragment in enumerate(_fragments(source_text), 1):
                connection.execute(
                    "INSERT INTO search VALUES (?, ?, ?, ?, ?)",
                    ("source", source_id, source["title"], fragment, f"paragraph {index}"),
                )
                row_count += 1
        connection.commit()
    finally:
        connection.close()
    return {"status": "built", "db": str(destination), "rows": row_count}


def _query(value: str) -> str:
    terms = [token.casefold().replace('"', '""') for token in TOKEN_RE.findall(value) if len(token) > 1]
    if not terms:
        raise ValueError("Search query has no usable terms")
    return " OR ".join(f'"{term}"*' for term in terms)


def search_index(
    db_path: str | Path,
    query: str,
    limit: int = 10,
    pack: JurisdictionPack | None = None,
) -> list[dict[str, Any]]:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        if pack is not None:
            from .evidence import build_snapshot

            pack.require_valid()
            metadata = dict(connection.execute("SELECT key, value FROM metadata").fetchall())
            if metadata.get("pack_id") != pack.manifest.get("id"):
                raise ValueError("Search index belongs to a different jurisdiction pack")
            current_hash = build_snapshot(pack)["snapshot_sha256"]
            if metadata.get("snapshot_sha256") != current_hash:
                raise ValueError("Search index is stale; rebuild it for the current pack snapshot")
        rows = connection.execute(
            """
            SELECT record_kind, record_id, title, locator,
                   snippet(search, 3, '[', ']', ' ... ', 24) AS excerpt,
                   bm25(search) AS rank
            FROM search
            WHERE search MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (_query(query), limit),
        ).fetchall()
    finally:
        connection.close()
    return [dict(row) for row in rows]