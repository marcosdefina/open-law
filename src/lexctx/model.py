from __future__ import annotations

import hashlib
import json
import re
import sysconfig
import urllib.parse
from datetime import date, datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import jsonschema


FORMAT_CHECKER = jsonschema.FormatChecker()


def _strict_date(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _strict_datetime(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
        value,
    ):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _strict_uri(value: object) -> bool:
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    parsed = urllib.parse.urlparse(value)
    return bool(parsed.scheme and (parsed.netloc or parsed.scheme not in {"http", "https"}))


FORMAT_CHECKER.checks("date")(_strict_date)
FORMAT_CHECKER.checks("date-time")(_strict_datetime)
FORMAT_CHECKER.checks("uri")(_strict_uri)


LOD_KINDS = (
    "jurisdiction",
    "domain",
    "topic",
    "rule",
    "authority",
    "provision",
)

SOURCE_FIELDS = (
    "id",
    "title",
    "source_type",
    "authority",
    "canonical_url",
    "capture_kind",
    "retrieved_at",
    "language",
    "license",
    "media_type",
    "content_path",
    "sha256",
    "byte_size",
    "status",
)


class EvidenceIntegrityError(ValueError):
    """Raised when source bytes do not match their catalog record."""


class PackValidationError(ValueError):
    """Raised when a consumer attempts to use an invalid jurisdiction pack."""

    def __init__(self, issues: list[ValidationIssue]) -> None:
        self.issues = issues
        summary = "; ".join(f"{issue.code} {issue.path}" for issue in issues[:5])
        super().__init__(f"Jurisdiction pack is invalid: {summary}")


def distribution_data_root() -> Path:
    return Path(sysconfig.get_path("data")) / "share" / "open-law"


def load_schema(name: str) -> dict[str, Any]:
    candidates = (
        Path(__file__).parents[2] / "schemas" / name,
        distribution_data_root() / "schemas" / name,
    )
    for candidate in candidates:
        if candidate.is_file():
            return json.loads(candidate.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"Missing bundled schema: {name}")


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    path: str


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number}: expected a JSON object")
        records.append(value)
    return records


def _index(records: Iterable[dict[str, Any]], key: str, path: Path) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for record in records:
        identifier = record.get(key)
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(f"{path}: every record requires a non-empty {key!r}")
        if identifier in indexed:
            raise ValueError(f"{path}: duplicate {key} {identifier!r}")
        indexed[identifier] = record
    return indexed


