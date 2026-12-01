# Spec Validation Report: FSD

| Field | Value |
|---|---|
| Spec | `C:/Users/AgamRawat/Desktop/FDP/tech-doc-toolkit/output/spec.yaml` |
| Requirements bundle | `C:/Users/AgamRawat/Desktop/FDP/tech-doc-toolkit/output/requirements_bundle.md` |
| Document type | FSD |
| TOC | built-in default (templates/fsd_toc.yaml) |
| Mode | strict (warnings fail) |
| Generated (UTC) | 2026-12-01 09:15:55Z |
| Tool | `python scripts/docgen.py validate` |

## 1. Result

**PASS**: 0 errors, 0 warnings, 3 information items from 35 checks.

The spec is structurally complete and consistent with the requirements bundle. Open TBDs, unresolved conflicts and the sign-off gate (section 3) are reported, not hidden.

## 2. Findings by layer

| Layer | Checks | Errors | Warnings | Info |
|---|---|---|---|---|
| structure | 7 | 0 | 0 | 0 |
| completeness | 5 | 0 | 0 | 0 |
| diagrams | 4 | 0 | 0 | 0 |
| content | 12 | 0 | 0 | 0 |
| coverage | 4 | 0 | 0 | 0 |
| reporting | 3 | 0 | 0 | 3 |

## 3. Reporting: open items and sign-off gate

| Measure | Value |
|---|---|
| Open TBDs | 40 of 40 registered |
| Unresolved conflicts | 4 of 4 (all values listed, no winner chosen) |
| Items with a TBD priority | 16 of 25 requirement items |
| Sections | 40 of 40 populated (33 required) |
| Requirements | 15 functional, 10 non-functional, 11 business rules |
| Tables and diagrams | 17 tables, 6 diagrams (limit 15 nodes each) |
| Requirement IDs traced | 30 of 30 bundle IDs |
| Sign-off gate | PENDING |

**Sign-off gate.** Business stakeholder sign-off is required before this document is treated as final. The gate is shown as information and never as an error: validation cannot grant approval. The spec records `metadata.signoff.status = PENDING` and `metadata.status = draft`. Only a named person sets `SIGNED_OFF`.

## 4. Checks

| Check | Layer | Description | Result | Errors | Warnings |
|---|---|---|---|---|---|
| ST-01 | structure | Top-level keys are valid and complete | PASS | 0 | 0 |
| ST-02 | structure | Spec version, document type and TOC block match | PASS | 0 | 0 |
| ST-03 | structure | Section keys match the TOC (none missing, none unmatched) | PASS | 0 | 0 |
| ST-04 | structure | Section entries and block types are valid | PASS | 0 | 0 |
| ST-05 | structure | IDs (FR, NF, BRL, DG, T, TBD, C) are well formed and unique | PASS | 0 | 0 |
| ST-06 | structure | Registry entries have the required fields | PASS | 0 | 0 |
| ST-07 | structure | Metadata and sign-off block are valid | PASS | 0 | 0 |
| CM-01 | completeness | Required sections have content | PASS | 0 | 0 |
| CM-02 | completeness | Empty optional sections are explained (not_applicable) | PASS | 0 | 0 |
| CM-03 | completeness | Registry sections show their registry | PASS | 0 | 0 |
| CM-04 | completeness | Table-style sections use the schema blocks and columns | PASS | 0 | 0 |
| CM-05 | completeness | Metadata filled; revision history and sources present | PASS | 0 | 0 |
| DI-01 | diagrams | Recommended diagrams are present with a source | PASS | 0 | 0 |
| DI-02 | diagrams | Diagram type, format, title, caption and citations are valid | PASS | 0 | 0 |
| DI-03 | diagrams | At most 15 nodes per diagram | PASS | 0 | 0 |
| DI-04 | diagrams | Every diagram is referred to in the text | PASS | 0 | 0 |
| CT-01 | content | Tables are well formed (cells per row, no empty cells) | PASS | 0 | 0 |
| CT-02 | content | Requirement and business-rule items are complete | PASS | 0 | 0 |
| CT-03 | content | Citation syntax and source tags are valid | PASS | 0 | 0 |
| CT-04 | content | Citation locators exist in the cited source | PASS | 0 | 0 |
| CT-05 | content | Statements carry a citation or a registered TBD | PASS | 0 | 0 |
| CT-06 | content | TBD markers are registered, used and never bare | PASS | 0 | 0 |
| CT-07 | content | All bundle conflicts are listed with every value | PASS | 0 | 0 |
| CT-08 | content | All bundle gaps and open questions are carried as TBDs | PASS | 0 | 0 |
| CT-09 | content | Numbers and dates come from the bundle | PASS | 0 | 0 |
| CT-10 | content | No unknown-value words (N/A, TBC) | PASS | 0 | 0 |
| CT-11 | content | Glossary entries are complete and unique | PASS | 0 | 0 |
| CT-12 | content | Spec sources and bundle timestamp match the bundle | PASS | 0 | 0 |
| RC-01 | coverage | Every bundle requirement ID is traced | PASS | 0 | 0 |
| RC-02 | coverage | Traceability references exist in the document | PASS | 0 | 0 |
| RC-03 | coverage | Every bundle requirement ID appears in the document body | PASS | 0 | 0 |
| RC-04 | coverage | Items that cite a requirement are traced from it | PASS | 0 | 0 |
| RP-01 | reporting | Open TBD count | INFO | 0 | 0 |
| RP-02 | reporting | Unresolved conflict count | INFO | 0 | 0 |
| RP-03 | reporting | Sign-off gate | INFO | 0 | 0 |

## 5. Requirement coverage (reconciliation)

Every requirement ID of the bundle must be traced and must appear in the document body.

| Source | IDs in bundle | Traced | In document body |
|---|---|---|---|
| S1 | 11 | 11 | 11 |
| S2 | 9 | 9 | 9 |
| S3 | 10 | 10 | 10 |
| Total | 30 | 30 | 30 |

## 6. Findings by section

| Section | Errors | Warnings | Info |
|---|---|---|---|
| metadata | 0 | 0 | 1 |
| registry:conflicts | 0 | 0 | 1 |
| registry:tbd_register | 0 | 0 | 1 |

## 7. Findings

No errors and no warnings.

### Information

| Check | Section | Message |
|---|---|---|
| RP-01 | registry:tbd_register | 40 of 40 TBDs are OPEN (reported, not an error) |
| RP-02 | registry:conflicts | 4 of 4 conflicts are UNRESOLVED; every value is listed and none is chosen |
| RP-03 | metadata | sign-off gate PENDING: stakeholder sign-off is required before the document is final |

## 8. How to read this report

- **ERROR** blocks the build: fix the spec (never the report) and run `validate` again.
- **WARNING** is a quality issue; `--strict` turns warnings into a failing exit code.
- **INFO** reports open TBDs, unresolved conflicts and the sign-off gate; it never fails a run.
- Exit codes: `0` clean, `1` errors (or warnings with `--strict`), `2` unreadable input.
