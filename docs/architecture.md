# Architecture

## Controlling Model

The jurisdiction pack is the owning abstraction. Agent prose, search indexes, and generated answers are consumers of the pack, never competing sources of truth.

```mermaid
flowchart TD
    J[Jurisdiction L0] --> D[Domain L1]
    D --> T[Topic L2]
    T --> R[Rule L3]
    R --> A[Authority L4]
    A --> P[Provision L5]
    P --> C[Source catalog]
    C --> E[Hashed evidence bytes]
    B[Baseline snapshot] --> J
    B --> C
    B --> E
    Q[Agent question] --> J
    P --> Q
```

## Stores

| Store | Contains | Must not contain |
|---|---|---|
| Jurisdiction pack | Legal hierarchy, source metadata, exact public authority, context, evaluations | Private case records |
| Matter workspace | Original case documents, facts, events, candidate claims | Shared legal corpus or final law statements without citations |
| Generated index | Rebuildable FTS rows | Canonical evidence |
| Baseline | Deterministic hashes of manifest, context, nodes, source records, and bytes | Manually edited conclusions |

## Trust Ladder

1. Exact captured primary source and locator.
2. Binding decisions or authority-specific materials.
3. Official guidance.
4. Secondary commentary.
5. Context summaries and search results.
6. Unverified research candidates.

The lower layers help navigation but cannot silently override the higher layers.
Every read and mutation command requires a valid pack. Invalid coverage, broken graph edges, missing anchors, stale hashes, or malformed source metadata block routing, indexing, source retrieval, snapshots, and MCP tools.

## Update Transaction

1. Research proposes a source.
2. Data engineering captures immutable bytes and metadata.
3. A reviewer maps provisions and coverage.
4. Validation checks graph, source, hash, and locator integrity.
5. Evaluations test representative routing.
6. Drift identifies every changed context, node, source record, and source body.
7. A human reviews the change before refreshing the baseline.

## MCP Boundary

The MCP server is read-only. It exposes installed pack metadata and retrieval functions. Canonical mutation stays in explicit CLI or repository workflows so an MCP consumer cannot silently rewrite evidence or bless a new baseline.
