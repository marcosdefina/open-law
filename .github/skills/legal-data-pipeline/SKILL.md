---
name: legal-data-pipeline
description: "Pull, hash, catalog, normalize, index, and validate legal source data for Open Law packs. Use for official data feeds, legislation imports, corpus updates, and processing."
argument-hint: "Pack and approved source scope"
---

# Legal Data Pipeline

1. Capture approved source bytes without rewriting them.
	For a new URL, run `open-law --pack <pack> pull --source-id <id> --title <title> --url <url> --language <tag> --license <status>`.
2. Store by SHA-256 and write complete catalog metadata.
3. Create normalized derivatives separately and retain provenance links.
4. Update provision locators and source citations.
5. Build `.generated/search.sqlite` with `open-law --pack <pack> index --db <path>`.
6. Run validation and routing evaluations.
7. Compare against the committed baseline and submit the drift report for review.
8. Refresh the baseline only after approval.
