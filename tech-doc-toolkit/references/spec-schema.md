# spec.yaml Schema (version 1)

The contract between the agent and `docgen.py init` (creates it), `validate` (checks it) and `build` (renders it).
It is plain YAML (UTF-8, 2-space indent, no tabs, no anchors or tags). One spec describes one document.
Section keys are the keys of the resolved TOC (`python scripts/docgen.py toc --format keys`; built-in default:
[`templates/fsd_toc.yaml`](../templates/fsd_toc.yaml)).

## 1. Top-level structure

```yaml
spec_version: 1                 # integer, required, must be 1
document_type: FSD              # required, must match the TOC document_type
toc:                            # required: how the TOC was resolved
  template: default             # "default" or the path given to --template
  version: 1                    # TOC version (from the TOC file)
metadata: {...}                 # section 2
revision_history: [...]         # section 3 registry
sources: [...]                  # section 3 registry
conflicts: [...]                # section 3 registry
tbd_register: [...]             # section 3 registry
glossary: [...]                 # section 3 registry
traceability: [...]             # section 3 registry
sections:                       # required: one entry per TOC key, nothing else
  document_control: {...}
  revision_history: {...}
  ...
```

Unknown top-level keys, unknown section keys and TOC keys with no entry are structure errors.
Registries are written once at the top level; sections show them with a `registry` block (section 4.9),
so a TBD, conflict or source is never typed twice.

## 2. `metadata`

| Field | Type | Rule |
|-------|------|------|
| `title` | string | Document title. |
| `object_name` | string | The RICE object, for example `Inventory Item Migration`. |
| `programme` | string | Programme or client name if a source states it, else `TBD-nnn`. |
| `version` | string | Document version, for example `0.1`. Must equal the last `revision_history` version. |
| `status` | enum | `draft`, `in_review`, `approved`, `published`. Agent output is `draft`. |
| `date` | string | `YYYY-MM-DD`, or `TBD-nnn` if no date is sourced. The agent does not invent dates. |
| `authors` | list of string | Names stated in a source, or `TBD-nnn`. |
| `bundle` | mapping | `file` (path of `requirements_bundle.md`) and `generated` (timestamp from its header). |
| `signoff` | mapping | `required: true`, `status: PENDING` or `SIGNED_OFF`, `approver` (name or `TBD-nnn`), `date` (or `TBD-nnn`). The agent never writes `SIGNED_OFF`. `status: approved` or `published` requires `SIGNED_OFF`. |

## 3. Registries

IDs are unique inside their registry. `source` is a list of source tags, for example `[S1, S3]`.

| Key | Entry fields | Notes |
|-----|--------------|-------|
| `revision_history` | `version`, `date`, `author`, `summary` | At least one row. Date and author may be `TBD-nnn`. |
| `sources` | `tag` (`S1`..), `file`, `role`, `authority`, `sha256` (optional) | Copied from the bundle Source Register, same order. Citations may only use these tags. |
| `conflicts` | `id` (`C-nn`, as in the bundle), `topic` (fact key), `values` (list of `{source, value, location}`), `status` (`UNRESOLVED` or `RESOLVED`), `decision` (string, only when RESOLVED), `decided_by` (name or `TBD-nnn`), `tbd` (a `TBD-nnn`) | Every bundle conflict must be present. Never remove one. `RESOLVED` needs `decision` and `decided_by`. |
| `tbd_register` | `id` (`TBD-nnn`), `description`, `section` (TOC key), `owner` (name, or the literal `TBD`), `origin` (list of `G-nn`, `Q-nn`, `C-nn`, or `[]`), `source` (list of tags, may be `[]`), `status` (`OPEN` or `CLOSED`), `resolution` (when CLOSED) | Every `TBD-nnn` used anywhere in the spec must be registered, and every registered ID must be used. `owner: TBD` is the only place a bare TBD is allowed. |
| `glossary` | `term`, `definition`, `source` | Rendered in the `glossary` section. |
| `traceability` | `source_tag`, `source_id` (for example `BR-001`), `statement` (short), `doc_ids` (list of `FR-`, `BRL-`, `NF-` IDs), `sections` (list of TOC keys), `test_cases` (list of IDs or `TBD-nnn`) | One row per source requirement ID in the bundle Requirement Register. `doc_ids` or `sections` must not both be empty. |

