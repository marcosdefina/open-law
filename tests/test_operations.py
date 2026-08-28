from __future__ import annotations

import shutil
import tempfile
import unittest
import io
import json
import socket
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from lexctx import JurisdictionPack
from lexctx.cli import main as cli_main
from lexctx.index import build_index, search_index
from lexctx.ingest import PinnedHTTPSConnection, _read_public_https, add_local_source, pull_source
from lexctx.scaffold import initialize_jurisdiction


FIXTURE = Path(__file__).parent / "fixtures" / "minimal-pack"


class OperationTests(unittest.TestCase):
    class FakeResponse:
        class Headers:
            @staticmethod
            def get_content_type() -> str:
                return "text/plain"

        headers = Headers()

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        @staticmethod
        def read(_size: int = -1) -> bytes:
            return b"Official source text.\n"

    def test_index_searches_nodes_and_exact_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "search.sqlite"
            build_index(JurisdictionPack.load(FIXTURE), db_path)

            results = search_index(db_path, "covered defects", pack=JurisdictionPack.load(FIXTURE))

        self.assertIn("xx-act-1", {result["record_id"] for result in results})

    def test_stale_index_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            pack = JurisdictionPack.load(copied)
            db_path = Path(temp_dir) / "search.sqlite"
            build_index(pack, db_path)
            node_path = copied / "tree" / "nodes.jsonl"
            node_path.write_text(node_path.read_text(encoding="utf-8").replace("Repair duty", "Repair obligation"), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "stale"):
                search_index(db_path, "covered defects", pack=JurisdictionPack.load(copied))

    def test_cli_reads_bounded_integrity_checked_source_text(self) -> None:
        output = io.StringIO()

        with redirect_stdout(output):
            exit_code = cli_main(
                ["--pack", str(FIXTURE), "source", "xx-act-1", "--max-chars", "9"]
            )

        payload = json.loads(output.getvalue())
        self.assertEqual(0, exit_code)
        self.assertEqual("Section 1", payload["content"])
        self.assertTrue(payload["truncated"])

    def test_cli_mutations_reject_invalid_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["coverage"] = "wishful"
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            source = Path(temp_dir) / "source.txt"
            source.write_text("Source.\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Jurisdiction pack is invalid"):
                cli_main(
                    [
                        "--pack",
                        str(copied),
                        "evidence-add",
                        "--source-id",
                        "new-source",
                        "--title",
                        "New source",
                        "--file",
                        str(source),
                        "--canonical-url",
                        "https://example.invalid/source",
                    ]
                )

    def test_direct_ingestion_rejects_invalid_pack_before_io(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            copied = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, copied)
            manifest_path = copied / "pack.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["coverage"] = "wishful"
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            source = Path(temp_dir) / "source.txt"
            source.write_text("Source.\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Jurisdiction pack is invalid"):
                add_local_source(
                    copied,
                    source_id="new-source",
                    title="New source",
                    input_path=source,
                    canonical_url="https://example.invalid/source",
                    source_type="statute",
                    authority="primary",
                    language="en",
                    license_name="unknown",
                )
            with patch("lexctx.ingest._read_public_https") as remote_read:
                with self.assertRaisesRegex(ValueError, "Jurisdiction pack is invalid"):
                    pull_source(
                        copied,
                        "new-remote-source",
                        title="New remote source",
                        canonical_url="https://example.invalid/source",
                        language="en",
                    )

            remote_read.assert_not_called()
            self.assertNotIn("new-source", (copied / "catalog" / "sources.jsonl").read_text(encoding="utf-8"))

    def test_pull_captures_new_source_with_complete_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)
            with patch(
                "lexctx.ingest._read_public_https",
                return_value=(b"Official source text.\n", "text/plain"),
            ):
                record = pull_source(
                    pack_root,
                    "new-official-source",
                    title="Official source",
                    canonical_url="https://example.invalid/source.txt",
                    language="en",
                    license_name="public-domain",
                )

            pack = JurisdictionPack.load(pack_root)
            issues = pack.validate()

        self.assertEqual("captured", record["status"])
        self.assertEqual("original", record["capture_kind"])
        self.assertEqual([], issues)

    def test_pull_rejects_non_https_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)

            with self.assertRaisesRegex(ValueError, "require HTTPS"):
                pull_source(
                    pack_root,
                    "unsafe-source",
                    title="Unsafe source",
                    canonical_url="http://example.invalid/source.txt",
                    language="en",
                )

    def test_pull_rejects_private_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)

            for url in (
                "https://127.0.0.1/source.txt",
                "https://10.0.0.1/source.txt",
                "https://[::1]/source.txt",
            ):
                with self.subTest(url=url):
                    with self.assertRaisesRegex(ValueError, "non-public"):
                        pull_source(
                            pack_root,
                            f"private-{abs(hash(url))}",
                            title="Private source",
                            canonical_url=url,
                            language="en",
                        )


    def test_https_connection_uses_validated_address_without_second_dns_lookup(self) -> None:
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))]
        connection = PinnedHTTPSConnection("example.com", addresses, 5)
        fake_socket = MagicMock()
        connection._context = MagicMock()

        with patch("lexctx.ingest.socket.socket", return_value=fake_socket) as socket_factory:
            connection.connect()

        socket_factory.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        fake_socket.connect.assert_called_once_with(("8.8.8.8", 443))
        connection._context.wrap_socket.assert_called_once_with(fake_socket, server_hostname="example.com")

    def test_redirect_target_is_resolved_and_revalidated(self) -> None:
        class RedirectHeaders:
            @staticmethod
            def get_content_type() -> str:
                return "text/plain"

        class RedirectResponse:
            status = 302
            headers = RedirectHeaders()

            @staticmethod
            def getheader(name: str):
                return "https://127.0.0.1/private" if name == "Location" else None

            @staticmethod
            def read(_size: int = -1) -> bytes:
                return b""

        fake_connection = MagicMock()
        fake_connection.getresponse.return_value = RedirectResponse()
        with patch(
            "lexctx.ingest.socket.getaddrinfo",
            side_effect=[
                [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))],
                [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))],
            ],
        ) as resolver, patch("lexctx.ingest.PinnedHTTPSConnection", return_value=fake_connection):
            with self.assertRaisesRegex(ValueError, "non-public"):
                _read_public_https("https://example.com/start", 5, 100)

        self.assertEqual(2, resolver.call_count)

    def test_local_evidence_is_stored_by_content_hash(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)
            input_path = Path(temp_dir) / "new.txt"
            input_path.write_text("Primary source bytes.\n", encoding="utf-8")

            record = add_local_source(
                pack_root,
                source_id="new-source",
                title="New source",
                input_path=input_path,
                canonical_url="https://example.invalid/new",
                source_type="statute",
                authority="primary",
                language="en",
                license_name="public-domain",
            )

            stored = pack_root / record["content_path"]
            self.assertTrue(stored.is_file())
            self.assertIn(record["sha256"], stored.name)

    def test_source_id_cannot_be_rebound_to_different_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)
            input_path = Path(temp_dir) / "changed.txt"
            input_path.write_text("Different bytes.\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "versioned ID"):
                add_local_source(
                    pack_root,
                    source_id="xx-act-1",
                    title="Changed source",
                    input_path=input_path,
                    canonical_url="https://example.invalid/changed",
                    source_type="statute",
                    authority="primary",
                    language="en",
                    license_name="public-domain",
                )

    def test_binary_evidence_validates_but_is_not_decoded_as_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_root = Path(temp_dir) / "pack"
            shutil.copytree(FIXTURE, pack_root)
            binary = Path(temp_dir) / "source.pdf"
            binary.write_bytes(b"%PDF-1.7\n\x00\xff\n")
            record = add_local_source(
                pack_root,
                source_id="binary-source",
                title="Binary source",
                input_path=binary,
                canonical_url="https://example.invalid/source.pdf",
                source_type="statute",
                authority="primary",
                language="en",
                license_name="unknown",
            )
            pack = JurisdictionPack.load(pack_root)

            self.assertEqual("application/pdf", record["media_type"])
            self.assertEqual([], pack.validate())
            with self.assertRaisesRegex(TypeError, "text derivative"):
                pack.source_content("binary-source")

    def test_jurisdiction_scaffold_validates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = initialize_jurisdiction(Path(temp_dir) / "br", "br", "Brazil", "pt-BR")

            issues = JurisdictionPack.load(root).validate()

        self.assertEqual([], issues)


if __name__ == "__main__":
    unittest.main()