---
name: case-evidence
description: "Create and audit private legal matter workspaces with content-addressed evidence, fact states, timelines, claims, and source links kept separate from shared law packs."
argument-hint: "Matter ID, jurisdiction, and evidence scope"
---

# Case Evidence

1. Initialize with `open-law matter-init --out matters/<id> --id <id> --jurisdiction <pack>`.
2. Add originals with `matter-evidence-add`; never edit stored objects.
3. Record facts as observed, reported, inferred, disputed, or unknown with evidence IDs.
4. Record events and candidate claims separately.
5. Validate before analysis or export.
6. Keep `matters/` private and outside shared packs unless a deliberately redacted fixture is approved.
