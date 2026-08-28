---
name: jurisdiction-bootstrap
description: "Bootstrap another country or legal system into the six-level Open Law hierarchy, including official-source research, coverage boundaries, evaluation cases, and review gates."
argument-hint: "Country, language, initial legal domains, and effective-date target"
---

# Jurisdiction Bootstrap

1. Run `open-law init --out packs/<id> --id <id> --name "<name>" --language <tag>`.
2. Research authority hierarchy and official publication/version systems.
3. Record source candidates; do not ingest from unofficial mirrors when an official source exists.
4. Build levels in order: jurisdiction, domain, topic, rule, authority, provision.
5. Mark unverified branches `scaffold`; promote only after exact source review.
6. Capture original source bytes with `evidence-add` or an approved adapter.
7. Add multilingual keywords without translating controlling text silently.
8. Create representative routing evaluations, including ambiguity and stale-law cases.
9. Validate, audit, review drift, then create `baselines/current.json`.

Do not claim comprehensive national coverage merely because the top-level domain map is complete.
