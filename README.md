# Open Law

Open Law (`open-law`) is a portable, evidence-first context server for legal research agents. It organizes each jurisdiction as a progressive tree:

```text
jurisdiction -> domain -> topic -> rule -> authority -> exact provision
```

Agents can start with a safe overview, descend only when the question requires it, and end at hashed primary-source text instead of relying on an uncited summary.

The repository includes a Czech reference pack migrated from an earlier local Czech-law advisor and search system. It preserves the reviewed housing and consumer baselines while leaving broad, unfinished areas clearly marked as scaffolds. No private client or personal matter data is included.

> This software supports legal research and evidence organization. It is not a lawyer and does not provide formal legal advice.

## What It Includes

- Six-level jurisdiction packs with explicit coverage states.
- Source catalogs with canonical URLs, effective dates, licenses, byte sizes, and SHA-256 hashes.
- Immutable, content-addressed legal and matter evidence stores.
- Deterministic validation, snapshots, drift reports, and routing evaluations.
- SQLite FTS5 indexing over context nodes and exact source text.
- A CLI and optional local MCP server.
- Specialist agents for research, ingestion, legal tests, case records, decisions, and evidence audits.
- A Czech pack with 74 nodes, four primary-source excerpt files, and six routing regressions.

## Quick Start

Python 3.11 or later is required.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

open-law --pack packs/czech validate
open-law --pack packs/czech route "landlord delayed boiler repair and wants rent reduction"
open-law --pack packs/czech source cz-89-2012-tenancy --max-chars 4000
open-law --pack packs/czech index --db .generated/czech-search.sqlite
open-law --pack packs/czech search "vyúčtování námitky" --db .generated/czech-search.sqlite
open-law --pack packs/czech drift --baseline packs/czech/baselines/current.json
```

Run the complete local gate:

```bash
python -m unittest discover -s tests -v
open-law --pack packs/czech eval --file packs/czech/evals/routing.jsonl
```

## Add Another Legal System

```bash
open-law init \
  --out packs/brazil \
  --id brazil \
  --name "Brazil" \
  --language pt-BR
```

Then use the `jurisdiction-researcher` and `legal-data-engineer` agents or the corresponding skills:

1. Map the country's hierarchy and official source portals.
2. Add broad domains as `scaffold` nodes.
3. Capture approved primary sources with `evidence-add` or `pull`.
4. Add topic, rule, authority, and provision nodes with exact locators.
5. Add representative routing evaluations.
6. Validate, review drift, and create the first baseline.

Do not label a pack comprehensive simply because its high-level domain map is complete.

Capture a reviewed official URL directly:

```bash
open-law --pack packs/brazil pull \
  --source-id br-constitution-1988 \
  --title "Constituição da República Federativa do Brasil" \
  --url "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm" \
  --language pt-BR \
  --license official-legal-text
```

## MCP

Install the optional dependency and run:

```bash
python -m pip install -e '.[mcp]'
open-law-mcp
```

The included [.vscode/mcp.json](.vscode/mcp.json) registers the local stdio server when the repository is opened directly. It exposes read-only tools for jurisdiction discovery, routing, node/source retrieval, search, validation, and drift.

Build MCP-searchable indexes under `.generated/<pack-id>-search.sqlite`; the included configuration sets `OPEN_LAW_INDEX_DIR` to that directory. An index is rejected after its pack snapshot changes.

## Repository Map

| Path | Purpose |
|---|---|
| `src/lexctx/` | CLI, pack model, routing, indexing, evidence, matters, MCP |
| `packs/<id>/` | Shareable jurisdiction context and primary-source evidence |
| `.github/agents/` | Focused legal research and processing agents |
| `.github/skills/` | Repeatable review, research, ingestion, and audit workflows |
| `schemas/` | Portable JSON contracts |
| `tests/` | Unit, integrity, routing, and repository tests |
| `docs/` | Architecture and maintenance contracts |

Start with [docs/architecture.md](docs/architecture.md), [docs/jurisdiction-packs.md](docs/jurisdiction-packs.md), and [docs/evidence-and-drift.md](docs/evidence-and-drift.md).

## Privacy

Jurisdiction packs are shareable legal knowledge. Every matter workspace creates a deny-all `.gitignore` and private directory permissions wherever it lives; `matters/` is also ignored repository-wide. Never commit client documents, privileged communications, credentials, full personal identifiers, or unredacted evidence to a public repository.

## License

Toolkit code and original documentation are MIT licensed. Captured legal texts and third-party sources retain their own status and provenance; inspect each source catalog record before redistribution.
