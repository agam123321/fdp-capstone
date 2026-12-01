# Diagram Guide

Diagrams live in the spec as `diagram` blocks (see [`spec-schema.md`](spec-schema.md#47-diagram)) so that text and figures stay in step.
`build` renders them to PNG images: Graphviz (`dot`) for `graphviz` diagrams, Mermaid CLI (`mmdc`) plus a Chromium browser (Edge or Chrome) for `mermaid` diagrams. It reports each tool as found or missing; set `DOCGEN_DOT`, `DOCGEN_MMDC` and `DOCGEN_BROWSER` if a tool is not on the PATH. The build also checks that diagram text is at least 7 pt when the figure is scaled to an A4 page. A wide figure is shrunk to fit and its text shrinks with it, so keep Graphviz flows top-to-bottom (`rankdir=TB`) and Mermaid labels short.

## 1. Rules

1. **At most 15 nodes per figure.** Count every box, actor, state, entity and lifeline. Over 15: split by stage or actor, or use a table. Prefer 6 to 12.
2. One idea per figure; a clear title and a caption ("Figure: ... [S1]").
3. Every node and edge label comes from a source, or is `TBD`. Do not invent systems, jobs or tab names.
4. Labels are short (at most 5 words), legible when the page is printed, and use the terms of the text.
5. Left-to-right or top-to-bottom, no crossing edges where avoidable, one start and one end for flows.
6. Cite the sources the figure is drawn from in `cite`.
7. Refer to the figure in the text by its ID.
8. If a diagram source is empty, the diagram counts as missing.

## 2. The 12 diagram types (`diagram_type`)

| # | `diagram_type` | Shows | Typical use in an FSD | Tool |
|---|----------------|-------|-----------------------|------|
| 1 | `context` | The system and the actors and systems around it | Future state, scope | Graphviz |
| 2 | `process_flow` | Ordered steps and decisions | End-to-end migration flow | Mermaid |
| 3 | `swimlane` | Steps grouped by role | Who does what (needs named roles from sources) | Mermaid |
| 4 | `data_flow` | Data moving between stores and steps | EBS to staging to Fusion | Graphviz |
| 5 | `data_model` | Entities, keys, relationships | Source to target structures | Mermaid (`erDiagram`) |
| 6 | `state` | Statuses and transitions | Record lifecycle | Mermaid (`stateDiagram-v2`) |
| 7 | `sequence` | Messages over time between participants | Load sequence | Mermaid (`sequenceDiagram`) |
| 8 | `component` | Parts and their dependencies | Tooling or interface landscape | Graphviz |
| 9 | `deployment` | Where components run | Environments (only if sourced) | Graphviz |
| 10 | `use_case` | Actors and what they do | Roles and capabilities | Mermaid (flowchart) |
| 11 | `integration` | Interfaces between applications | Interface inventory | Graphviz |
| 12 | `timeline` | Milestones over time | Cutover or programme plan (dates TBD unless sourced) | Mermaid (`timeline`/`gantt`) |

`format` is `mermaid`, `graphviz` or `drawio`. Use `drawio` only when a human will hand-edit the figure (`docgen.py edit-diagram` is optional); give `source_file` and keep the same node limit.

## 3. Recommended FSD diagrams (from `templates/fsd_toc.yaml`)

| ID | Type | Section key | Title | What to draw (sourced only) |
|----|------|-------------|-------|------------------------------|
| DG-01 | `context` | `future_state` | System context diagram | Oracle EBS R12 (source), the migration toolkit, Oracle Fusion Cloud (target), business users and approvers |
| DG-02 | `process_flow` | `process_flow` | End-to-end process flow | Extract, profile, transform, validate, reconcile, sign-off, package, load; the gates |
| DG-03 | `data_model` | `target_data` | Source to target data model | Source item table and target tabs with the business key; unconfirmed names as TBD |
| DG-04 | `data_flow` | `reference_data` | Data flow from EBS to Fusion | Source file, lookups, staging, rejected, validated set, package |
| DG-05 | `state` | `error_handling` | Record status lifecycle | Extracted, excluded, transformed, rejected, accepted, packaged |
| DG-06 | `sequence` | `interfaces_integration` | Load sequence diagram | Actors and systems in load order; unconfirmed jobs as TBD |

All six are warnings in `validate` if missing, errors in `--strict`.

## 4. Templates

### Mermaid, process flow (DG-02)
```mermaid
flowchart LR
  A[Extract EBS items] --> B[Profile source]
  B --> C[Transform]
  C --> D{Validate}
  D -->|rejected| E[Quarantine rows]
  D -->|accepted| F[Reconcile]
  F --> G{Sign-off}
  G -->|signed| H[Package]
```

### Mermaid, state (DG-05)
```mermaid
stateDiagram-v2
  [*] --> Extracted
  Extracted --> Excluded: exclusion rule
  Extracted --> Transformed
  Transformed --> Rejected: validation ERROR
  Transformed --> Accepted
  Accepted --> Packaged
  Packaged --> [*]
```

### Mermaid, sequence (DG-06)
```mermaid
sequenceDiagram
  participant Lead as Migration lead
  participant Tool as Migration toolkit
  participant Fusion as Oracle Fusion Cloud
  Lead->>Tool: Run pipeline
  Tool-->>Lead: Validation and reconciliation reports
  Lead->>Fusion: Load package (TBD)
```

### Mermaid, data model (DG-03)
```mermaid
erDiagram
  SOURCE_ITEM ||--o{ TARGET_ITEM : "maps to"
  TARGET_ITEM ||--o| TARGET_CATEGORY : "has"
```

### Graphviz, context (DG-01)
```dot
digraph context {
  rankdir=LR;
  node [shape=box];
  ebs [label="Oracle EBS R12"];
  tool [label="Migration toolkit"];
  fusion [label="Oracle Fusion Cloud"];
  owner [label="Business owner (TBD)"];
  ebs -> tool [label="item extract"];
  tool -> fusion [label="FBDI package"];
  owner -> tool [label="sign-off"];
}
```

### Graphviz, data flow (DG-04)
```dot
digraph dataflow {
  rankdir=LR;
  node [shape=box];
  src [label="Source CSV"]; lk [label="Lookups"]; tr [label="Transform"];
  ok [label="Validated set"]; rej [label="Rejected rows"]; pkg [label="Package"];
  src -> tr; lk -> tr; tr -> ok; tr -> rej; ok -> pkg;
}
```

## 5. Checklist
- [ ] type is one of the 12, format is `mermaid`, `graphviz` or `drawio`
- [ ] at most 15 nodes, labels at most 5 words
- [ ] title, caption, `cite` set; source text not empty
- [ ] labels sourced or TBD; mentioned in the text
- [ ] all six recommended figures present