class JurisdictionPack:
    """A navigable legal knowledge tree backed by a source catalog."""

    def __init__(
        self,
        root: Path,
        manifest: dict[str, Any],
        nodes: dict[str, dict[str, Any]],
        sources: dict[str, dict[str, Any]],
    ) -> None:
        self.root = root
        self.manifest = manifest
        self.nodes = nodes
        self.sources = sources

    @classmethod
    def load(cls, root: str | Path) -> JurisdictionPack:
        pack_root = Path(root).resolve()
        manifest_path = pack_root / "pack.json"
        node_path = pack_root / "tree" / "nodes.jsonl"
        source_path = pack_root / "catalog" / "sources.jsonl"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError(f"{manifest_path}: expected a JSON object")
        nodes = _index(_read_jsonl(node_path), "id", node_path)
        sources = _index(_read_jsonl(source_path), "id", source_path)
        return cls(pack_root, manifest, nodes, sources)

    def validate(self) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        self._validate_schemas(issues)
        self._validate_manifest(issues)
        self._validate_declared_files(issues)
        self._validate_tree(issues)
        self._validate_sources(issues)
        return issues

    def require_valid(self) -> None:
        issues = self.validate()
        if issues:
            raise PackValidationError(issues)

    def _validate_schemas(self, issues: list[ValidationIssue]) -> None:
        checks = (
            ("pack.schema.json", [("pack.json", self.manifest)]),
            (
                "node.schema.json",
                [(f"tree/nodes.jsonl#{node_id}", node) for node_id, node in self.nodes.items()],
            ),
            (
                "source.schema.json",
                [(f"catalog/sources.jsonl#{source_id}", source) for source_id, source in self.sources.items()],
            ),
        )
        for schema_name, records in checks:
            validator = jsonschema.Draft202012Validator(
                load_schema(schema_name),
                format_checker=FORMAT_CHECKER,
            )
            for record_path, record in records:
                for error in validator.iter_errors(record):
                    location = ".".join(str(part) for part in error.absolute_path)
                    message = f"{location}: {error.message}" if location else error.message
                    issues.append(ValidationIssue("schema.invalid", message, record_path))

    def _validate_declared_files(self, issues: list[ValidationIssue]) -> None:
        for relative_path in self.manifest.get("context_layers", []):
            candidate = (self.root / relative_path).resolve()
            if self.root not in candidate.parents:
                issues.append(ValidationIssue("context.path_escape", "Context path leaves pack root", relative_path))
            elif not candidate.is_file():
                issues.append(ValidationIssue("context.file_missing", "Declared context file is missing", relative_path))
        evaluation_validator = jsonschema.Draft202012Validator(
            load_schema("evaluation.schema.json"),
            format_checker=FORMAT_CHECKER,
        )
        for relative_path in self.manifest.get("evaluation_files", []):
            candidate = (self.root / relative_path).resolve()
            if self.root not in candidate.parents:
                issues.append(ValidationIssue("evaluation.path_escape", "Evaluation path leaves pack root", relative_path))
                continue
            if not candidate.is_file():
                issues.append(ValidationIssue("evaluation.file_missing", "Declared evaluation file is missing", relative_path))
                continue
            try:
                records = _read_jsonl(candidate)
            except (json.JSONDecodeError, ValueError) as error:
                issues.append(ValidationIssue("evaluation.parse_error", str(error), relative_path))
                continue
            for index, record in enumerate(records, 1):
                for error in evaluation_validator.iter_errors(record):
                    issues.append(
                        ValidationIssue(
                            "evaluation.schema_invalid",
                            error.message,
                            f"{relative_path}#{index}",
                        )
                    )

    def path_to(self, node_id: str) -> list[dict[str, Any]]:
        self.require_valid()
        return self._path_to_unchecked(node_id)

    def _path_to_unchecked(self, node_id: str) -> list[dict[str, Any]]:
        if node_id not in self.nodes:
            raise KeyError(node_id)
        path: list[dict[str, Any]] = []
        seen: set[str] = set()
        current_id: str | None = node_id
        while current_id is not None:
            if current_id in seen:
                raise ValueError(f"Cycle detected while resolving {node_id}")
            seen.add(current_id)
            node = self.nodes[current_id]
            path.append(node)
            current_id = node.get("parent_id")
        path.reverse()
        return path

    def source_content(self, source_id: str) -> str:
        self.require_valid()
        return self._source_content_unchecked(source_id)

    def _source_content_unchecked(self, source_id: str) -> str:
        source = self.sources[source_id]
        media_type = str(source.get("media_type", ""))
        if not (
            media_type.startswith("text/")
            or media_type in {"application/json", "application/ld+json"}
        ):
            raise TypeError(
                f"Source {source_id} is {media_type or 'binary'}; add a text derivative for search"
            )
        return self._source_bytes_unchecked(source_id).decode("utf-8")

    def source_bytes(self, source_id: str) -> bytes:
        self.require_valid()
        return self._source_bytes_unchecked(source_id)

    def _source_bytes_unchecked(self, source_id: str) -> bytes:
        source = self.sources[source_id]
        candidate = (self.root / source["content_path"]).resolve()
        if self.root not in candidate.parents:
            raise ValueError(f"Source path escapes pack root: {source_id}")
        content = candidate.read_bytes()
        actual_hash = hashlib.sha256(content).hexdigest()
        if actual_hash != source.get("sha256"):
            raise EvidenceIntegrityError(
                f"Source {source_id} hash mismatch: expected {source.get('sha256')}, found {actual_hash}"
            )
        if len(content) != source.get("byte_size"):
            raise EvidenceIntegrityError(
                f"Source {source_id} size mismatch: expected {source.get('byte_size')}, found {len(content)}"
            )
        return content

    def _validate_manifest(self, issues: list[ValidationIssue]) -> None:
        for field in ("schema_version", "id", "name", "language", "root_node_ids"):
            if not self.manifest.get(field):
                issues.append(ValidationIssue("manifest.missing", f"Missing {field}", "pack.json"))
        root_ids = self.manifest.get("root_node_ids", [])
        if not isinstance(root_ids, list):
            return
        for root_id in root_ids:
            if not isinstance(root_id, str):
                continue
            if root_id not in self.nodes:
                issues.append(
                    ValidationIssue("manifest.root_missing", f"Unknown root node {root_id}", "pack.json")
                )

    def _validate_tree(self, issues: list[ValidationIssue]) -> None:
        for node_id, node in self.nodes.items():
            path = f"tree/nodes.jsonl#{node_id}"
            kind = node.get("kind")
            if kind not in LOD_KINDS:
                issues.append(ValidationIssue("node.kind", f"Unknown kind {kind!r}", path))
                continue
            expected_level = LOD_KINDS.index(kind)
            if node.get("level") != expected_level:
                issues.append(
                    ValidationIssue(
                        "node.level",
                        f"{kind} nodes must use level {expected_level}",
                        path,
                    )
                )
            parent_id = node.get("parent_id")
            if parent_id is not None:
                if not isinstance(parent_id, str):
                    continue
                parent = self.nodes.get(parent_id)
                if parent is None:
                    issues.append(ValidationIssue("node.parent_missing", f"Unknown parent {parent_id}", path))
                else:
                    parent_children = parent.get("child_ids", [])
                    if not isinstance(parent_children, list) or node_id not in parent_children:
                        issues.append(
                            ValidationIssue(
                                "node.parent_not_reciprocal",
                                f"Parent {parent_id} does not list this child",
                                path,
                            )
                        )
                    if node.get("level") != parent.get("level", -2) + 1:
                        issues.append(
                            ValidationIssue(
                                "node.level_jump",
                                "Child level must be exactly one deeper than its parent",
                                path,
                            )
                        )
            child_ids = node.get("child_ids", [])
            if not isinstance(child_ids, list):
                child_ids = []
            for child_id in child_ids:
                if not isinstance(child_id, str):
                    continue
                child = self.nodes.get(child_id)
                if child is None:
                    issues.append(ValidationIssue("node.child_missing", f"Unknown child {child_id}", path))
                elif child.get("parent_id") != node_id:
                    issues.append(
                        ValidationIssue(
                            "node.child_not_reciprocal",
                            f"Child {child_id} points to {child.get('parent_id')!r}",
                            path,
                        )
                    )
            citations = node.get("citations", [])
            if not isinstance(citations, list):
                citations = []
            for citation in citations:
                if not isinstance(citation, dict):
                    continue
                source_id = citation.get("source_id")
                if not isinstance(source_id, str) or source_id not in self.sources:
                    issues.append(
                        ValidationIssue("citation.source_missing", f"Unknown source {source_id}", path)
                    )
                if not citation.get("locator"):
                    issues.append(
                        ValidationIssue("citation.locator_missing", "Citation requires a locator", path)
                    )
                anchors = citation.get("anchors", [])
                if not isinstance(anchors, list):
                    anchors = []
                if kind == "provision" and not anchors:
                    issues.append(
                        ValidationIssue(
                            "citation.anchors_missing",
                            "Provision citation requires exact source anchors",
                            path,
                        )
                    )
                if isinstance(source_id, str) and source_id in self.sources:
                    try:
                        source_text = self._source_content_unchecked(source_id)
                    except (
                        EvidenceIntegrityError,
                        KeyError,
                        OSError,
                        TypeError,
                        UnicodeDecodeError,
                        ValueError,
                    ):
                        source_text = ""
                    for anchor in anchors:
                        if not isinstance(anchor, str) or not anchor or anchor not in source_text:
                            issues.append(
                                ValidationIssue(
                                    "citation.anchor_missing",
                                    f"Anchor not found in source {source_id}: {anchor!r}",
                                    path,
                                )
                            )
            if kind == "provision" and not citations:
                issues.append(
                    ValidationIssue("provision.uncited", "Provision nodes require a source citation", path)
                )
        self._validate_cycles(issues)
        self._validate_reachability(issues)

    def _validate_cycles(self, issues: list[ValidationIssue]) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node_id: str) -> None:
            if node_id in visiting:
                issues.append(
                    ValidationIssue("node.cycle", f"Cycle detected at {node_id}", "tree/nodes.jsonl")
                )
                return
            if node_id in visited or node_id not in self.nodes:
                return
            visiting.add(node_id)
            child_ids = self.nodes[node_id].get("child_ids", [])
            if isinstance(child_ids, list):
                for child_id in child_ids:
                    if isinstance(child_id, str):
                        visit(child_id)
            visiting.remove(node_id)
            visited.add(node_id)

        for node_id in self.nodes:
            visit(node_id)

    def _validate_reachability(self, issues: list[ValidationIssue]) -> None:
        reachable: set[str] = set()

        def collect(node_id: str) -> None:
            if node_id in reachable or node_id not in self.nodes:
                return
            reachable.add(node_id)
            child_ids = self.nodes[node_id].get("child_ids", [])
            if isinstance(child_ids, list):
                for child_id in child_ids:
                    if isinstance(child_id, str):
                        collect(child_id)

        root_ids = self.manifest.get("root_node_ids", [])
        if isinstance(root_ids, list):
            for root_id in root_ids:
                if isinstance(root_id, str):
                    collect(root_id)
        for node_id in sorted(set(self.nodes) - reachable):
            issues.append(
                ValidationIssue("node.unreachable", "Node is not reachable from a declared root", f"tree/nodes.jsonl#{node_id}")
            )

    def _validate_sources(self, issues: list[ValidationIssue]) -> None:
        for source_id, source in self.sources.items():
            path = f"catalog/sources.jsonl#{source_id}"
            for field in SOURCE_FIELDS:
                if source.get(field) in (None, ""):
                    issues.append(ValidationIssue("source.metadata_missing", f"Missing {field}", path))
            content_path = source.get("content_path")
            expected_hash = source.get("sha256")
            if not isinstance(content_path, str) or not content_path:
                issues.append(ValidationIssue("source.content_missing", "Missing content_path", path))
                continue
            candidate = (self.root / content_path).resolve()
            if self.root not in candidate.parents:
                issues.append(ValidationIssue("source.path_escape", "content_path leaves pack root", path))
                continue
            if not candidate.is_file():
                issues.append(ValidationIssue("source.file_missing", f"Missing {content_path}", path))
                continue
            actual_hash = hashlib.sha256(candidate.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                issues.append(
                    ValidationIssue(
                        "source.hash_mismatch",
                        f"Expected {expected_hash}, found {actual_hash}",
                        path,
                    )
                )
            if source.get("status") == "captured":
                expected_prefix = f"evidence/objects/sha256/{actual_hash[:2]}/{actual_hash}"
                if not str(content_path).startswith(expected_prefix):
                    issues.append(
                        ValidationIssue(
                            "source.not_content_addressed",
                            f"Captured source path must start with {expected_prefix}",
                            path,
                        )
                    )
            if source.get("capture_kind") == "derivative" and not source.get("provenance"):
                issues.append(
                    ValidationIssue(
                        "source.provenance_missing",
                        "Derivative source requires provenance metadata",
                        path,
                    )
                )
            expected_size = source.get("byte_size")
            if isinstance(expected_size, int) and candidate.stat().st_size != expected_size:
                issues.append(
                    ValidationIssue(
                        "source.size_mismatch",
                        f"Expected {expected_size}, found {candidate.stat().st_size}",
                        path,
                    )
                )
