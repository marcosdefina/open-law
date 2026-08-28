from __future__ import annotations

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lexctx.adapters.esbirka import (
    build_latest_versions,
    build_current_index,
    discover_dump_files,
    extract_act,
    fragment_order_key,
    html_to_text,
    parse_citation,
    parse_human_size,
    select_fragment_iris,
)


class EsbirkaAdapterTests(unittest.TestCase):
    def test_discovers_sorted_dump_files_and_sizes(self) -> None:
        html = """
        <table>
          <tr><td><a href="006PravniAktMetadata.json.gz">metadata</a></td><td>x</td><td>2M</td></tr>
          <tr><td><a href="001PravniAktZneni.json.gz">versions</a></td><td>x</td><td>1K</td></tr>
          <tr><td><a href="../">parent</a></td><td>x</td><td>-</td></tr>
        </table>
        """

        files = discover_dump_files("https://example.invalid/dumps/", html)

        self.assertEqual(["001PravniAktZneni.json.gz", "006PravniAktMetadata.json.gz"], [item.name for item in files])
        self.assertEqual(1024, files[0].size_bytes)
        self.assertEqual(2 * 1024 * 1024, files[1].size_bytes)
        self.assertEqual(1536, parse_human_size("1.5K"))

    def test_current_index_respects_as_of_date(self) -> None:
        metadata = [
            {
                "akt_iri": "act:one",
                "akt_citace": "1/2020 Sb.",
                "metadata_nazev": "Example Act",
                "metadata_eli": "/eli/cz/sb/2020/1",
            }
        ]
        versions = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v1",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2024-12-31",
            },
            {"akt_iri": "act:one", "zneni_eli": "/v2", "zneni_datum_ucinnosti_od": "2025-01-01"},
        ]

        rows = build_current_index(metadata, versions, as_of=dt.date(2024, 12, 30))

        self.assertEqual("/v1", rows[0]["latest_version_eli"])
        self.assertEqual("2020-01-01", rows[0]["latest_effective_from"])

    def test_current_index_omits_demonstrably_future_or_expired_acts(self) -> None:
        metadata = [{"akt_iri": "act:one", "akt_citace": "1/2020 Sb.", "metadata_nazev": "Act"}]
        future_versions = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/future",
                "zneni_datum_ucinnosti_od": "2025-01-01",
            },
        ]
        expired_versions = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/expired",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2020-12-31",
            },
        ]

        self.assertEqual(
            [],
            build_current_index(metadata, future_versions, as_of=dt.date(2022, 1, 1)),
        )
        self.assertEqual(
            [],
            build_current_index(metadata, expired_versions, as_of=dt.date(2022, 1, 1)),
        )

    def test_current_index_rejects_gap_between_expired_and_future_versions(self) -> None:
        metadata = [{"akt_iri": "act:one", "akt_citace": "1/2020 Sb.", "metadata_nazev": "Act"}]
        versions = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/expired",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2020-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/future",
                "zneni_datum_ucinnosti_od": "2025-01-01",
            },
        ]

        with self.assertRaisesRegex(ValueError, "Temporal gap"):
            build_current_index(metadata, versions, as_of=dt.date(2022, 1, 1))

    def test_entire_version_timeline_rejects_historical_overlap_and_gap(self) -> None:
        overlapping = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v1",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2021-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v2",
                "zneni_datum_ucinnosti_od": "2021-06-01",
                "zneni_datum_ucinnosti_do": "2022-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v3",
                "zneni_datum_ucinnosti_od": "2023-01-01",
            },
        ]
        with self.assertRaisesRegex(ValueError, "Overlapping effective versions"):
            build_latest_versions(overlapping, as_of=dt.date(2024, 1, 1))

        gapped = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v1",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2020-06-30",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v2",
                "zneni_datum_ucinnosti_od": "2020-08-01",
                "zneni_datum_ucinnosti_do": "2021-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v3",
                "zneni_datum_ucinnosti_od": "2022-01-01",
            },
        ]
        with self.assertRaisesRegex(ValueError, "Temporal gap"):
            build_latest_versions(gapped, as_of=dt.date(2024, 1, 1))

    def test_day_adjacent_timeline_and_exact_duplicates_are_allowed(self) -> None:
        records = [
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v1",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2020-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v1",
                "zneni_datum_ucinnosti_od": "2020-01-01",
                "zneni_datum_ucinnosti_do": "2020-12-31",
            },
            {
                "akt_iri": "act:one",
                "zneni_eli": "/v2",
                "zneni_datum_ucinnosti_od": "2021-01-01",
            },
        ]

        selected = build_latest_versions(records, as_of=dt.date(2022, 1, 1))

        self.assertEqual(("/v2", "2021-01-01"), selected["act:one"])

    def test_malformed_and_ambiguous_version_intervals_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Malformed version record"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_datum_ucinnosti_od": "2026-01-01",
                    }
                ],
                as_of=dt.date(2026, 1, 1),
            )
        with self.assertRaisesRegex(ValueError, "Invalid effective-to"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v1",
                        "zneni_datum_ucinnosti_od": "2020-01-01",
                        "zneni_datum_ucinnosti_do": "not-a-date",
                    }
                ],
                as_of=dt.date(2020, 6, 1),
            )
        with self.assertRaisesRegex(ValueError, "Invalid effective-from"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v1",
                        "zneni_datum_ucinnosti_od": "2020-01-01T00:00:00Z",
                    }
                ],
                as_of=dt.date(2020, 6, 1),
            )
        with self.assertRaisesRegex(ValueError, "Overlapping effective versions"):
            build_latest_versions(
                [
                    {"akt_iri": "act:one", "zneni_eli": "/v1", "zneni_datum_ucinnosti_od": "2020-01-01"},
                    {"akt_iri": "act:one", "zneni_eli": "/v2", "zneni_datum_ucinnosti_od": "2020-01-01"},
                ],
                as_of=dt.date(2020, 6, 1),
            )
        with self.assertRaisesRegex(ValueError, "Overlapping effective versions"):
            build_latest_versions(
                [
                    {"akt_iri": "act:one", "zneni_eli": "/v1", "zneni_datum_ucinnosti_od": "2020-01-01"},
                    {"akt_iri": "act:one", "zneni_eli": "/v2", "zneni_datum_ucinnosti_od": "2021-01-01"},
                ],
                as_of=dt.date(2022, 1, 1),
            )
        with self.assertRaisesRegex(ValueError, "boundary"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v1",
                        "zneni_datum_ucinnosti_od": "2020-01-01",
                        "zneni_datum_ucinnosti_do": "2020-12-31",
                    }
                ],
                as_of=dt.date(2020, 12, 31),
            )
        with self.assertRaisesRegex(ValueError, "boundary"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v1",
                        "zneni_datum_ucinnosti_od": "2020-01-01",
                        "zneni_datum_ucinnosti_do": "2021-01-01",
                    },
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v2",
                        "zneni_datum_ucinnosti_od": "2021-01-01",
                    },
                ],
                as_of=dt.date(2021, 1, 1),
            )
        with self.assertRaisesRegex(ValueError, "Temporal gap"):
            build_latest_versions(
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v1",
                        "zneni_datum_ucinnosti_od": "2020-01-01",
                        "zneni_datum_ucinnosti_do": "2020-06-30",
                    },
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/v2",
                        "zneni_datum_ucinnosti_od": "2020-08-01",
                    },
                ],
                as_of=dt.date(2020, 7, 15),
            )

    def test_current_index_rejects_incomplete_metadata_or_version_dump(self) -> None:
        valid_metadata = [
            {"akt_iri": "act:one", "akt_citace": "1/2020 Sb.", "metadata_nazev": "Act"}
        ]
        valid_version = [
            {"akt_iri": "act:one", "zneni_eli": "/v1", "zneni_datum_ucinnosti_od": "2020-01-01"}
        ]
        with self.assertRaisesRegex(ValueError, "No version records"):
            build_current_index(valid_metadata, [], as_of=dt.date(2020, 2, 1))
        with self.assertRaisesRegex(ValueError, "invalid citation"):
            build_current_index(
                [{"akt_iri": "act:one", "akt_citace": "", "metadata_nazev": "Act"}],
                valid_version,
                as_of=dt.date(2020, 2, 1),
            )
        with self.assertRaisesRegex(ValueError, "Missing title"):
            build_current_index(
                [{"akt_iri": "act:one", "akt_citace": "1/2020 Sb.", "metadata_nazev": ""}],
                valid_version,
                as_of=dt.date(2020, 2, 1),
            )
        with self.assertRaisesRegex(ValueError, "invalid citation"):
            build_current_index(
                [{"akt_iri": "act:one", "akt_citace": "", "metadata_nazev": "Future Act"}],
                [
                    {
                        "akt_iri": "act:one",
                        "zneni_eli": "/future",
                        "zneni_datum_ucinnosti_od": "2030-01-01",
                    }
                ],
                as_of=dt.date(2020, 2, 1),
            )

    def test_fragment_selection_and_html_normalization(self) -> None:
        document = {
            "ma_fragment_zneni": [
                "esel-esb/eli/cz/sb/2020/1/dokument/norma/par_2/frag_a",
                "esel-esb/eli/cz/sb/2020/1/dokument/norma/par_9/frag_b",
            ]
        }

        selected = select_fragment_iris(document, 1, 3)

        self.assertEqual(["esel-esb/eli/cz/sb/2020/1/dokument/norma/par_2/frag_a"], selected)
        self.assertEqual("Exact legal text", html_to_text("<p>Exact <strong>legal</strong> text</p>"))

    def test_citations_and_fragment_orders_fail_closed(self) -> None:
        self.assertEqual((2012, 89), parse_citation("89/2012 Sb."))
        self.assertIsNone(parse_citation("not a citation"))
        self.assertLess(fragment_order_key("2"), fragment_order_key("10"))
        with self.assertRaisesRegex(ValueError, "no numeric component"):
            fragment_order_key("")

    def test_empty_extraction_fails_without_writing_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            index = Path(temp_dir) / "index.json"
            output = Path(temp_dir) / "output.txt"
            index.write_text(
                json.dumps(
                    [
                        {
                            "citation": "1/2020 Sb.",
                            "title": "Example",
                            "latest_effective_from": "2020-01-01",
                            "latest_version_eli": "/eli/cz/sb/2020/1/2020-01-01",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            with patch("lexctx.adapters.esbirka._request_bytes", return_value=b"{}"):
                with self.assertRaisesRegex(ValueError, "No fragments found"):
                    extract_act(index, "1/2020 Sb.", output)

            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()