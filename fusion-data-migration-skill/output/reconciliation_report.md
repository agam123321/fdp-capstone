# Reconciliation Report: inventory-item-migration v0.1.0 (draft)

Status: **BALANCED**. Run id: run-local.

## Row accounting

**source 96 = accepted 64 + rejected 25 + excluded 7** (sum 96, holds).

| Stage | File | Rows | Detail |
|---|---|---|---|
| source | `source_items.csv` | 96 |  |
| excluded | `excluded_items.csv` | 7 | EX-001 2, EX-002 5 |
| transformed | `EgpSystemItemsInterface.csv` | 89 |  |
| rejected | `rejected_rows.csv` | 25 | ERROR 25 |
| accepted | `validated/EgpSystemItemsInterface.csv` | 64 |  |

## Per tab

| Tab | Transformed | Validated | Dropped with rejected records |
|---|---|---|---|
| EgpSystemItemsInterface | 89 | 64 | 25 |
| EgpItemCategoriesInterface | 89 | 64 | 25 |

## Checks

| Check | Severity | Status | Description | Expected | Actual |
|---|---|---|---|---|---|
| VAL-R-001 | ERROR | PASS | Source rows = accepted + rejected + excluded. | `96` | `96` |
| VAL-R-002 | ERROR | PASS | Rows in the main tab = source rows - excluded rows. | `89` | `89` |
| VAL-R-003 | ERROR | PASS | Category tab row count equals main tab row count (one category row per item). | `89` | `89` |
| REC-001 | ERROR | PASS | Every source row number appears in exactly one of accepted, rejected, excluded. | `0` | `0` |
| REC-002 | ERROR | PASS | transform_summary.json agrees with source_items.csv, excluded_items.csv and the tab files. | `{"source_rows": 96, "excluded_rows": 7, "transformed_rows": 89, "staging_rows": 89}` | `{"source_rows": 96, "excluded_rows": 7, "transformed_rows": 89, "staging_rows": 89}` |
| REC-003 | ERROR | PASS | Transformed rows = validated rows + rejected records (main tab). | `89` | `89` |
| REC-004 | ERROR | PASS | EgpItemCategoriesInterface: rows of rejected records are removed, one row per rejected record. | `25` | `25` |
| REC-005 | ERROR | PASS | Staging rows equal main tab rows (transformed and validated). | `[89, 64]` | `[89, 64]` |
| REC-006 | ERROR | PASS | validation_report.json agrees with rejected_rows.csv and the validated set. | `{"records_total": 89, "records_accepted": 64, "records_rejected": 25}` | `{"records_total": 89, "records_accepted": 64, "records_rejected": 25}` |
| REC-007 | ERROR | PASS | Validation reports no unresolved ERROR. | `0` | `0` |

## Excluded rows

| Excel row | Key | Rule |
|---|---|---|
| 43 | IO3|EL-RES-1003 | EX-001 |
| 44 | IO3|RM-ALR-3004 | EX-001 |
| 76 | IO3|EL-OLD-1201 | EX-002 |
| 77 | IO1|EL-OLD-1202 | EX-002 |
| 78 | IO2|ME-OLD-2301 | EX-002 |
| 79 | IO3|RM-OLD-3101 | EX-002 |
| 80 | IO1|PK-OLD-4201 | EX-002 |

## Rejected rows

| Excel row | Key | Reason | Rules |
|---|---|---|---|
| 45 | SEA|EL-RES-1004 | ERROR | VAL-U-001;VAL-U-003 |
| 46 | SEA|ME-BLT-2002 | ERROR | VAL-U-001;VAL-U-003 |
| 47 | DAL|RM-PVC-3006 | ERROR | VAL-U-001;VAL-U-003 |
| 48 | CHI|MR-WPE-5003 | ERROR | VAL-U-001;VAL-U-003 |
| 49 | CHI|EL-CAP-1101 | ERROR | VAL-C-002 |
| 50 | SEA|EL-CAP-1102 | ERROR | VAL-C-002 |
| 51 | DAL|ME-NUT-2101 | ERROR | VAL-C-002 |
| 52 | CHI|MR-TAP-5101 | ERROR | VAL-C-002 |
| 53 | SEA|PK-LBL-4101 | ERROR | VAL-C-002 |
| 62 | SEA|ME-SCR-2201 | ERROR | VAL-C-003 |
| 63 | DAL|ME-SCR-2202 | ERROR | VAL-C-003 |
| 64 | CHI|ME-SCR-2203 | ERROR | VAL-C-003 |
| 65 | SEA|ME-SCR-2204 | ERROR | VAL-C-003 |
| 67 | CHI|MR-ODD-5201 | ERROR | VAL-C-004;VAL-C-008 |
| 68 | SEA|MR-ODD-5202 | ERROR | VAL-C-004;VAL-C-008 |
| 69 | DAL|MR-ODD-5203 | ERROR | VAL-C-004;VAL-C-008 |
| 70 | CHI|MR-ODD-5204 | ERROR | VAL-C-004;VAL-C-008 |
| 71 | SEA|MR-ODD-5205 | ERROR | VAL-C-004;VAL-C-008 |
| 73 | CHI|MR-ODD-5207 | ERROR | VAL-C-005 |
| 74 | |MR-ODD-5208 | ERROR | VAL-C-001;VAL-C-008 |
| 75 | DAL|MR-ODD-5209 | ERROR | VAL-C-006 |
| 82 | CHI|EL-DAT-1301 | ERROR | VAL-B-003 |
| 86 | SEA|BD-DSC-9002 | ERROR | VAL-F-003 |
| 89 | SEA|BD-PRC-9005 | ERROR | VAL-B-001 |
| 97 | MST|FG-PUMP-9999-A | ERROR | VAL-B-010 |

Category rows rejected without an item (outside the equation): 0.

## Sign-off gate

**PKG-008 status: PENDING.** Business stakeholder sign-off on the validation and reconciliation reports is a manual gate before packaging.
