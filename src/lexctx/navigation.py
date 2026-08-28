from __future__ import annotations

import re
from typing import Any

from .model import JurisdictionPack


TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in TOKEN_RE.findall(value) if len(token) > 1}


def _overlap(query_tokens: set[str], field_tokens: set[str]) -> int:
    matches = 0
    for query_token in query_tokens:
        if query_token in field_tokens:
            matches += 1
            continue
        if len(query_token) >= 5 and any(
            field_token.startswith(query_token) or query_token.startswith(field_token)
            for field_token in field_tokens
            if len(field_token) >= 5
        ):
            matches += 1
    return matches


def _score_node(node: dict[str, Any], query_tokens: set[str]) -> int:
    title = _tokens(str(node.get("title", "")))
    keywords = _tokens(" ".join(str(value) for value in node.get("keywords", [])))
    summary = _tokens(str(node.get("summary", "")))
    return (
        8 * _overlap(query_tokens, title)
        + 4 * _overlap(query_tokens, keywords)
        + _overlap(query_tokens, summary)
        + int(node.get("level", 0))
    )


def route_context(pack: JurisdictionPack, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Return ranked paths from jurisdiction overview to the most specific matching nodes."""

    pack.require_valid()
    query_tokens = _tokens(query)
    if not query_tokens:
        return []
    ranked = sorted(
        (
            (
                sum(_score_node(layer, query_tokens) for layer in pack._path_to_unchecked(node_id)),
                node_id,
            )
            for node_id, node in pack.nodes.items()
            if not node.get("child_ids")
        ),
        key=lambda item: (-item[0], -int(pack.nodes[item[1]].get("level", 0)), item[1]),
    )
    results: list[dict[str, Any]] = []
    for score, node_id in ranked:
        if score <= 0:
            continue
        path = pack._path_to_unchecked(node_id)
        inherited_coverage = "unclassified"
        layers: list[dict[str, Any]] = []
        for node in path:
            inherited_coverage = node.get("coverage", inherited_coverage)
            layers.append(
                {
                    "id": node["id"],
                    "kind": node["kind"],
                    "level": node["level"],
                    "title": node["title"],
                    "summary": node.get("summary", ""),
                    "coverage": inherited_coverage,
                    "citations": node.get("citations", []),
                }
            )
        results.append(
            {
                "score": score,
                "matched_node_id": node_id,
                "coverage": inherited_coverage,
                "layers": layers,
            }
        )
        if len(results) >= limit:
            break
    return results