# Validation Report: inventory-item-migration v0.1.0 (draft)

Status: **PASS_WITH_REJECTIONS**. Unresolved ERRORs: **0**.

## Summary

| Measure | Value |
|---|---|
| Records validated (main tab rows) | 89 |
| Accepted (validated set) | 64 |
| Rejected | 25 (ERROR 25, CASCADE 0) |
| Rejected category rows without an item | 0 |
| Record pass rate | 71.91% |
| Accepted records with warnings | 5 |
| Rule evaluations (record level) | 3204 (passed 3163, failed 41) |
| Rule pass rate | 98.72% |
| Failed ERROR results / WARNING results | 35 / 6 |
| Completeness of required cells, transformed tab | 97.88% (17 of 801 missing), target 99%: NOT met (WARNING VAL-C-009) |
| Completeness of required cells, validated set | 100.00%, target 99%: met |

## Rejected row handling

- A record is one main tab row plus its category tab rows. A record with at least one failed ERROR rule is REJECTED.
- Rejected records are written to rejected_rows.csv with the failing rule IDs and are NOT part of the validated set.
- A WARNING never rejects a record. Warnings are reported in the results and in the summary.
- Cascade: a child whose parent (VAL-B-010) was rejected is rejected too (reason CASCADE).
- Duplicates keep the first occurrence; later occurrences are rejected (validate.keep_policy_for_duplicates).
- Clean records are written to output/validated/ (same file names and columns as the transformer output).
- The validated set is validated again. Any ERROR left in it is UNRESOLVED and blocks packaging.

## Layers

| Layer | Rules | Evaluated | Passed | Failed | ERROR fails | WARNING fails | Pass rate |
|---|---|---|---|---|---|---|---|
| format | 11 | 979 | 974 | 5 | 1 | 4 | 99.49% |
| business | 14 | 1246 | 1241 | 5 | 3 | 2 | 99.60% |
| completeness | 9 | 713 | 689 | 24 | 23 | 1 | 96.63% |
| uniqueness | 3 | 267 | 259 | 8 | 8 | 0 | 97.00% |

## Rules

| Rule | Layer | Severity | Tab | Evaluated | Passed | Failed | Status | Failing Excel rows |
|---|---|---|---|---|---|---|---|---|
| VAL-F-001 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-002 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-003 | format | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 86 |
| VAL-F-004 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-005 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-006 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-007 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-008 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-009 | format | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-F-010 | format | WARNING | EgpSystemItemsInterface | 89 | 85 | 4 | FAIL | 54, 55, 56, 57 |
| VAL-F-011 | format | ERROR | EgpItemCategoriesInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-001 | business | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 89 |
| VAL-B-002 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-003 | business | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 82 |
| VAL-B-004 | business | WARNING | EgpSystemItemsInterface | 89 | 87 | 2 | FAIL | 81, 82 |
| VAL-B-005 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-006 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-007 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-008 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-009 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-010 | business | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 97 |
| VAL-B-011 | business | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-012 | business | ERROR | EgpItemCategoriesInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-013 | business | ERROR | EgpItemCategoriesInterface | 89 | 89 | 0 | PASS |  |
| VAL-B-014 | business | ERROR | EgpItemCategoriesInterface | 89 | 89 | 0 | PASS |  |
| VAL-C-001 | completeness | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 74 |
| VAL-C-002 | completeness | ERROR | EgpSystemItemsInterface | 89 | 84 | 5 | FAIL | 49, 50, 51, 52, 53 |
| VAL-C-003 | completeness | ERROR | EgpSystemItemsInterface | 89 | 85 | 4 | FAIL | 62, 63, 64, 65 |
| VAL-C-004 | completeness | ERROR | EgpSystemItemsInterface | 89 | 84 | 5 | FAIL | 67, 68, 69, 70, 71 |
| VAL-C-005 | completeness | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 73 |
| VAL-C-006 | completeness | ERROR | EgpSystemItemsInterface | 89 | 88 | 1 | FAIL | 75 |
| VAL-C-007 | completeness | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-C-008 | completeness | ERROR | EgpItemCategoriesInterface | 89 | 83 | 6 | FAIL | 67, 68, 69, 70, 71, 74 |
| VAL-C-009 | completeness | WARNING | EgpSystemItemsInterface | 1 | 0 | 1 | FAIL |  |
| VAL-U-001 | uniqueness | ERROR | EgpSystemItemsInterface | 89 | 85 | 4 | FAIL | 45, 46, 47, 48 |
| VAL-U-002 | uniqueness | ERROR | EgpSystemItemsInterface | 89 | 89 | 0 | PASS |  |
| VAL-U-003 | uniqueness | ERROR | EgpItemCategoriesInterface | 89 | 85 | 4 | FAIL | 45, 46, 47, 48 |
| VAL-R-001 | reconciliation | ERROR | EgpSystemItemsInterface | 0 | 0 | 0 | DEFERRED_TO_RECONCILER |  |
| VAL-R-002 | reconciliation | ERROR | EgpSystemItemsInterface | 0 | 0 | 0 | DEFERRED_TO_RECONCILER |  |
| VAL-R-003 | reconciliation | ERROR | EgpItemCategoriesInterface | 0 | 0 | 0 | DEFERRED_TO_RECONCILER |  |

## Rejected rows

| Excel row | Record key | Reason | Rules |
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

## Validated set

Rows per file in `output/validated/`: EgpSystemItemsInterface 64, EgpItemCategoriesInterface 64; staging 64.
Re-validation of the validated set: 0 rejected records, 0 orphan rows, 0 dataset errors, 0 ERROR failures (all must be 0).

## Sign-off gate

**PKG-008 status: PENDING.** Business stakeholder sign-off on this validation report and the rejected rows is a MANUAL gate. It must be recorded before packaging (PKG-008). The packager also refuses to run while unresolved ERRORs exist (PKG-007).

## Output files


Rules marked DEFERRED_TO_RECONCILER (VAL-R-nnn) are evaluated in `reconciliation_report.json`.
