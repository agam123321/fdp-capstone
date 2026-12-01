# Build Report: FSD: Inventory Item Migration

| Field | Value |
|---|---|
| Result | **BUILT** |
| Document | Functional Specification Document, version 0.1, status draft |
| Generated (UTC) | 2026-12-01 09:15:55Z |
| Formats | docx, md, html, pdf |
| Validation | PASS (0 errors, 0 warnings, 3 information items), strict |
| Tool | `python scripts/docgen.py build` |
| Renderers | graphviz: dot - graphviz version 16.1.2 (20261121.0218), mermaid-cli: 12.2.0, browser: msedge.exe |

## 1. Files

| File | Format | Status | Size (bytes) | SHA-256 (first 16) | Note |
|---|---|---|---|---|---|
| FSD_Inventory_Item_Migration_v0.1.docx | docx | WRITTEN | 484958 | ebb18f48a1030912 |  |
| FSD_Inventory_Item_Migration_v0.1.md | md | WRITTEN | 55483 | eb0220474e52f272 |  |
| FSD_Inventory_Item_Migration_v0.1.html | html | WRITTEN | 691492 | 6e6bfdc0b80319e3 |  |
| FSD_Inventory_Item_Migration_v0.1.pdf | pdf | WRITTEN | 1192894 | a845b78576e59a6b |  |

## 2. Diagrams

| ID | Type | Format | Status | Nodes | Pixels | Text size on A4 (pt) | Source | Image |
|---|---|---|---|---|---|---|---|---|
| DG-01 | context | graphviz | RENDERED | 6 | 1891 x 422 | 9.7 | diagrams/DG-01.dot | diagrams/DG-01.png |
| DG-02 | process_flow | mermaid | RENDERED | 10 | 2352 x 297 | 9.6 | diagrams/DG-02.mmd | diagrams/DG-02.png |
| DG-03 | data_model | mermaid | RENDERED | 4 | 1350 x 1734 | 12.0 | diagrams/DG-03.mmd | diagrams/DG-03.png |
| DG-04 | data_flow | graphviz | RENDERED | 11 | 1023 x 1608 | 13.5 | diagrams/DG-04.dot | diagrams/DG-04.png |
| DG-05 | state | mermaid | RENDERED | 7 | 1458 x 1467 | 12.0 | diagrams/DG-05.mmd | diagrams/DG-05.png |
| DG-06 | sequence | mermaid | RENDERED | 4 | 2352 x 1290 | 9.6 | diagrams/DG-06.mmd | diagrams/DG-06.png |

## 3. Checks on the written files

| Check | Result | Detail |
|---|---|---|
| BV-01 | PASS | 4 of 4 requested files written |
| BV-02 | PASS | DOCX opens: 40 headings, 28 tables, 6 images |
| BV-03 | PASS | Markdown: 40 headings, 6 image links |
| BV-04 | PASS | HTML: 40 headings, 6 embedded images |
| BV-05 | PASS | PDF opens: 26 pages |
| BV-06 | PASS | all 136 document and requirement IDs are present in docx, md, html, pdf |
| BV-07 | PASS | 6 of 6 diagrams rendered as valid PNG images |
| BV-08 | PASS | smallest diagram text is 9.6 pt on an A4 page (minimum 7.0 pt) |
| BV-09 | PASS | sign-off status is shown in every file (draft banner, sign-off PENDING) |

## Document status and sign-off

| Item | Value |
|---|---|
| Version | 0.1 |
| Status | draft |
| Date | TBD-001 |
| Sign-off | PENDING |
| Open TBDs | 40 of 40 |
| Unresolved conflicts | 4 of 4 |
| Sections | 40 |
| Tables | 27 |
| Figures | 6 |

**Sign-off gate.** Business stakeholder sign-off is required before this document is final. Every built file shows the draft banner until `metadata.signoff.status` is `SIGNED_OFF` in the spec, which only a named person sets. The build cannot grant approval.

## Revision history

| Version | Date | Author | Summary |
|---|---|---|---|
| 0.1 | TBD-001 | TBD-002 | First draft authored from the requirements bundle (S1 to S5): all sections written, 4 conflicts and 10 gaps carried as registered markers |
