from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .evidence import build_snapshot, compare_snapshots, verify_snapshot, write_snapshot
from .evals import run_evaluations
from .index import build_index, search_index
from .ingest import add_local_source, pull_source
from .matter import MatterWorkspace
from .model import JurisdictionPack
from .navigation import route_context
from .scaffold import initialize_jurisdiction


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="open-law", description="Open Law context toolkit")
    parser.add_argument("--pack", help="Path to a jurisdiction pack")
    commands = parser.add_subparsers(dest="command", required=True)

    initialize = commands.add_parser("init", help="Create a new jurisdiction-pack scaffold")
    initialize.add_argument("--out", required=True)
    initialize.add_argument("--id", required=True)
    initialize.add_argument("--name", required=True)
    initialize.add_argument("--language", required=True)

    matter_init = commands.add_parser("matter-init", help="Create a separate case-evidence workspace")
    matter_init.add_argument("--out", required=True)
    matter_init.add_argument("--id", required=True)
    matter_init.add_argument("--jurisdiction", required=True)

    matter_add = commands.add_parser("matter-evidence-add", help="Hash and catalog a case document")
    matter_add.add_argument("--matter", required=True)
    matter_add.add_argument("--evidence-id", required=True)
    matter_add.add_argument("--title", required=True)
    matter_add.add_argument("--file", required=True)
    matter_add.add_argument("--kind", default="document")
    matter_add.add_argument("--occurred-at")

    matter_validate = commands.add_parser("matter-validate", help="Validate a case-evidence workspace")
    matter_validate.add_argument("--matter", required=True)

    validate = commands.add_parser("validate", help="Validate graph, citations, files, and hashes")
    validate.add_argument("--json", action="store_true", help="Emit structured JSON")

    route = commands.add_parser("route", help="Find progressive context paths for a question")
    route.add_argument("query", nargs="+", help="Question or legal issue")
    route.add_argument("--limit", type=int, default=5)

    show = commands.add_parser("show", help="Show one node with its full context path")
    show.add_argument("node_id")

    source = commands.add_parser("source", help="Read one integrity-checked legal source")
    source.add_argument("source_id")
    source.add_argument("--max-chars", type=int, default=12000)

    baseline = commands.add_parser("baseline", help="Create a deterministic pack snapshot")
    baseline.add_argument("--out", required=True)

    drift = commands.add_parser("drift", help="Compare current state with a saved snapshot")
    drift.add_argument("--baseline", required=True)

    add_source = commands.add_parser("evidence-add", help="Add a local file to the evidence store")
    add_source.add_argument("--source-id", required=True)
    add_source.add_argument("--title", required=True)
    add_source.add_argument("--file", required=True)
    add_source.add_argument("--canonical-url", required=True)
    add_source.add_argument("--source-type", default="statute")
    add_source.add_argument("--authority", default="primary")
    add_source.add_argument("--language")
    add_source.add_argument("--license", default="unknown")

    pull = commands.add_parser("pull", help="Pull a declared source URL into immutable evidence")
    pull.add_argument("--source-id", required=True)
    pull.add_argument("--title")
    pull.add_argument("--url")
    pull.add_argument("--source-type", default="statute")
    pull.add_argument("--authority", default="primary")
    pull.add_argument("--language")
    pull.add_argument("--license", default="unknown")
    pull.add_argument("--max-bytes", type=int, default=50_000_000)
    pull.add_argument("--timeout", type=int, default=45)

    index = commands.add_parser("index", help="Build the local SQLite FTS index")
    index.add_argument("--db", required=True)

    search = commands.add_parser("search", help="Search a built SQLite FTS index")
    search.add_argument("query", nargs="+")
    search.add_argument("--db", required=True)
    search.add_argument("--limit", type=int, default=10)

    evaluate = commands.add_parser("eval", help="Run deterministic routing baselines")
    evaluate.add_argument("--file", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "init":
        created = initialize_jurisdiction(args.out, args.id, args.name, args.language)
        _print_json({"status": "created", "pack": str(created)})
        return 0
    if args.command == "matter-init":
        workspace = MatterWorkspace.initialize(args.out, args.id, args.jurisdiction)
        _print_json({"status": "created", "matter": str(workspace.root)})
        return 0
    if args.command == "matter-evidence-add":
        workspace = MatterWorkspace.load(args.matter)
        record = workspace.add_evidence(
            evidence_id=args.evidence_id,
            title=args.title,
            input_path=args.file,
            kind=args.kind,
            occurred_at=args.occurred_at,
        )
        _print_json(record)
        return 0
    if args.command == "matter-validate":
        workspace = MatterWorkspace.load(args.matter)
        issues = workspace.validate()
        _print_json({"status": "error" if issues else "ok", "issues": issues})
        return 1 if issues else 0
    if not args.pack:
        raise SystemExit("--pack is required for this command")
    pack = JurisdictionPack.load(args.pack)
    if args.command == "validate":
        issues = pack.validate()
        payload = {
            "status": "error" if issues else "ok",
            "pack_id": pack.manifest.get("id"),
            "node_count": len(pack.nodes),
            "source_count": len(pack.sources),
            "issues": [issue.__dict__ for issue in issues],
        }
        if args.json:
            _print_json(payload)
        else:
            print(f"{payload['status']}: {payload['node_count']} nodes, {payload['source_count']} sources")
            for issue in issues:
                print(f"- {issue.code} {issue.path}: {issue.message}")
        return 1 if issues else 0
    pack.require_valid()
    if args.command == "route":
        _print_json(route_context(pack, " ".join(args.query), limit=args.limit))
        return 0
    if args.command == "show":
        _print_json(pack.path_to(args.node_id))
        return 0
    if args.command == "source":
        source_record = pack.sources[args.source_id]
        try:
            content = pack.source_content(args.source_id)
        except TypeError:
            pack.source_bytes(args.source_id)
            _print_json(
                {
                    "source": source_record,
                    "content": None,
                    "text_available": False,
                    "truncated": False,
                }
            )
            return 0
        _print_json(
            {
                "source": source_record,
                "content": content[: args.max_chars],
                "text_available": True,
                "truncated": len(content) > args.max_chars,
            }
        )
        return 0
    if args.command == "baseline":
        _print_json(write_snapshot(pack, args.out))
        return 0
    if args.command == "drift":
        baseline_path = Path(args.baseline)
        before = json.loads(baseline_path.read_text(encoding="utf-8"))
        if not verify_snapshot(before):
            raise SystemExit(f"Invalid baseline hash: {baseline_path}")
        report = compare_snapshots(before, build_snapshot(pack))
        _print_json(report)
        return 1 if report["status"] == "drift" else 0
    if args.command == "evidence-add":
        record = add_local_source(
            pack.root,
            source_id=args.source_id,
            title=args.title,
            input_path=args.file,
            canonical_url=args.canonical_url,
            source_type=args.source_type,
            authority=args.authority,
            language=args.language or pack.manifest["language"],
            license_name=args.license,
        )
        _print_json(record)
        return 0
    if args.command == "pull":
        _print_json(
            pull_source(
                pack.root,
                args.source_id,
                timeout=args.timeout,
                title=args.title,
                canonical_url=args.url,
                source_type=args.source_type,
                authority=args.authority,
                language=args.language or pack.manifest["language"],
                license_name=args.license,
                max_bytes=args.max_bytes,
            )
        )
        return 0
    if args.command == "index":
        _print_json(build_index(pack, args.db))
        return 0
    if args.command == "search":
        _print_json(search_index(args.db, " ".join(args.query), limit=args.limit, pack=pack))
        return 0
    if args.command == "eval":
        report = run_evaluations(pack, args.file)
        _print_json(report)
        return 1 if report["failed"] else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())