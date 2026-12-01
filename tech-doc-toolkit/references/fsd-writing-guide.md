# FSD Writing Guide: Section by Section

For each TOC key of `templates/fsd_toc.yaml` (40 sections; `*` = required): what to write, which bundle part to use,
and which block types to use. Always apply [`content-rules.md`](content-rules.md); formats are in [`spec-schema.md`](spec-schema.md).
Where the bundle has no content, write a short paragraph naming what is unknown, with a `TBD-nnn`.

| # | Key | Write | Bundle source | Blocks |
|---|-----|-------|---------------|--------|
| 1 | `document_control`* | Title, object, version, status, bundle used, sign-off status PENDING. Unnamed authors and dates are TBD. | Source Register, Gaps | `table` (metadata), `paragraph` |
| 1.1 | `revision_history`* | One row: version 0.1, first draft. | none | `registry` |
| 1.2 | `approvals`* | Approvers and sign-off status. The gate is required. Names stated in sources only. | Gaps (sign-off owner), Q | `table`, `note` |
| 2 | `introduction`* | Two or three sentences linking to the children. | BRD | `paragraph` |
| 2.1 | `purpose`* | Purpose of the object and of the FSD. | BRD objectives | `paragraph`, `list` |
| 2.2 | `scope`* | In scope and out of scope; volumes; organizations. Conflicts on scope (`C-02`) are cross-referenced. | BRD scope, Gaps | `list`, `table` |
| 2.3 | `assumptions_constraints`* | Fixed dates, volumes and tooling, each cited. All assumptions from `note` blocks. | Fact Register | `table` (ID, statement, source) |
| 2.4 | `references` | Source tags and related documents. | Source Register | `registry` |
| 3 | `business_context`* | Short intro. | BRD | `paragraph` |
| 3.1 | `business_overview`* | Company, programme, objectives, business need. Use figures from sources only. | BRD | `paragraph`, `list` |
| 3.2 | `current_state`* | Legacy system, current process, pain points. | BRD, meeting notes | `paragraph`, `list` |
| 3.3 | `future_state`* | Target system and process. DG-01 context diagram. | BRD, stories | `paragraph`, `diagram` |
| 4 | `solution_overview`* | Intro to the flow. | BRD | `paragraph` |
| 4.1 | `process_flow`* | Steps from extract to load with the quality gates. DG-02. | BRD, stories | `list` (ordered), `diagram` |
| 4.2 | `actors_roles` | Roles and responsibilities; names TBD unless sourced. | Stories (personas), Gaps | `table` |
| 5 | `functional_requirements`* | Requirements with ID, priority, source. One per row, from user stories and BRD requirements. | Requirement Register (`BR-`, `US-`) | `requirements` |
| 6 | `business_rules`* | Rules with rationale. Rules affected by a conflict cite it. | BRD rules (`BRU-`) | `business_rules` |
| 7 | `data_requirements`* | Intro to the data topics. | BRD | `paragraph` |
| 7.1 | `source_data`* | Source system, object, columns, volume (cite the volume conflict `C-01`). | BRD, stories | `table` |
| 7.2 | `target_data`* | Target structures, files, required status; unconfirmed names TBD. DG-03. | BRD, stories | `table`, `diagram` |
| 7.3 | `field_mapping`* | Mapping rows: ID, source field, target field, rule, notes, source. | BRD mapping, stories | `table` |
| 7.4 | `transformation_rules`* | Rule ID, type, logic, expected result. | BRD rules | `table` |
| 7.5 | `reference_data` | Code conversions; target-side values TBD unless sourced. DG-04. | BRD | `table`, `diagram` |
| 8 | `validation_reconciliation`* | Intro and the quality targets. | NFR sheet | `paragraph` |
| 8.1 | `validation_rules`* | Rule ID, layer (format, business, completeness, uniqueness), severity, logic. | BRD, NFR | `table` |
| 8.2 | `reconciliation`* | Row-count reconciliation and audit evidence (source = accepted + rejected + excluded if sourced). | BRD, NFR | `paragraph`, `table` |
| 8.3 | `error_handling`* | Rejected, excluded and quarantined records; who corrects them (gap `G-06`). DG-05. | BRD, e-mail | `paragraph`, `list`, `diagram` |
| 9 | `interfaces_integration`* | Interfaces, files, load method, job sequence; unconfirmed items TBD. DG-06. | BRD, stories | `table`, `diagram` |
| 10 | `non_functional_requirements`* | Targets (quality, completeness, performance, audit); undefined targets TBD. | NFR sheet (`NFR-`) | `requirements` |
| 11 | `security_access` | Roles and access for running, signing off and loading. Mostly TBD unless sourced. | Gaps | `table` or `not_applicable` |
| 12 | `cutover_rollback` | Window, sequence, rollback approach (gaps `G-05`, `G-07`, `G-08`). | Gaps, notes | `paragraph` with TBDs |
| 13 | `testing_acceptance`* | Scenarios and acceptance criteria stated in sources; test case IDs TBD unless sourced. | Stories (acceptance criteria) | `table` |
| 14 | `open_items`* | Counts and a pointer to the registers. | Summary | `paragraph` |
| 14.1 | `tbd_register`* | All TBDs. | all | `registry` |
| 14.2 | `conflicts`* | All conflicts from the bundle, UNRESOLVED. | Conflicts | `registry` |
| 14.3 | `risks_issues` | Risks stated in sources. | BRD, notes | `table` or `not_applicable` |
| 15 | `traceability_matrix`* | Source requirement to document ID to section to test. | Requirement Register | `registry` |
| 16 | `appendix`* | Pointer to the glossary and source register. | none | `paragraph` |
| 16.1 | `glossary` | Abbreviations and terms used. | all | `registry` |
| 16.2 | `source_register`* | S1..Sn in precedence order. | Source Register | `registry` |

## Order of work

1. Read the whole bundle. List conflicts, gaps and questions; create the TBD register from them first.
2. Fill `sources`, `conflicts`, `tbd_register`, `traceability` (all bundle IDs, `doc_ids` empty).
3. Write requirements (5, 10), rules (6), data (7), validation (8).
4. Write context sections (2, 3, 4), then the interfaces, cutover and testing sections (9, 11 to 13).
5. Add the six diagrams.
6. Fill `doc_ids` and `sections` in `traceability`, add the glossary, fill document control.
7. Run the self-review checklist in `skills/fsd/SKILL.md`, then `validate`.

## Project TOC overrides

A project can change the TOC (`--template`). Keys then differ from this table: use `toc --format keys` and follow the resolved TOC;
the writing rules do not change. A section added by `add` is optional by default; give it content or `not_applicable`.
