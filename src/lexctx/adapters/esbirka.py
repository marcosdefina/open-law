from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import html.parser
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


DEFAULT_INDEX_URL = "https://opendata.eselpoint.gov.cz/datove-sady-esbirka/"
OPEN_DATA_ELI_BASE = "https://opendata.eselpoint.gov.cz/esel-esb/"
REQUIRED_CURRENT_DUMPS = ("001PravniAktZneni.json.gz", "006PravniAktMetadata.json.gz")


@dataclass(frozen=True)
class RemoteFile:
    name: str
    url: str
    size_bytes: int | None


@dataclass(frozen=True)
class TextFragment:
    order: str
    citation: str
    fragment_iri: str
    body_iri: str
    plain_text: str


class DirectoryLinkParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


class HTMLTextExtractor(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())

    def text(self) -> str:
        return " ".join(self.parts)


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    value = "".join(character for character in value if not unicodedata.combining(character))
    return re.sub(r"\s+", " ", value.casefold()).strip()


def normalize_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", normalize_text(value)).strip("_")


def safe_name(value: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9._-]+", "_", normalize_text(value))).strip("_") or "act"


def parse_human_size(value: str) -> int | None:
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([KMGTP]?)", value.strip(), re.IGNORECASE)
    if not match:
        return None
    scale = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}
    return int(float(match.group(1)) * scale[match.group(2).upper()])


def discover_dump_files(index_url: str, index_html: str) -> list[RemoteFile]:
    parser = DirectoryLinkParser()
    parser.feed(index_html)
    size_map: dict[str, int] = {}
    row_pattern = re.compile(
        r'href="([^"]+)"[^\n]*?</a>\s*</td>\s*<td[^>]*>[^<]*</td>\s*<td[^>]*>([^<]+)</td>',
        re.IGNORECASE,
    )
    for match in row_pattern.finditer(index_html):
        size = parse_human_size(match.group(2))
        if size is not None:
            size_map[urllib.parse.unquote(match.group(1))] = size
    files: list[RemoteFile] = []
    for href in parser.links:
        name = urllib.parse.unquote(href)
        if not name.endswith(".gz") or "/" in name.strip("/"):
            continue
        files.append(RemoteFile(name, urllib.parse.urljoin(index_url, href), size_map.get(name)))
    return sorted(files, key=lambda item: (int(re.match(r"^(\d+)", item.name).group(1)) if re.match(r"^(\d+)", item.name) else 10**9, item.name))


def _request_bytes(url: str, timeout: int, accept: str | None = None) -> bytes:
    headers = {"User-Agent": "open-law/0.1"}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as response:
        return response.read()


