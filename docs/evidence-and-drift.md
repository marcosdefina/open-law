# Evidence, Catalogs, And Drift

## Legal Sources

`evidence-add` hashes a local file, stores it under `evidence/objects/sha256/<prefix>/`, and updates the source catalog. `pull` performs the same operation for a previously declared canonical URL.

Remote pulls accept public HTTPS targets only, validate redirected hosts, and stop at the configured byte limit. They do not access loopback, private, link-local, reserved, credentialed, or nonstandard-port URLs.

Original bytes are immutable. Normalized text, OCR, translations, and extracts must be separate derivative records with provenance back to the original.

The bundled Czech excerpts are content-addressed derivatives. Their catalog records retain the SHA-256 and byte size of the full historical e-Sbírka exports used to produce them and state that those larger upstream exports are not redistributed here.

## Private Matters

`matter-init` creates a separate, ignored workspace with:

- `catalog/evidence.jsonl` for original documents;
- `records/facts.jsonl` for observed, reported, inferred, disputed, or unknown facts;
- `records/events.jsonl` for chronology;
- `records/claims.jsonl` for candidate, supported, contested, rejected, or resolved claims;
- `outputs/` for non-authoritative work products.

Facts and claims reference evidence IDs. Validation fails on missing records or changed bytes.
Matter ingestion also fails until the deny-all `.gitignore` and private directory permissions are intact.

## Baselines

A baseline hashes:

- `pack.json`;
- each declared context layer;
- each declared routing-evaluation file;
- every node record;
- every source record;
- every source body's current bytes.

The snapshot contains a self-hash. `drift` first verifies the baseline and then reports added, removed, or changed context, evaluations, nodes, and sources. Generated FTS databases are excluded because they are reproducible derivatives and are bound to the snapshot hash they indexed.

## Review Rule

A changed official page is evidence of change, not proof of the legal meaning of that change. Review effective dates, transitional provisions, source identity, related amendments, and affected rule paths before updating summaries or the baseline.
