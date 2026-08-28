from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import mimetypes
import socket
import shutil
import ssl
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .model import JurisdictionPack


AddressInfo = tuple[int, int, int, str, tuple[Any, ...]]


def _resolve_public_https_target(url: str) -> tuple[urllib.parse.ParseResult, list[AddressInfo]]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("Remote source pulls require HTTPS; use evidence-add for local files")
    if parsed.username or parsed.password:
        raise ValueError("Remote source URLs must not contain credentials")
    if not parsed.hostname:
        raise ValueError("Remote source URL requires a hostname")
    try:
        port = parsed.port or 443
    except ValueError as error:
        raise ValueError("Remote source URL has an invalid port") from error
    if port != 443:
        raise ValueError("Remote source pulls require the standard HTTPS port")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ValueError(f"Remote source hostname cannot be resolved: {parsed.hostname}") from error
    if not addresses:
        raise ValueError(f"Remote source hostname has no addresses: {parsed.hostname}")
    for address in {entry[4][0].split("%", 1)[0] for entry in addresses}:
        if not ipaddress.ip_address(address).is_global:
            raise ValueError(f"Remote source resolves to a non-public address: {address}")
    return parsed, addresses


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname: str, addresses: list[AddressInfo], timeout: int) -> None:
        super().__init__(hostname, 443, timeout=timeout, context=ssl.create_default_context())
        self.addresses = addresses

    def connect(self) -> None:
        errors: list[OSError] = []
        for family, socket_type, protocol, _canonical_name, socket_address in self.addresses:
            candidate = socket.socket(family, socket_type, protocol)
            candidate.settimeout(self.timeout)
            try:
                candidate.connect(socket_address)
            except OSError as error:
                errors.append(error)
                candidate.close()
                continue
            self.sock = self._context.wrap_socket(candidate, server_hostname=self.host)
            return
        if errors:
            raise errors[-1]
        raise OSError("No validated public address was available")


