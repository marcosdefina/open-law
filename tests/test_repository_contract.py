from __future__ import annotations

import json
import asyncio
import re
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

import jsonschema
from mcp.server.mcpserver.exceptions import UnexpectedToolError

from lexctx import JurisdictionPack, build_snapshot, compare_snapshots
from lexctx.evidence import verify_snapshot
from lexctx.mcp_server import PackRegistry, build_server
from lexctx.model import FORMAT_CHECKER


ROOT = Path(__file__).parents[1]


def frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        raise AssertionError(f"Missing frontmatter: {path}")
    end = lines.index("---", 1)
    values: dict[str, str] = {}
    for line in lines[1:end]:
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            values[key.strip()] = value.strip().strip('"\'')
    return values


class RepositoryContractTests(unittest.TestCase):
    def test_json_and_toml_files_parse(self) -> None:
        for path in list(ROOT.glob("schemas/*.json")) + [ROOT / ".vscode" / "mcp.json"]:
            json.loads(path.read_text(encoding="utf-8"))
        with (ROOT / "pyproject.toml").open("rb") as handle:
            tomllib.load(handle)

    def test_agents_and_skills_have_discovery_frontmatter(self) -> None:
        agents = list((ROOT / ".github" / "agents").glob("*.agent.md"))
        skills = list((ROOT / ".github" / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(agents), 7)
        self.assertGreaterEqual(len(skills), 6)
        for path in agents + skills:
            values = frontmatter(path)
            self.assertTrue(values.get("name"), path)
            self.assertTrue(values.get("description"), path)
        for path in skills:
            self.assertEqual(path.parent.name, frontmatter(path)["name"])

    def test_czech_pack_records_match_published_schemas(self) -> None:
        pack = JurisdictionPack.load(ROOT / "packs" / "czech")
        schemas = {
            "pack": json.loads((ROOT / "schemas" / "pack.schema.json").read_text(encoding="utf-8")),
            "node": json.loads((ROOT / "schemas" / "node.schema.json").read_text(encoding="utf-8")),
            "source": json.loads((ROOT / "schemas" / "source.schema.json").read_text(encoding="utf-8")),
            "evaluation": json.loads((ROOT / "schemas" / "evaluation.schema.json").read_text(encoding="utf-8")),
        }
        for schema in schemas.values():
            jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(pack.manifest, schemas["pack"])
        for node in pack.nodes.values():
            jsonschema.validate(node, schemas["node"])
        for source in pack.sources.values():
            jsonschema.validate(source, schemas["source"])
        for line in (pack.root / "evals" / "routing.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                jsonschema.validate(json.loads(line), schemas["evaluation"])

    def test_published_schemas_reject_undeclared_fields(self) -> None:
        for schema_path in ROOT.glob("schemas/*.json"):
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            self.assertFalse(schema.get("additionalProperties", True), schema_path)
            validator = jsonschema.Draft202012Validator(
                schema,
                format_checker=FORMAT_CHECKER,
            )
            errors = list(validator.iter_errors({"unexpected": True}))
            self.assertTrue(
                any(error.validator == "additionalProperties" for error in errors),
                schema_path,
            )

    def test_mcp_inventory_exposes_read_only_context_surface(self) -> None:
        async def inventory() -> tuple[set[str], set[str], set[str]]:
            server = build_server(PackRegistry(ROOT / "packs"))
            tools = {tool.name for tool in await server.list_tools()}
            resources = {str(resource.uri) for resource in await server.list_resources()}
            templates = {template.uri_template for template in await server.list_resource_templates()}
            return tools, resources, templates

        tools, resources, templates = asyncio.run(inventory())

        self.assertEqual(
            {
                "get_legal_node",
                "get_legal_source",
                "jurisdiction_drift",
                "list_jurisdictions",
                "route_legal_context",
                "search_legal_index",
                "validate_jurisdiction",
            },
            tools,
        )
        self.assertEqual({"legal-context://packs"}, resources)
        self.assertEqual(
            {
                "legal-context://{jurisdiction}/nodes/{node_id}",
                "legal-context://{jurisdiction}/sources/{source_id}",
            },
            templates,
        )

    def test_mcp_source_read_and_invalid_pack_gate(self) -> None:
        async def read_source():
            server = build_server(PackRegistry(ROOT / "packs"))
            return await server.call_tool(
                "get_legal_source",
                {
                    "jurisdiction": "czech",
                    "source_id": "cz-89-2012-tenancy",
                    "max_chars": 40,
                },
            )

        source_result = asyncio.run(read_source())
        self.assertFalse(source_result.is_error)
        self.assertTrue(source_result.structured_content["truncated"])

        with tempfile.TemporaryDirectory() as temp_dir:
            packs_root = Path(temp_dir) / "packs"
            bad_pack = packs_root / "bad"
            shutil.copytree(ROOT / "tests" / "fixtures" / "minimal-pack", bad_pack)
            manifest_path = bad_pack / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["id"] = "bad"
            manifest["coverage"] = "wishful"
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

            async def route_invalid():
                server = build_server(PackRegistry(packs_root))
                return await server.call_tool(
                    "route_legal_context",
                    {"jurisdiction": "bad", "question": "repair"},
                )

            with self.assertRaises(UnexpectedToolError):
                asyncio.run(route_invalid())

    def test_czech_baseline_is_valid_and_clean(self) -> None:
        pack = JurisdictionPack.load(ROOT / "packs" / "czech")
        baseline = json.loads((pack.root / "baselines" / "current.json").read_text(encoding="utf-8"))

        self.assertTrue(verify_snapshot(baseline))
        self.assertEqual("clean", compare_snapshots(baseline, build_snapshot(pack))["status"])

    def test_shareable_project_has_no_known_private_case_markers(self) -> None:
        forbidden = (
            "412" "2765",
            "lexia-" "legal-protection",
            "happy-" "house",
            "marcos" "defina",
            "still" "waters",
        )
        generated = {".git", ".venv", ".generated", "build", "dist", "__pycache__"}
        for path in ROOT.rglob("*"):
            relative = path.relative_to(ROOT)
            if not path.is_file() or any(
                part in generated or part.endswith(".egg-info") for part in relative.parts
            ):
                continue
            content = path.read_bytes().lower()
            filename = relative.as_posix().casefold()
            for marker in forbidden:
                self.assertNotIn(marker, filename, path)
                self.assertNotIn(marker.encode(), content, path)
            for pattern in (
                rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",
                rb"\bAKIA[0-9A-Z]{16}\b",
                rb"\bgh[pousr]_[A-Za-z0-9]{20,}\b",
                rb"\bsk-[A-Za-z0-9_-]{20,}\b",
                rb"/Users/[^/\s]+/",
                rb"[A-Za-z]:\\Users\\[^\\\s]+\\",
                rb"\b\d{6}/\d{3,4}\b",
                rb"\+420[\s-]*(?:\d[\s-]*){9}\b",
            ):
                self.assertIsNone(re.search(pattern, content), f"Sensitive pattern in {path}")


if __name__ == "__main__":
    unittest.main()