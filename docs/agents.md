# Agent System

The included agents have narrow ownership boundaries.

| Agent | Owns | Cannot do |
|---|---|---|
| `law-reviewer` | Orchestration and bounded user-facing synthesis | Invent authority or skip validation |
| `jurisdiction-researcher` | Read-only official-source discovery | Mutate canonical packs |
| `legal-data-engineer` | Capture, normalize, catalog, index | Decide legal meaning |
| `legal-test-analyst` | Element tests and counterarguments | Add facts or sources |
| `case-record-analyst` | Facts, chronology, contradictions | Make legal conclusions |
| `decision-comparator` | Decision-to-law-and-record comparison | Promise appellate outcome |
| `evidence-auditor` | Citation, hash, baseline, and drift gate | Repair evidence silently |

The reviewer dispatches specialists sequentially or in bounded parallel work, then performs the final citation audit. Agent output remains a proposal until represented in a validated pack or matter record.
