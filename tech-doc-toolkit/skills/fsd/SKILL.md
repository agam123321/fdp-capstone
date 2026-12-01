---
name: fsd
description: >-
  Write a Functional Specification Document (FSD) for an Oracle Fusion Cloud RICE object (for example the
  Inventory Item migration) from raw requirements, with source citations, TBD markers, diagrams and
  validation. Use when the user says "write an FSD", "create a functional specification", "document this
  RICE object", "generate spec.yaml for an FSD", "validate the FSD spec", "build the FSD document", or
  "merge the BRD, user stories, notes and e-mails into an FSD". Do not use for TDD or architecture
  documents (they need their own TOC and skill) or for data migration code.
version: 1.0
document_type: FSD
skill_format: tech-doc-toolkit/1
---

# FSD Skill: Functional Specification Document

Produces an FSD in six steps: `ingest` -> TOC -> `init` -> write `spec.yaml` -> `validate` -> `build`.
The AI drafts, the consultant reviews. **Never invent facts. Unknown = TBD. Every statement is cited.**
Run every command from the `tech-doc-toolkit/` folder.

## 1. Front Matter

The YAML block at the top of this file: `name` (`fsd`), `description` (when to use the skill, with trigger phrases and
what it is not for), `version`, `document_type` and `skill_format`. The agent loads the skill on demand when a request matches the description.

## 2. Workflow

