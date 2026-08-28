from __future__ import annotations

import asyncio
import os
from pathlib import Path

from lexctx.index import build_index, search_index
from lexctx.mcp_server import PackRegistry, build_server


def main() -> None:
    registry = PackRegistry()
    pack = registry.load_valid("czech")
    assert "[§ 2208 odst. 1]" in pack.source_content("cz-89-2012-tenancy")
    index = Path(os.environ["OPEN_LAW_INDEX_DIR"]) / "czech-search.sqlite"
    index.parent.mkdir(parents=True, exist_ok=True)
    build_index(pack, index)
    assert search_index(index, "vyúčtování námitky", limit=1, pack=pack)

    async def check_mcp() -> None:
        server = build_server(registry)
        assert len(await server.list_tools()) == 7
        result = await server.call_tool(
            "get_legal_source",
            {
                "jurisdiction": "czech",
                "source_id": "cz-89-2012-tenancy",
                "max_chars": 40,
            },
        )
        assert not result.is_error
        assert result.structured_content["truncated"]

    asyncio.run(check_mcp())
    print(f"installed smoke: {len(pack.nodes)} nodes, {len(pack.sources)} sources")


if __name__ == "__main__":
    main()