## 4. `sections` and content blocks

```yaml
sections:
  <toc_key>:
    guidance: "..."          # optional; copied by init from the TOC; ignored by validate and build
    not_applicable: "reason"  # optional sections only; replaces content
    content: [ <block>, ... ] # ordered list of blocks
```

A required section needs at least one block that is not a `note` (`not_applicable` is not allowed there).
A section with children (for example `data_requirements`) may hold an introduction; the children are separate keys
in the same `sections` map, never nested. Every block has a `type`. Unknown types are errors.

### 4.1 `paragraph`
```yaml
- type: paragraph
  text: "The programme goes live in Q2 2027 [S1, S2]."
```
`text` is plain text with optional `**bold**`, `*italic*`, `` `code` ``. A paragraph that states a fact ends with a citation (section 5).

### 4.2 `list`
```yaml
- type: list
  ordered: false              # default false
  items: ["Item numbers are trimmed [S1].", "Descriptions are mandatory [S1]."]
```

### 4.3 `note`
```yaml
- type: note
  kind: assumption            # assumption | constraint | note | warning
  text: "Items shared across sites are loaded once per organization, TBD-004 [Q-08]."
```
Assumptions are always listed again in `assumptions_constraints`.

### 4.4 `table`
```yaml
- type: table
  id: T-01                    # unique, T-nn
  caption: "Source columns used"
  columns: ["Field", "Description", "Source"]
  rows:
    - ["SEGMENT1", "Item number", "[S1]"]
    - ["ORGANIZATION_CODE", "Organization", "[S1]"]
```
Every row has exactly `len(columns)` cells, all strings, none empty (use `TBD-nnn`). Include a `Source` column or cite in the row.

### 4.5 `requirements`
```yaml
- type: requirements
  id: T-02
  caption: "Functional requirements"
  items:
    - id: FR-001                # FR-nnn here; NF-nnn in non_functional_requirements
      statement: "The system shall trim and upper-case item numbers before duplicate checks."
      priority: Must            # Must | Should | Could | Won't | TBD-nnn
      source: [S1, S2]          # required, non-empty
      source_ref: [BR-001, US-002]   # IDs from the bundle Requirement Register (may be [])
      notes: ""                 # optional
```
Rendered columns: `ID | Requirement | Priority | Source | Source ref`. IDs are unique across the spec.

### 4.6 `business_rules`
```yaml
- type: business_rules
  id: T-03
  caption: "Business rules"
  items:
    - id: BRL-001
      rule: "Inactive items are out of scope."
      rationale: "Stated in the BRD; the workshop notes disagree [C-02]."
      source: [S1, S4]
      source_ref: [BRU-4]
```
Rendered columns: `ID | Rule | Rationale | Source | Source ref`. A rule that is part of a conflict cites the `C-nn`.

### 4.7 `diagram`
```yaml
- type: diagram
  id: DG-02                   # DG-nn, unique; recommended ones come from the TOC
  diagram_type: process_flow  # one of the 12 types in the diagram guide
  format: mermaid             # mermaid | graphviz | drawio
  title: "End-to-end process flow"
  caption: "Figure: extract to load with quality gates [S1]"
  source: |                   # diagram source text (mermaid or DOT); required unless drawio
    flowchart LR
      A[Extract EBS items] --> B[Transform]
      B --> C{Validate}
      C -->|pass| D[Package]
  source_file: ""             # drawio only: path to the .drawio file, relative to spec.yaml
  cite: [S1]                  # sources the content is drawn from, non-empty
```
At most 15 nodes. `init` creates stubs for the recommended diagrams with `source: ""`; an empty source counts as "diagram missing".

### 4.8 `registry`
```yaml
- type: registry
  registry: tbd_register      # revision_history | sources | conflicts | tbd_register | glossary | traceability
```
Renders the top-level registry as a table at this position. Used by the sections `revision_history`, `source_register`
(`sources`), `conflicts`, `tbd_register`, `glossary` and `traceability_matrix`. The built-in mapping is:

| Section key | registry |
|-------------|----------|
| `revision_history` | `revision_history` |
| `source_register`, `references` | `sources` |
| `conflicts` | `conflicts` |
| `tbd_register` | `tbd_register` |
| `glossary` | `glossary` |
| `traceability_matrix` | `traceability` |

### Table shapes for table-style sections
These sections use the block and the column names below. `validate` checks the shape; `build` renders it.

| Section | Block | Columns / item fields |
|---------|-------|-----------------------|
| `functional_requirements` | `requirements` | `FR-nnn` items |
| `non_functional_requirements` | `requirements` | `NF-nnn` items (priority may carry the target in `notes`) |
| `business_rules` | `business_rules` | `BRL-nnn` items |
| `field_mapping` | `table` | `Mapping ID`, `Source field`, `Target field`, `Rule`, `Notes`, `Source` |
| `transformation_rules` | `table` | `Rule ID`, `Type`, `Logic`, `Expected result`, `Source` |
| `validation_rules` | `table` | `Rule ID`, `Layer`, `Severity`, `Logic`, `Source` |
| `reference_data` | `table` | `Lookup`, `Source value`, `Target value`, `Source` (unconfirmed target values are `TBD-nnn`) |
| `traceability_matrix`, `tbd_register`, `conflicts`, `source_register`, `revision_history`, `glossary` | `registry` | see section 3 |

## 5. Citations, TBD and conflict syntax

| Syntax | Regex | Meaning |
|--------|-------|---------|
| `[S1]`, `[S1, S3]` | `\[S\d+(?:\s*,\s*S\d+)*\]` | Cited source tags (must exist in `sources`). |
| `[S2:US-004]` | `\[S\d+:[A-Z]+-\d+\]` | Tag plus the requirement ID or locator inside that source. Combinations are allowed: `[S1, S2:US-004]`. |
| `[C-01]` | `\[C-\d{2}\]` | Reference to a conflict in `conflicts`. |
| `[G-03]`, `[Q-08]` | `\[(?:G\|Q)-\d{2}\]` | Reference to a bundle gap or open question. |
| `TBD-004` | `\bTBD-\d{3}\b` | Unknown value. Must be in `tbd_register`. Written where the value belongs: `"Cutover window: TBD-007 [G-07]"`. |

A bare `TBD` (no number) inside text or a cell is a warning. A table cell or paragraph with a fact and no citation is a warning (error in `--strict`).
Citations use the tags of `sources`; a tag that is not registered is an error.

## 6. IDs

| Prefix | Used for | Format |
|--------|----------|--------|
| `FR-` | functional requirement | `FR-001` |
| `BRL-` | business rule in this document | `BRL-001` |
| `NF-` | non-functional requirement | `NF-001` |
| `DG-` | diagram | `DG-01` (`DG-07` and up for extra figures) |
| `T-` | table | `T-01` |
| `TBD-` | unknown | `TBD-001` |
| `C-`, `G-`, `Q-` | bundle conflict, gap, open question | `C-01`, `G-01`, `Q-01` |
| `S` | source tag | `S1` |

Source IDs (`BR-001`, `US-002`, `NFR-003`, `BRU-4`, `REQ-001`) are never renumbered; they appear in `source_ref`.

## 7. What `init` produces

`python scripts/docgen.py init` writes a spec with: `spec_version`, `document_type`, `toc`, empty-but-valid `metadata`
(`status: draft`, signoff `PENDING`, unknown fields `TBD-nnn`), `sources` and `conflicts` copied from the bundle,
one `tbd_register` entry per bundle gap and open question (`origin` set), one `traceability` row per bundle requirement ID
(`doc_ids: []`), and for every TOC key a section with `guidance` and `content: []`. Sections that map to a registry
get the matching `registry` block; sections with recommended diagrams get a `diagram` stub (`source: ""`).
It refuses to overwrite an existing spec without confirmation, to protect hand-written content.

## 8. Checks derived from this schema (for `validate`)