| # | Step | Command / action | Output |
|---|------|------------------|--------|
| 0 | Select the type | Confirm with the user: FSD. Only `templates/fsd_toc.yaml` exists; for TDD or architecture stop and say a new TOC and skill are needed. | document type |
| 1 | Ingest | `python scripts/docgen.py ingest --input-dir examples --sources examples/sources.yaml --output output/requirements_bundle.md` | `output/requirements_bundle.md` |
| 2 | Resolve the TOC | `python scripts/docgen.py toc --format table` (add `--template FILE` for a project override, `--required-only` for the must-have list, `--format keys` for the key list) | TOC keys |
| 3 | Scaffold | `python scripts/docgen.py init --bundle output/requirements_bundle.md --output output/spec.yaml` (add `--template FILE` if step 2 used one) | `output/spec.yaml` skeleton |
| 4 | Write | Fill every section of `spec.yaml` from the bundle only. See [content rules](#3-content-rules), [spec schema](../../references/spec-schema.md), [writing guide](../../references/fsd-writing-guide.md). | populated `spec.yaml` |
| 5 | Validate | `python scripts/docgen.py validate --spec output/spec.yaml --bundle output/requirements_bundle.md --report output/validation_report.md`, then fix and rerun; finish with `... --strict` (fails on warnings) | validation report |
| 6 | Build | `python scripts/docgen.py build --spec output/spec.yaml --format docx,md --output-dir output/build` (`pdf`, `html` are best effort) | DOCX, MD, `diagrams/` |
| 7 | Review (optional) | Walk through TBDs and conflicts with the business owner, correct the spec, rebuild, update `metadata.version`, `status` and `revision_history`. | approved document |

Implementation status (check before relying on it): `ingest`, `toc`, `init`, `validate` and `build` are all implemented. No command returns exit 3 (not implemented) at present; if one ever does, say so, do not pretend it ran, and tell the user. `build` validates first and refuses (exit 1, nothing written) when the spec has errors. It needs Graphviz (`dot`), Mermaid CLI (`mmdc`) and a Chromium browser (Edge or Chrome) to draw diagrams; set `DOCGEN_DOT`, `DOCGEN_MMDC` and `DOCGEN_BROWSER` if they are not on the PATH. `--strict` also fails when a diagram cannot be rendered. Every built file shows the draft banner and sign-off `PENDING` until a named person sets `SIGNED_OFF` in the spec.

Exit codes: `0` ok, `1` check failed (`validate`, `build`), `2` bad input or configuration (`ERROR: ...` on stderr), `3` not implemented yet. Stop on any non-zero exit and report the message.

### 2.1 Reading the ingest output
`requirements_bundle.md` has: Summary, Source Register (tags `S1`, `S2` ... in precedence order, most authoritative first), **Conflicts** (`C-nn`), **Gaps** (`G-nn`), **Open Questions** (`Q-nn`), Fact Register, Requirement Register (`BR-`, `US-`, `NFR-` IDs) and the source content. Read it fully before writing. Ingest prints one `CONFLICT C-nn` line per conflict; copy them into the spec, never choose a winner silently.

### 2.2 Error handling and edge cases

| Situation | What to do |
|-----------|------------|
| No input files, folder missing or bad `sources.yaml` (exit 2) | Stop. Tell the user what is missing. Do not write a spec from memory. |
| A source is `MISSING` or `SKIPPED` (corrupt, unsupported, `pypdf` or `python-docx` not installed, scanned PDF) | Continue with the others. Record a TBD for each topic only that source could have covered and list it in the TBD register. Tell the user. |
| Files in the folder not listed in `sources.yaml` (`unranked`) | Use them with the lowest authority and say so. Ask the user for their precedence. |
| Conflict between sources (`C-nn`) | List every value with its source in `conflicts` and in the text, cite `[C-nn]`, mark it UNRESOLVED, add a TBD for the decision owner. Never merge, average or pick the highest-precedence value as final. |
| Fact is TBD in every source, or in the Gaps list | Write `TBD-nn` plus a register entry with the gap id (`origin: G-nn`). Never fill in a plausible value. |
| Empty required section | Not allowed. If the sources say nothing, write one paragraph stating what is unknown, with a `TBD-nn`. |
| Empty optional section | Either write it, or set `not_applicable: "<reason>"`. Do not leave `content: []` unexplained. |
| Unknown TOC key (in the spec, or in a `--template` override: duplicate key, unknown key in `override`/`remove`, bad fields) | Exit 2 from `toc`/`init`. Fix the template or the spec key; never add content under an "Additional Information" heading or a key that is not in the TOC. |
| `--doc-type` other than FSD | `toc` fails because there is no built-in TOC. Stop and tell the user. |
| A figure needs more than 15 nodes | Split it into two diagrams or move detail to a table. See [diagram rules](#4-diagram-guidance). |
| Mermaid or Graphviz not installed (`build` prints `NOT_RENDERED` and a warning; `--strict` fails) | Keep the diagram source in the spec (it must still pass validation) and report that the image cannot be rendered. Never draw an image by hand. Install the tool or set `DOCGEN_DOT` / `DOCGEN_MMDC` / `DOCGEN_BROWSER`, then rebuild. |
| Sign-off gate | Business stakeholder sign-off is REQUIRED before the document is treated as final. Keep `metadata.signoff.status: PENDING` and `metadata.status: draft` until a named human approves. The agent never sets `SIGNED_OFF` and never invents an approver, date or name. |
| `validate` reports errors | Fix the spec, never the report. Rerun until 0 errors, then `--strict`. Remaining TBDs and conflicts are reported, not hidden. |

### 2.3 Self-review checklist (run before handing over)
- [ ] Every TOC key (`toc --format keys`) has an entry in `sections`, and no other key exists.
- [ ] Every required section has content; every optional empty section has `not_applicable` with a reason.
- [ ] Every fact, number, date, name and limit is traceable to a tag `[S1]`...; nothing comes from memory or from the decks.
- [ ] Every unknown is `TBD-nn`, and every `TBD-nn` is in `tbd_register`.
- [ ] Every conflict from the bundle is in `conflicts`, UNRESOLVED, with all values and their sources.
- [ ] Every requirement ID in the bundle (`BR-`, `US-`, `NFR-`) appears in the spec and in the traceability matrix.
- [ ] Requirement, rule and table IDs are unique; every table row has as many cells as columns.
- [ ] All six recommended diagrams (DG-01 to DG-06) exist, each with at most 15 nodes, a title and a caption.
- [ ] `metadata` has no invented names, owners or dates; sign-off is `PENDING`.
- [ ] `validate --strict` was run (or its non-availability reported), and the remaining TBD and conflict counts are stated to the user.

## 3. Content Rules

Detail and examples: [content rules](../../references/content-rules.md). The rules that matter most:

1. **No invented facts.** Use only what the bundle contains. Do not add SLAs, volumes, dates, owners, system names, field names, table names or Oracle values that no source states. Inference is allowed only as a labelled assumption (`note` block, kind `assumption`), listed in *Assumptions and Constraints* with a `TBD-nn` to confirm.
2. **TBD markers.** An unknown value is written `TBD-nn` (for example `TBD-004`), never left blank, never guessed, never "N/A". The same `TBD-nn` appears once in `tbd_register` with owner (`TBD` if unknown), section and origin (`G-nn`, `Q-nn`, `C-nn`). A bare `TBD` is tolerated only inside table cells and will be warned about.
3. **Source citations.** Every sentence or table row that states a fact ends with `[S1]`, `[S1, S3]` or `[S2:US-004]` (tag, optional locator). Only tags in `sources` are valid. Rows of requirement and business-rule tables carry a `source` list. Citing a source for something it does not say is a defect.
4. **Precedence and conflicts.** Cite the highest-precedence source first, but when sources disagree show all values and cite `[C-nn]`. Conflicts are listed, never merged. Facts that all sources agree on are cited with every agreeing tag.
5. **Tables.** Every table has a caption, a header row and rows with exactly as many cells as columns; no merged cells, no empty cells (use `TBD-nn`). Table-style sections (functional requirements, business rules, field mapping, transformation rules, validation rules, traceability matrix, glossary) must use the columns in the [spec schema](../../references/spec-schema.md#table-shapes-for-table-style-sections).
6. **Requirement IDs.** Use `FR-nnn` (functional), `BRL-nnn` (business rule) and `NF-nnn` (non-functional); keep the source IDs (`BR-001`, `US-004`, `NFR-003`) in `source_ref`, never renumber them.
7. **Traceability.** Every source requirement ID maps to at least one document ID and section in the traceability matrix. Test cases are `TBD-nn` unless a source names them.
8. **Style.** Plain, testable "shall" or active statements; one requirement per row; define each abbreviation once in the glossary; same term for the same thing everywhere.

## 4. Diagram Guidance

Detail, templates and examples: [diagram guide](../../references/diagram-guide.md).

- **12 diagram types** (`diagram_type`): `context`, `process_flow`, `swimlane`, `data_flow`, `data_model`, `state`, `sequence`, `component`, `deployment`, `use_case`, `integration`, `timeline`.
- **At most 15 nodes per figure.** Count boxes, actors, states, entities and lifelines. More than 15: split by stage or actor, or use a table.
- **Tools** (`format`): `mermaid` (flow, sequence, state, ER, timeline), `graphviz` (context, data flow, component, deployment, integration), `drawio` (only when a human will hand-edit; needs `source_file`). Source stays in the spec; images are rendered by `build`.
- **Recommended FSD figures** (from `templates/fsd_toc.yaml`): DG-01 `context` in `future_state`; DG-02 `process_flow` in `process_flow`; DG-03 `data_model` in `target_data`; DG-04 `data_flow` in `reference_data`; DG-05 `state` in `error_handling`; DG-06 `sequence` in `interfaces_integration`. Missing recommended diagrams are validation warnings.
- Every node and edge label must come from a source (or be `TBD`). Each diagram has `id`, `diagram_type`, `format`, `title`, `caption`, `source`, and the sources it is drawn from.

## 5. Bundled Files

| Folder | File | Purpose |
|--------|------|---------|
| `scripts/` | `scripts/docgen.py` | CLI: `ingest`, `toc`, `init`, `validate`, `build` (all implemented) |
| `templates/` | `templates/fsd_toc.yaml` | Built-in default FSD TOC: 40 sections (33 required), 6 recommended diagrams |
| `templates/` | `templates/toc_override.example.yaml` | Example project TOC override (`extends: default`, `override`, `remove`, `add`) |
| `references/` | [`references/spec-schema.md`](../../references/spec-schema.md) | The exact `spec.yaml` format used by `init`, `validate` and `build` |
| `references/` | [`references/content-rules.md`](../../references/content-rules.md) | Facts, TBD, citation, conflict and table rules with examples |
| `references/` | [`references/diagram-guide.md`](../../references/diagram-guide.md) | 12 diagram types, node limit, DG-01 to DG-06, Mermaid, Graphviz and draw.io templates |
| `references/` | [`references/fsd-writing-guide.md`](../../references/fsd-writing-guide.md) | What to write in each of the 40 TOC sections |
| `examples/` | `examples/sources.yaml` | Source precedence (S1 to S5) and expected facts for the Inventory Item migration |
| `examples/` | `examples/brd_inventory_item_migration.md` | S1, BRD (authoritative) |
| `examples/` | `examples/user_stories_rice_requirements.xlsx` | S2, user stories and RICE requirements |
| `examples/` | `examples/nfr_sheet.xlsx` | S3, non-functional requirements |
| `examples/` | `examples/meeting_notes_item_workshop.md` | S4, workshop notes |
| `examples/` | `examples/email_item_description_and_approval.eml` | S5, e-mail from the business owner |
| `examples/` | `examples/generate_examples.py` | Rebuilds the two `.xlsx` examples |

Outputs go to `output/` (`requirements_bundle.md`, `spec.yaml`, `validation_report.md`, `build/`). Input conventions the ingest parses: a line `FACT key = value`, `GAP: text`, `OPEN QUESTION: text`, a `Facts` sheet (`Key`, `Value`), an `Open Items` sheet (`Type`, `Text`), and tables with an `ID` column such as `BR-001`.