def download_dumps(
    out_dir: str | Path,
    *,
    index_url: str = DEFAULT_INDEX_URL,
    name_pattern: str = "",
    max_files: int = 0,
    list_only: bool = False,
    timeout: int = 60,
) -> dict[str, Any]:
    destination = Path(out_dir)
    index_html = _request_bytes(index_url, timeout).decode("utf-8", errors="replace")
    files = discover_dump_files(index_url, index_html)
    if name_pattern:
        pattern = re.compile(name_pattern)
        files = [item for item in files if pattern.search(item.name)]
    if max_files > 0:
        files = files[:max_files]
    records: list[dict[str, Any]] = []
    if not list_only:
        destination.mkdir(parents=True, exist_ok=True)
    for remote in files:
        record = asdict(remote)
        if not list_only:
            target = destination / remote.name
            content = _request_bytes(remote.url, timeout)
            if remote.size_bytes is not None and len(content) != remote.size_bytes:
                raise IOError(
                    f"Size mismatch for {remote.name}: expected {remote.size_bytes}, found {len(content)}"
                )
            target.write_bytes(content)
            record.update(
                {
                    "downloaded_size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        records.append(record)
    manifest = {
        "schema_version": "1.0",
        "source": index_url,
        "retrieved_at": datetime_now(),
        "files": records,
    }
    manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if not list_only:
        (destination / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return manifest


def datetime_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def load_gzip_json(path: str | Path) -> Any:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def pick_records(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    if isinstance(value, dict):
        for child in value.values():
            if isinstance(child, list) and all(isinstance(item, dict) for item in child):
                return child
    return []


def normalized_record(record: dict[str, Any]) -> dict[str, Any]:
    return {normalize_key(str(key)): value for key, value in record.items()}


def parse_date(value: str) -> dt.date | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def build_latest_versions(
    version_records: Iterable[dict[str, Any]],
    *,
    as_of: dt.date | None = None,
) -> dict[str, tuple[str, str]]:
    target_date = as_of or dt.date.today()
    candidates: dict[str, list[tuple[str, str, dt.date | None, dt.date | None]]] = {}
    for raw_record in version_records:
        record = normalized_record(raw_record)
        act_iri = str(record.get("akt_iri", "") or "").strip()
        version_eli = str(record.get("zneni_eli", "") or "").strip()
        effective_from = str(record.get("zneni_datum_ucinnosti_od", "") or "").strip()
        effective_to = str(record.get("zneni_datum_ucinnosti_do", "") or "").strip()
        if not act_iri or not version_eli or not effective_from:
            raise ValueError(
                "Malformed version record: act_iri, zneni_eli, and effective-from date are required"
            )
        start_date = parse_date(effective_from)
        end_date = parse_date(effective_to) if effective_to else None
        if start_date is None:
            raise ValueError(f"Invalid effective-from date for {act_iri}: {effective_from!r}")
        if effective_to and end_date is None:
            raise ValueError(f"Invalid effective-to date for {act_iri}: {effective_to!r}")
        if end_date is not None and end_date < start_date:
            raise ValueError(f"Effective interval ends before it starts for {act_iri}")
        candidates.setdefault(act_iri, []).append(
            (
                version_eli,
                effective_from,
                start_date,
                end_date,
            )
        )
    selected: dict[str, tuple[str, str]] = {}
    for act_iri, versions in candidates.items():
        unique_versions = sorted(
            set(versions),
            key=lambda version: (version[2] or dt.date.min, version[3] or dt.date.max, version[0]),
        )
        for previous, following in zip(unique_versions, unique_versions[1:]):
            previous_end = previous[3]
            following_start = following[2]
            if previous_end is None:
                raise ValueError(
                    f"Overlapping effective versions for {act_iri}: {previous[0]} is open-ended before {following[0]}"
                )
            if following_start is None:
                raise ValueError(f"Missing effective start for {following[0]}")
            if previous_end > following_start:
                raise ValueError(
                    f"Overlapping effective versions for {act_iri}: {previous[0]} and {following[0]}"
                )
            if previous_end == following_start:
                raise ValueError(
                    f"Effective-to boundary for {act_iri} on {following_start} requires source-specific review"
                )
            if following_start > previous_end + dt.timedelta(days=1):
                raise ValueError(
                    f"Temporal gap for {act_iri}: {previous_end} to {following_start}"
                )
        versions = unique_versions
        ends_on_target = any(version[3] == target_date for version in versions)
        if ends_on_target:
            raise ValueError(
                f"Effective-to boundary for {act_iri} on {target_date} requires source-specific review"
            )
        effective = [
            version
            for version in versions
            if version[2] is not None
            and version[2] <= target_date
            and (version[3] is None or target_date <= version[3])
        ]
        if not effective:
            starts = [version[2] for version in versions if version[2] is not None]
            ends = [version[3] for version in versions]
            if starts and target_date < min(starts):
                continue
            if ends and all(end is not None and end < target_date for end in ends):
                continue
            raise ValueError(f"No effective version for {act_iri} on {target_date}")
        effective_ids = {version[0] for version in effective}
        if len(effective_ids) > 1:
            raise ValueError(
                f"Overlapping effective versions for {act_iri} on {target_date}: "
                f"{', '.join(sorted(effective_ids))}"
            )
        chosen = sorted(effective, key=lambda version: (version[2] or dt.date.min, version[0]))[-1]
        selected[act_iri] = (chosen[0], chosen[1])
    return selected


def build_current_index(
    metadata_records: Iterable[dict[str, Any]],
    version_records: Iterable[dict[str, Any]],
    *,
    as_of: dt.date | None = None,
) -> list[dict[str, Any]]:
    metadata_list = list(metadata_records)
    version_list = list(version_records)
    versions = build_latest_versions(version_list, as_of=as_of)
    version_act_ids = {
        str(normalized_record(record).get("akt_iri", "") or "").strip()
        for record in version_list
    }
    rows: list[dict[str, Any]] = []
    for raw_record in metadata_list:
        record = normalized_record(raw_record)
        act_iri = str(record.get("akt_iri", "") or "").strip()
        if not act_iri:
            raise ValueError("Malformed metadata record: akt_iri is required")
        citation = str(record.get("akt_citace", "") or "").strip()
        title = str(
            record.get("metadata_nazev", "") or record.get("akt_nazev_vyhlaseny", "") or ""
        ).strip()
        if not citation or parse_citation(citation) is None:
            raise ValueError(f"Missing or invalid citation for metadata act {act_iri}")
        if not title:
            raise ValueError(f"Missing title for metadata act {act_iri}")
        if act_iri not in version_act_ids:
            raise ValueError(f"No version records found for metadata act {act_iri}")
        if act_iri not in versions:
            continue
        version_eli, effective_from = versions[act_iri]
        rows.append(
            {
                "act_iri": act_iri,
                "citation": citation,
                "title": title,
                "short_title": str(record.get("metadata_nazev_zkraceny", "") or ""),
                "act_eli": str(record.get("metadata_eli", "") or ""),
                "latest_version_eli": version_eli,
                "latest_effective_from": effective_from,
            }
        )
    return sorted(rows, key=lambda row: (citation_sort_key(row["citation"]), row["citation"]))


def parse_citation(value: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)(?:\s+Sb\.)?\s*", value, re.IGNORECASE)
    return (int(match.group(2)), int(match.group(1))) if match else None


def citation_sort_key(value: str) -> tuple[int, int]:
    return parse_citation(value) or (999999, 999999)


def write_current_index(raw_dir: str | Path, output_path: str | Path, as_of: str | None = None) -> list[dict[str, Any]]:
    source = Path(raw_dir)
    metadata = pick_records(load_gzip_json(source / REQUIRED_CURRENT_DUMPS[1]))
    versions = pick_records(load_gzip_json(source / REQUIRED_CURRENT_DUMPS[0]))
    target_date = parse_date(as_of) if as_of else None
    if as_of and target_date is None:
        raise ValueError(f"Invalid --as-of date: {as_of}")
    rows = build_current_index(metadata, versions, as_of=target_date)
    Path(output_path).write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rows


def iri_url(iri: str) -> str:
    value = iri.removeprefix("esel-esb/").lstrip("/")
    return urllib.parse.urljoin(OPEN_DATA_ELI_BASE, urllib.parse.quote(value, safe="/"))


def find_normalized(data: dict[str, Any], key: str) -> Any:
    return next((value for raw_key, value in data.items() if normalize_key(str(raw_key)) == key), None)


def paragraph_number(fragment_iri: str) -> int | None:
    match = re.search(r"/par_(\d+)(?:/|$)", fragment_iri)
    return int(match.group(1)) if match else None


def select_fragment_iris(
    act_document: dict[str, Any],
    minimum: int | None = None,
    maximum: int | None = None,
) -> list[str]:
    fragments = find_normalized(act_document, "ma_fragment_zneni")
    if not isinstance(fragments, list):
        return []
    selected: list[str] = []
    for raw_iri in fragments:
        iri = str(raw_iri)
        if minimum is None:
            selected.append(iri)
            continue
        number = paragraph_number(iri)
        if number is not None and minimum <= number <= (maximum or number):
            selected.append(iri)
    return sorted(set(selected))


def html_to_text(value: str) -> str:
    parser = HTMLTextExtractor()
    parser.feed(value)
    return parser.text()


def fetch_fragment(fragment_iri: str, timeout: int = 45, retries: int = 3) -> TextFragment:
    for attempt in range(retries + 1):
        try:
            structural = json.loads(_request_bytes(iri_url(fragment_iri), timeout, "application/ld+json"))
            body_iri = find_normalized(structural, "obsahuje_fragment")
            if not isinstance(body_iri, str):
                raise ValueError(f"No body fragment for {fragment_iri}")
            body = json.loads(_request_bytes(iri_url(body_iri), timeout, "application/ld+json"))
            raw_text = find_normalized(body, "l_sgov_dat_sbirka_pojem_text_fragmentu")
            citation = find_normalized(
                structural,
                "l_sgov_dat_sbirka_pojem_citace_oznaceni_fragmentu_zneni_pravniho_aktu",
            )
            order = find_normalized(
                structural,
                "l_sgov_dat_sbirka_pojem_poradi_fragmentu_zneni_pravniho_aktu",
            )
            return TextFragment(
                str(order or ""),
                str(citation or ""),
                fragment_iri,
                body_iri,
                html_to_text(str(raw_text or "")),
            )
        except Exception:
            if attempt >= retries:
                raise
            time.sleep(min(2**attempt, 8))
    raise RuntimeError(fragment_iri)


def extract_act(
    index_path: str | Path,
    citation: str,
    output_path: str | Path,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    timeout: int = 45,
) -> dict[str, Any]:
    rows = json.loads(Path(index_path).read_text(encoding="utf-8"))
    requested_citation = parse_citation(citation)
    if requested_citation is None:
        raise ValueError(f"Invalid citation: {citation!r}")
    matches = [
        item
        for item in rows
        if parse_citation(str(item.get("citation", ""))) == requested_citation
    ]
    if not matches:
        raise KeyError(citation)
    if len(matches) > 1:
        raise ValueError(f"Ambiguous citation {citation!r}: {len(matches)} matches")
    row = matches[0]
    act_document = json.loads(
        _request_bytes(iri_url(row["latest_version_eli"]), timeout, "application/ld+json")
    )
    fragment_iris = select_fragment_iris(act_document, minimum, maximum)
    if not fragment_iris:
        raise ValueError(f"No fragments found for {row['citation']} in the requested selection")
    fragments = [fetch_fragment(iri, timeout=timeout) for iri in fragment_iris]
    missing_order = [fragment.fragment_iri for fragment in fragments if not fragment.order.strip()]
    if missing_order:
        raise ValueError(f"Missing fragment order for {len(missing_order)} fragments")
    if not any(fragment.plain_text.strip() for fragment in fragments):
        raise ValueError(f"No legal text returned for {row['citation']}")
    fragments.sort(key=lambda fragment: (fragment_order_key(fragment.order), fragment.fragment_iri))
    lines = [row["citation"], row["title"], f"Effective from: {row['latest_effective_from']}", f"ELI: {row['latest_version_eli']}", ""]
    for fragment in fragments:
        if fragment.plain_text:
            lines.extend([f"[{fragment.citation or fragment.fragment_iri}]", fragment.plain_text, ""])
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines), encoding="utf-8")
    return {
        "path": str(destination),
        "fragments": len(fragments),
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "byte_size": destination.stat().st_size,
    }


def fragment_order_key(value: str) -> tuple[tuple[int, ...], str]:
    numbers = tuple(int(item) for item in re.findall(r"\d+", value))
    if not numbers:
        raise ValueError(f"Fragment order has no numeric component: {value!r}")
    return (numbers, value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="open-law-esbirka", description="Czech e-Sbírka adapter")
    commands = parser.add_subparsers(dest="command", required=True)
    dumps = commands.add_parser("dumps", help="Discover or download official open-data dumps")
    dumps.add_argument("--out", required=True)
    dumps.add_argument("--index-url", default=DEFAULT_INDEX_URL)
    dumps.add_argument("--name-regex", default="")
    dumps.add_argument("--max-files", type=int, default=0)
    dumps.add_argument("--list-only", action="store_true")
    dumps.add_argument("--timeout", type=int, default=60)
    current = commands.add_parser("current-index", help="Select effective versions from downloaded dumps")
    current.add_argument("--raw-dir", required=True)
    current.add_argument("--out", required=True)
    current.add_argument("--as-of")
    extract = commands.add_parser("extract", help="Fetch and extract one official act version")
    extract.add_argument("--index", required=True)
    extract.add_argument("--citation", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--paragraph-range")
    extract.add_argument("--timeout", type=int, default=45)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "dumps":
        print(json.dumps(download_dumps(args.out, index_url=args.index_url, name_pattern=args.name_regex, max_files=args.max_files, list_only=args.list_only, timeout=args.timeout), ensure_ascii=False, indent=2))
        return 0
    if args.command == "current-index":
        rows = write_current_index(args.raw_dir, args.out, as_of=args.as_of)
        print(json.dumps({"status": "built", "acts": len(rows), "path": args.out}, indent=2))
        return 0
    minimum = maximum = None
    if args.paragraph_range:
        minimum_text, maximum_text = args.paragraph_range.split("-", 1)
        minimum, maximum = int(minimum_text), int(maximum_text)
    print(json.dumps(extract_act(args.index, args.citation, args.out, minimum=minimum, maximum=maximum, timeout=args.timeout), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())