# Jurisdiction Packs

Each pack lives under `packs/<id>/`.

```text
pack.json
tree/nodes.jsonl
catalog/sources.jsonl
context/
evidence/
evals/
baselines/current.json
```

## Six Levels

| Level | Kind | Purpose |
|---|---|---|
| 0 | `jurisdiction` | Legal-system overview and authority model |
| 1 | `domain` | Constitutional, private, public, procedural, EU/international |
| 2 | `topic` | Tenancy, tax, employment, criminal liability, and similar areas |
| 3 | `rule` | Practical proposition with scope and qualifications |
| 4 | `authority` | Statute, regulation, decision, treaty, or other controlling source |
| 5 | `provision` | Exact section, article, paragraph, holding, or clause locator |

Parent and child links must be reciprocal, levels cannot be skipped, and every node must be reachable from a declared root. A provision requires a source ID and locator.

## Coverage

- `scaffold`: navigation and research target only.
- `orientation`: reviewed general map, not authority.
- `mixed`: descendants have different states.
- `verified`: exact primary source checked.

Pack-level `verified-focus` means only named areas are verified. It does not mean the country's entire law is captured.

## Sources

Every captured source records identity, authority class, canonical URL, retrieval time, language, license, media type, content path, SHA-256, byte size, and status. Store exact originals separately from summaries or translations.

## Versioned Law

Use separate records for materially different effective versions. A legal question must resolve the relevant date before choosing a provision. Never replace an old source object in place; capture the new bytes and mark the old record superseded only after review.

## New Country Checklist

1. Identify constitution, gazette, consolidated legislation, courts, regulators, EU/treaty interaction, and citation conventions.
2. Establish official stable IDs and effective-date semantics.
3. Build broad scaffold nodes.
4. Choose one bounded pilot domain.
5. Capture primary sources and exact provisions.
6. Add local-language and English query terms where useful.
7. Test common, ambiguous, cross-domain, and out-of-coverage questions.
8. Review and freeze the first baseline.