def _read_public_https(url: str, timeout: int, max_bytes: int) -> tuple[bytes, str]:
    current_url = url
    visited: set[str] = set()
    for _redirect_count in range(6):
        if current_url in visited:
            raise ValueError("Remote source redirect loop detected")
        visited.add(current_url)
        parsed, addresses = _resolve_public_https_target(current_url)
        connection = PinnedHTTPSConnection(parsed.hostname or "", addresses, timeout)
        request_target = parsed.path or "/"
        if parsed.query:
            request_target += f"?{parsed.query}"
        try:
            connection.request(
                "GET",
                request_target,
                headers={
                    "Accept": "*/*",
                    "Host": parsed.hostname or "",
                    "User-Agent": "open-law/0.1",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                response.read()
                if not location:
                    raise ValueError("Remote source redirect is missing Location")
                current_url = urllib.parse.urljoin(current_url, location)
                continue
            if not 200 <= response.status < 300:
                raise ValueError(f"Remote source returned HTTP {response.status}")
            content_length = response.getheader("Content-Length")
            if content_length:
                try:
                    declared_size = int(content_length)
                except ValueError as error:
                    raise ValueError("Remote source returned an invalid Content-Length") from error
                if declared_size > max_bytes:
                    raise ValueError(f"Source exceeds maximum size of {max_bytes} bytes")
            content = response.read(max_bytes + 1)
            content_type = response.headers.get_content_type()
            if len(content) > max_bytes:
                raise ValueError(f"Source exceeds maximum size of {max_bytes} bytes")
            return content, content_type
        finally:
            connection.close()
    raise ValueError("Remote source exceeded five redirects")


def _catalog_path(pack_root: Path) -> Path:
    return pack_root / "catalog" / "sources.jsonl"


def _load_catalog(pack_root: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    path = _catalog_path(pack_root)
    if not path.exists():
        return records
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if raw_line.strip():
            record = json.loads(raw_line)
            records[record["id"]] = record
    return records


def _write_catalog(pack_root: Path, records: dict[str, dict[str, Any]]) -> None:
    path = _catalog_path(pack_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(records[key], ensure_ascii=False, sort_keys=True) for key in sorted(records)]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _evidence_destination(pack_root: Path, digest: str, suffix: str) -> Path:
    safe_suffix = suffix.lower() if suffix and len(suffix) <= 12 else ".bin"
    return pack_root / "evidence" / "objects" / "sha256" / digest[:2] / f"{digest}{safe_suffix}"


def add_local_source(
    pack_root: str | Path,
    *,
    source_id: str,
    title: str,
    input_path: str | Path,
    canonical_url: str,
    source_type: str,
    authority: str,
    language: str,
    license_name: str,
) -> dict[str, Any]:
    root = Path(pack_root).resolve()
    JurisdictionPack.load(root).require_valid()
    source_file = Path(input_path).resolve()
    content = source_file.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    records = _load_catalog(root)
    existing = records.get(source_id)
    if existing is not None:
        if existing.get("sha256") == digest:
            return existing
        raise ValueError(
            f"Source ID {source_id!r} already identifies different bytes; use a new versioned ID"
        )
    destination = _evidence_destination(root, digest, source_file.suffix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        shutil.copyfile(source_file, destination)
    record: dict[str, Any] = {
        "id": source_id,
        "title": title,
        "source_type": source_type,
        "authority": authority,
        "canonical_url": canonical_url,
        "capture_kind": "original",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "language": language,
        "license": license_name,
        "media_type": mimetypes.guess_type(destination.name)[0] or "application/octet-stream",
        "content_path": destination.relative_to(root).as_posix(),
        "sha256": digest,
        "byte_size": len(content),
        "status": "captured",
    }
    records[source_id] = record
    _write_catalog(root, records)
    return record


def pull_source(
    pack_root: str | Path,
    source_id: str,
    timeout: int = 45,
    *,
    title: str | None = None,
    canonical_url: str | None = None,
    source_type: str = "statute",
    authority: str = "primary",
    language: str = "und",
    license_name: str = "unknown",
    max_bytes: int = 50_000_000,
) -> dict[str, Any]:
    root = Path(pack_root).resolve()
    JurisdictionPack.load(root).require_valid()
    records = _load_catalog(root)
    source = records.get(source_id)
    if source is None:
        if not title or not canonical_url:
            raise KeyError(
                f"Unknown source {source_id!r}; provide --title and --url to capture it"
            )
        source = {
            "id": source_id,
            "title": title,
            "source_type": source_type,
            "authority": authority,
            "canonical_url": canonical_url,
            "capture_kind": "original",
            "language": language,
            "license": license_name,
            "status": "declared",
        }
        records[source_id] = source
    elif canonical_url and canonical_url != source.get("canonical_url"):
        raise ValueError(f"Source ID {source_id!r} is already bound to another canonical URL")
    url = source.get("canonical_url")
    if not isinstance(url, str) or not url:
        raise ValueError(f"Source {source_id} has no canonical_url")
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    content, content_type = _read_public_https(url, timeout, max_bytes)
    digest = hashlib.sha256(content).hexdigest()
    existing_hash = source.get("sha256")
    if existing_hash:
        if existing_hash == digest:
            return source
        raise ValueError(
            f"Source ID {source_id!r} changed upstream; capture it under a new versioned ID"
        )
    suffix = Path(urllib.parse.urlparse(url).path).suffix or mimetypes.guess_extension(content_type) or ".bin"
    destination = _evidence_destination(root, digest, suffix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        destination.write_bytes(content)
    source.update(
        {
            "retrieved_at": datetime.now(UTC).isoformat(),
            "capture_kind": source.get("capture_kind", "original"),
            "media_type": content_type,
            "content_path": destination.relative_to(root).as_posix(),
            "sha256": digest,
            "byte_size": len(content),
            "status": "captured",
        }
    )
    _write_catalog(root, records)
    return source