from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .evidence import build_snapshot, compare_snapshots, verify_snapshot
from .index import search_index
from .model import JurisdictionPack, distribution_data_root
from .navigation import route_context


class PackRegistry:
    def __init__(self, root: str | Path | None = None) -> None:
        configured = root or os.environ.get("OPEN_LAW_PACKS_DIR")
        if configured:
            self.root = Path(configured).resolve()
            return
        source_packs = Path(__file__).parents[2] / "packs"
        installed_packs = distribution_data_root() / "packs"
        self.root = next(
            (candidate.resolve() for candidate in (source_packs, installed_packs) if candidate.is_dir()),
            installed_packs.resolve(),
        )

    def pack_path(self, pack_id: str) -> Path:
        candidate = (self.root / pack_id).resolve()
        if self.root not in candidate.parents or not (candidate / "pack.json").is_file():
            raise KeyError(pack_id)
        return candidate

    def load(self, pack_id: str) -> JurisdictionPack:
        return JurisdictionPack.load(self.pack_path(pack_id))

    def load_valid(self, pack_id: str) -> JurisdictionPack:
        pack = self.load(pack_id)
        pack.require_valid()
        return pack

    def list(self) -> list[dict[str, Any]]:
        manifests: list[dict[str, Any]] = []
        if not self.root.is_dir():
            return manifests
        for manifest_path in sorted(self.root.glob("*/pack.json")):
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifests.append(
                {
                    "id": manifest.get("id"),
                    "name": manifest.get("name"),
                    "language": manifest.get("language"),
                    "coverage": manifest.get("coverage"),
                }
            )
        return manifests


def build_server(registry: PackRegistry | None = None):
    try:
        from mcp.server import MCPServer
    except ImportError as error:
        raise RuntimeError("Install the MCP extra: pip install 'open-law[mcp]'") from error

    packs = registry or PackRegistry()
    server = MCPServer("Open Law")

    @server.tool()
    def list_jurisdictions() -> list[dict[str, Any]]:
        """List installed jurisdiction packs and their coverage state."""
        return packs.list()

    @server.tool()
    def route_legal_context(jurisdiction: str, question: str, limit: int = 5) -> list[dict[str, Any]]:
        """Navigate from general legal context to specific authority for a question."""
        return route_context(packs.load_valid(jurisdiction), question, limit=limit)

    @server.tool()
    def get_legal_node(jurisdiction: str, node_id: str) -> list[dict[str, Any]]:
        """Return one legal node together with every broader parent layer."""
        return packs.load_valid(jurisdiction).path_to(node_id)

    @server.tool()
    def get_legal_source(jurisdiction: str, source_id: str, max_chars: int = 12000) -> dict[str, Any]:
        """Return bounded exact source text and its catalog metadata."""
        pack = packs.load_valid(jurisdiction)
        source = pack.sources[source_id]
        try:
            content = pack.source_content(source_id)
        except TypeError:
            pack.source_bytes(source_id)
            return {
                "source": source,
                "content": None,
                "text_available": False,
                "truncated": False,
            }
        return {
            "source": source,
            "content": content[:max_chars],
            "text_available": True,
            "truncated": len(content) > max_chars,
        }

    @server.tool()
    def validate_jurisdiction(jurisdiction: str) -> dict[str, Any]:
        """Validate graph integrity, citations, evidence files, and hashes."""
        pack = packs.load(jurisdiction)
        issues = pack.validate()
        return {"status": "error" if issues else "ok", "issues": [issue.__dict__ for issue in issues]}

    @server.tool()
    def search_legal_index(jurisdiction: str, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search a jurisdiction's generated full-text index."""
        index_root = Path(os.environ.get("OPEN_LAW_INDEX_DIR", Path.cwd() / ".generated")).resolve()
        db_path = index_root / f"{jurisdiction}-search.sqlite"
        if not db_path.is_file():
            raise FileNotFoundError(f"Build the index first: {db_path}")
        return search_index(db_path, query, limit=limit, pack=packs.load_valid(jurisdiction))

    @server.tool()
    def jurisdiction_drift(jurisdiction: str) -> dict[str, Any]:
        """Compare current legal context and evidence against its committed baseline."""
        pack = packs.load_valid(jurisdiction)
        baseline_path = pack.root / "baselines" / "current.json"
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        if not verify_snapshot(baseline):
            raise ValueError(f"Invalid baseline hash: {baseline_path}")
        return compare_snapshots(baseline, build_snapshot(pack))

    @server.resource("legal-context://packs")
    def pack_catalog() -> str:
        """Machine-readable catalog of installed jurisdiction packs."""
        return json.dumps(packs.list(), ensure_ascii=False, indent=2)

    @server.resource("legal-context://{jurisdiction}/nodes/{node_id}")
    def legal_node_resource(jurisdiction: str, node_id: str) -> str:
        """Progressive context path for one legal node."""
        return json.dumps(packs.load_valid(jurisdiction).path_to(node_id), ensure_ascii=False, indent=2)

    @server.resource("legal-context://{jurisdiction}/sources/{source_id}")
    def legal_source_resource(jurisdiction: str, source_id: str) -> str:
        """Catalog metadata for one primary or secondary legal source."""
        source = packs.load_valid(jurisdiction).sources[source_id]
        return json.dumps(source, ensure_ascii=False, indent=2)

    return server


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()