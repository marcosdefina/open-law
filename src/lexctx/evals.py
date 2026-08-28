from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model import JurisdictionPack
from .navigation import route_context


def run_evaluations(pack: JurisdictionPack, eval_path: str | Path) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for raw_line in Path(eval_path).read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        case = json.loads(raw_line)
        routes = route_context(pack, case["query"], limit=case.get("limit", 3))
        matched_ids = [route["matched_node_id"] for route in routes]
        expected = case["expected_node_id"]
        max_rank = case.get("max_rank", 1)
        actual_rank = matched_ids.index(expected) + 1 if expected in matched_ids else None
        passed = actual_rank is not None and actual_rank <= max_rank
        results.append(
            {
                "id": case["id"],
                "query": case["query"],
                "expected_node_id": expected,
                "max_rank": max_rank,
                "actual_rank": actual_rank,
                "matched_node_ids": matched_ids,
                "passed": passed,
            }
        )
    passed_count = sum(1 for result in results if result["passed"])
    return {
        "status": "ok" if passed_count == len(results) else "error",
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "results": results,
    }