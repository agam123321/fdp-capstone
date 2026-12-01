# Practitioner HOW-TO Guide: Oracle Fusion Data Migration Engine

This guide provides step-by-step instructions for executing, validating, and adapting the Oracle Fusion Data Migration Skill for **GlobalTech Manufacturing** and extending it to other FBDI business objects (e.g., Suppliers, Customers, GL Accounts).

---

## Table of Contents
1. [End-to-End Execution Workflow](#1-end-to-end-execution-workflow)
2. [Stage 1: Extract & Profile](#2-stage-1-extract--profile)
3. [Stage 2: Contract Authoring & Linting](#3-stage-2-contract-authoring--linting)
4. [Stage 3: Data Transformation](#4-stage-3-data-transformation)
5. [Stage 4: Data Validation & Defect Quarantine](#5-stage-4-data-validation--defect-quarantine)
6. [Stage 5: Data Reconciliation](#6-stage-5-data-reconciliation)
7. [Stage 6: FBDI Packaging & Verification](#7-stage-6-fbdi-packaging--verification)
8. [Adapting the Engine to Other Business Objects](#8-adapting-the-engine-to-other-business-objects)

---

## 1. End-to-End Execution Workflow

The pipeline orchestrator ([`engine/run_pipeline.py`](../engine/run_pipeline.py)) executes all six migration stages in a unified sequence, halting immediately if any stage fails its acceptance gate.

### Standard Commands

```powershell
# Navigate to project root
cd fusion-data-migration-skill

# Run full pipeline in draft/dry-run mode (Sign-off gate PKG-008 = PENDING)
python engine/run_pipeline.py --allow-unsigned

# Run pipeline up to reconciliation (ideal for pre-packaging business review)
python engine/run_pipeline.py --until reconcile

# Run full pipeline with formal business sign-off recorded
python engine/run_pipeline.py --signoff-by "Sarah Jenkins, PIM Lead" --signoff-note "Approved for Cutover Wave 1"

# Run all test suites
python -m pytest -q
```

---

## 2. Stage 1: Extract & Profile

Extracts legacy source data from the source workbook and profiles the baseline data quality before any transformation occurs.

### Commands
```powershell
# Extract source rows from Excel to Source CSV
python engine/loader.py

# Profile source data quality and log baseline anomalies
python engine/source_profile.py
```

### Inputs & Outputs
- **Inputs:** [`samples/ebs_inventory_items.xlsx`](../samples/ebs_inventory_items.xlsx) (Sheet: `SOURCE_ITEMS`).
- **Outputs:**
  - `output/source_items.csv` (Raw 96 source records, UTF-8, CRLF).
  - `output/source_quality_profile.json` & `output/source_quality_profile.md` (Summary of duplicates, nulls, invalid codes).
  - `output/source_quality_issues.csv` (Detailed row-by-row issue log).

### Quality Gates
- Source CSV extracted successfully with identical record count (96 rows).
- Quality profile identifies exact duplicates, retired item classes, inactive statuses, and orphan child records.

---

## 3. Stage 2: Contract Authoring & Linting

Validates that the declarative migration contract ([`skills/inventory-item/SKILL.md`](../skills/inventory-item/SKILL.md)) complies with all mandatory schema rules and quality gates before running code.

### Commands
```powershell
# Lint default contract (skills/inventory-item/SKILL.md)
python engine/linter.py

# Lint specific gates or output JSON
python engine/linter.py --gates A,C,D,E,F,G,H,T --json

# Strict linting (treat warnings as errors)
python engine/linter.py --strict
```

### Quality Gates Checked
- **Gate A (Syntax/Schema):** Valid YAML blocks; required sections (`Object`, `Target`, `Mapping`, `Transform`, `Validate`, `Package`) present.
- **Gate B (Object Definition):** Name, profile, and scope documented.
- **Gate C (Target Structure):** All required and optional FBDI tabs represented.
- **Gate D (Mapping Completeness):** Every target column has a mapped source, constant, or transform rule.
- **Gate E (Transform Completeness):** All transform rules have `id`, `type`, `logic`, and `expected` examples.
- **Gate F (Validation Completeness):** Covers Format, Business, Completeness, and Uniqueness layers.
- **Gate G (Traceability):** Traceability table links requirements (`REQ-*`) to rules (`TR-*`, `VAL-*`, `PKG-*`) and test cases (`TC-*`).
- **Gate H (Packaging):** File naming, line endings, encoding, and delimiter conventions specified.
- **Gate T (TBD Hygiene):** Verifies all unconfirmed target structures are registered in `## TBD Register`.

### Exit Codes
- `0`: Pass (0 errors).
- `1`: Lint failure (or warnings under `--strict`).
- `2`: File not found or invalid arguments.

---

## 4. Stage 3: Data Transformation

Executes declarative transformations, standardizes dates, converts legacy codes via lookup sheets, collapses whitespace, evaluates conditional logic, and writes FBDI interface files.

### Commands
```powershell
python engine/transformer.py `
  --skill skills/inventory-item/SKILL.md `
  --workbook samples/ebs_inventory_items.xlsx `
  --output-dir output `
  --batch-id 1 `
  --run-id run-local `
  --as-of 2025-01-01
```

### Inputs & Outputs
- **Inputs:** `output/source_items.csv`, `samples/ebs_inventory_items.xlsx`, `skills/inventory-item/SKILL.md`.
- **Outputs:**
  - `output/EgpSystemItemsInterface.csv` (89 rows, 23 columns).
  - `output/EgpItemCategoriesInterface.csv` (89 rows, 6 columns).
  - `output/staging_items.csv` (89 rows with internal tracking fields `SOURCE_ROW_NUMBER` and `PARENT_ITEM_NUMBER`).
  - `output/excluded_items.csv` (7 rows removed by `EX-001` exact duplicates and `EX-002` inactive status).
  - `output/execution_log.jsonl` (743 line-by-line transformation events with before/after audit values).
  - `output/transform_summary.json` (Transformation metrics and rule statistics).

### Quality Gates
- Linter must pass with 0 errors before transformation begins.
- Excluded rows are partitioned prior to target CSV generation.

---

## 5. Stage 4: Data Validation & Defect Quarantine

Validates transformed FBDI output across four validation layers. Isolates non-compliant records into quarantine without halting the pipeline.

### Commands
```powershell
python engine/validator.py `
  --skill skills/inventory-item/SKILL.md `
  --output-dir output `
  --workbook samples/ebs_inventory_items.xlsx `
  --as-of 2025-01-01
```

### Validation Layers
1. **Layer 1: Format Validation (`VAL-F-*`):** Field lengths, numeric bounds, date formats, casing warnings.
2. **Layer 2: Business Rules (`VAL-B-*`):** Price/weight limits, start/end date logic, parent-child referential integrity, lookup validity.
3. **Layer 3: Completeness (`VAL-C-*`):** Mandatory field presence, unmapped code detection, 99% dataset completeness threshold.
4. **Layer 4: Uniqueness (`VAL-U-*`):** Composite business key (`ORGANIZATION_CODE + ITEM_NUMBER`), source reference uniqueness.

### Quarantine Policy
- Any record failing an `ERROR` rule is quarantined to `output/rejected_rows.csv` with full error diagnostics.
- Cascade rejection: Child items referencing a rejected parent item are also rejected (`REJECT_REASON: CASCADE`).
- Clean records are written to `output/validated/` (`EgpSystemItemsInterface.csv` and `EgpItemCategoriesInterface.csv`).
- The validated set is re-validated to guarantee **0 unresolved errors**.

---

## 6. Stage 5: Data Reconciliation

Verifies mathematical data integrity and partition balance across all migration stages.

### Commands
```powershell
python engine/reconciler.py `
  --skill skills/inventory-item/SKILL.md `
  --output-dir output
```

### Reconciliation Equation
The engine proves that every source record is strictly partitioned into one of three disjoint sets:
$$\text{Source Rows (96)} = \text{Accepted / Validated (64)} + \text{Rejected / Quarantined (25)} + \text{Excluded (7)}$$

### Reports Generated
- `output/reconciliation_report.json`
- `output/reconciliation_report.md`

---

## 7. Stage 6: FBDI Packaging & Verification

Packages the validated dataset into an Oracle-compliant zip archive with cryptographic checksums and metadata manifest.

### Commands
```powershell
# Packaging with formal business sign-off
python engine/packager.py `
  --skill skills/inventory-item/SKILL.md `
  --output-dir output `
  --package-dir output/package `
  --signoff-by "Jane Doe, Data Migration Lead" `
  --signoff-note "Approved for production migration"

# Packaging draft for testing / dry run
python engine/packager.py --allow-unsigned
```

### Package Validation Checks
- **PKG-001:** Zip archive opens and passes CRC integrity checks.
- **PKG-002:** All required files present (`EgpSystemItemsInterface.csv`, optional `EgpItemCategoriesInterface.csv`, `manifest.xml`).
- **PKG-003:** CSV column headers, order, and count match target specifications exactly.
- **PKG-004:** UTF-8 encoding without BOM, canonical CSV quoting, CRLF line endings.
- **PKG-005:** Row count integrity: packaged rows match validated count (64 rows).
- **PKG-006:** `manifest.xml` is well-formed XML with file-level SHA-256 hashes and row counts.
- **PKG-007:** Automated Precondition: Zero unresolved validation errors (`unresolved_errors == 0`).
- **PKG-008:** Manual Precondition: Stakeholder sign-off recorded.

---

## 8. Adapting the Engine to Other Business Objects

The engine is built around a generic architecture that easily scales to other Fusion objects such as **Suppliers**, **Customers**, or **General Ledger Accounts**.

### Step 1: Create New Skill Directory
Create `skills/<object-name>/SKILL.md` (e.g., `skills/supplier/SKILL.md` or `skills/customer/SKILL.md`).

### Step 2: Structure the SKILL.md Contract
Populate the new contract with the standard sections:
```yaml
## Object
object:
  name: Supplier Master
  fusion_object: Supplier Import (POZ_SUPPLIERS_INT)
  scope: Active EBS suppliers from AP_SUPPLIERS
  business_key: [VENDOR_NAME]

## Target
target:
  tabs:
    - id: TAB-1
      name: PozSuppliersInterface
      file_name: PozSuppliersInterface.csv
      required: true
      columns: [...]

## Mapping
mapping:
  rows:
    - {id: M-001, tab: PozSuppliersInterface, target: VENDOR_NAME, source: VENDOR_NAME, rules: [TR-001, TR-002]}

## Transform
transform:
  rules: [...]
  lookups: [...]

## Validate
validate:
  rules: [...]

## Package
package:
  zip:
    name_pattern: "SupplierImport_{RUN_ID}.zip"
```

### Step 3: Provide Sample Source Data & Lookups
Add `samples/<object-name>.xlsx` containing the source data sheet and corresponding mapping lookup tables.

### Step 4: Validate Contract with Linter
```powershell
python engine/linter.py skills/supplier/SKILL.md
```

### Step 5: Execute Migration Pipeline
```powershell
python engine/run_pipeline.py `
  --skill skills/supplier/SKILL.md `
  --workbook samples/supplier_data.xlsx `
  --output-dir output/supplier `
  --allow-unsigned
```

### Step 6: Implement Unit & Integration Tests
Add test modules under `tests/` following the existing pattern:
- `tests/transformation_tests/test_transform_supplier.py`
- `tests/validation_tests/test_validate_supplier.py`
- `tests/packaging_tests/test_package_supplier.py`
