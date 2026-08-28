# Czech Reference Pack

The Czech pack migrates the reusable, non-private portion of an earlier Czech legal advisor built around e-Sbírka.

Preserved concepts:

- local-primary-source-first research;
- broad orientation before narrow provision checks;
- Czech and English search terms;
- separate ideation, research, legal tests, record review, decision comparison, and citation audit;
- effective-date warnings;
- FTS5 with Unicode and diacritic-insensitive search;
- deterministic regression cases.

The broad Czech system map is intentionally `scaffold` outside the verified housing and consumer focus. The pack contains reviewed excerpts from:

- `89/2012 Sb.` tenancy provisions;
- `89/2012 Sb.` consumer-contract provisions;
- `67/2013 Sb.` housing-service provisions;
- `634/1992 Sb.` consumer-protection provisions.

Each excerpt is stored under its SHA-256 path. Its catalog record identifies it as a derivative and records the full upstream export's hash, byte size, adapter, and transformation. The full historical exports are deliberately not duplicated in the shareable package; they can be reproduced and reviewed through `open-law-esbirka`.

The original generated 40-act database is not committed as an opaque SQLite artifact. The portable pipeline rebuilds search indexes locally, and future e-Sbírka expansion should capture official versions as immutable source records with effective dates.

The bundled `open-law-esbirka` adapter preserves the original acquisition path:

```bash
open-law-esbirka dumps \
	--out .generated/esbirka/raw \
	--name-regex '^(001PravniAktZneni|006PravniAktMetadata)\\.json\\.gz$'

open-law-esbirka current-index \
	--raw-dir .generated/esbirka/raw \
	--out .generated/esbirka/current-acts.json \
	--as-of 2026-01-01

open-law-esbirka extract \
	--index .generated/esbirka/current-acts.json \
	--citation '89/2012 Sb.' \
	--paragraph-range 2201-2301 \
	--out .generated/esbirka/89-2012-tenancy.txt
```

Networked acquisition must still be reviewed before promotion into `packs/czech/evidence/`.
The adapter omits acts that are demonstrably not yet effective or fully expired. It rejects missing version records, malformed dates, temporal gaps, overlapping same-start versions, and queries exactly on an `effective_to` boundary. It does not guess whether an undocumented boundary is inclusive.

No contracts, emails, screenshots, insurance files, personal matter records, or private identifiers were copied into this project.