| Layer | Examples |
|-------|----------|
| 1 Structure | top-level keys valid; every TOC key present, no unmatched keys; block types known; IDs unique |
| 2 Completeness | required sections have content; optional empty sections have `not_applicable`; metadata filled or TBD |
| 3 Diagrams | recommended diagrams present with source; type and format valid; at most 15 nodes; caption present |
| 4 Content | table shape and cell counts; citation syntax and known tags; every `TBD-nnn` registered; conflicts all listed; table-style columns; bundle requirement IDs all in `traceability` and in the document |
| Reporting | open TBD count, unresolved conflict count, sign-off gate `PENDING` |

## 9. Minimal valid example

```yaml spec-example
spec_version: 1
document_type: FSD
toc: {template: default, version: 1}
metadata:
  title: "FSD: Inventory Item Migration"
  object_name: Inventory Item Migration
  programme: TBD-001
  version: "0.1"
  status: draft
  date: TBD-002
  authors: [TBD-003]
  bundle: {file: output/requirements_bundle.md, generated: "2026-01-01 00:00 UTC"}
  signoff: {required: true, status: PENDING, approver: TBD-004, date: TBD-004}
revision_history:
  - {version: "0.1", date: TBD-002, author: TBD-003, summary: "First draft generated from the requirements bundle"}
sources:
  - {tag: S1, file: brd_inventory_item_migration.md, role: Business Requirements Document, authority: authoritative}
  - {tag: S2, file: user_stories_rice_requirements.xlsx, role: User stories and RICE requirements, authority: high}
  - {tag: S4, file: meeting_notes_item_workshop.md, role: Workshop meeting notes, authority: medium}
conflicts:
  - id: C-02
    topic: inactive_items_in_scope
    values:
      - {source: S1, value: "No", location: "BRU-4"}
      - {source: S4, value: "Yes, migrate as Inactive", location: "Decision 3"}
    status: UNRESOLVED
    decided_by: TBD-004
    tbd: TBD-005
tbd_register:
  - {id: TBD-001, description: "Programme name not stated", section: document_control, owner: TBD, origin: [], source: [], status: OPEN}
  - {id: TBD-002, description: "Document date", section: document_control, owner: TBD, origin: [], source: [], status: OPEN}
  - {id: TBD-003, description: "Author", section: document_control, owner: TBD, origin: [], source: [], status: OPEN}
  - {id: TBD-004, description: "Sign-off owner", section: approvals, owner: TBD, origin: [G-03], source: [S2], status: OPEN}
  - {id: TBD-005, description: "Decision on inactive items", section: business_rules, owner: TBD, origin: [C-02], source: [S1, S4], status: OPEN}
  - {id: TBD-006, description: "Test case IDs not stated in any source", section: traceability_matrix, owner: TBD, origin: [], source: [], status: OPEN}
glossary:
  - {term: FBDI, definition: "File-Based Data Import", source: [S1]}
traceability:
  - {source_tag: S1, source_id: BR-001, statement: "Item identity is unique", doc_ids: [FR-001], sections: [functional_requirements], test_cases: [TBD-006]}
sections:
  functional_requirements:
    content:
      - type: requirements
        id: T-01
        caption: "Functional requirements"
        items:
          - {id: FR-001, statement: "The system shall make organization plus item number unique.", priority: Must, source: [S1], source_ref: [BR-001]}
  business_rules:
    content:
      - type: business_rules
        id: T-02
        caption: "Business rules"
        items:
          - {id: BRL-001, rule: "Inactive items are in or out of scope: see C-02.", rationale: "Sources disagree [C-02].", source: [S1, S4], source_ref: [BRU-4]}
  process_flow:
    content:
      - type: diagram
        id: DG-02
        diagram_type: process_flow
        format: mermaid
        title: "End-to-end process flow"
        caption: "Figure 1: extract, transform, validate, package [S1]"
        source: |
          flowchart LR
            A[Extract] --> B[Transform] --> C{Validate} -->|pass| D[Package]
        cite: [S1]
```

The example is intentionally partial (the other TOC keys are omitted, so `validate` would report them as missing).
