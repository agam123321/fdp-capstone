# Oracle Fusion Data Migration Engine: Inventory Item Master

Automated, contract-driven data migration engine for migrating **Inventory Item Master** records from legacy **Oracle E-Business Suite (EBS R12)** to **Oracle Fusion Cloud Applications (SCM / PIM)** using Oracle's **File-Based Data Import (FBDI)** framework and an Agentic AI Skills architecture.

---

## 1. Business Context: GlobalTech Manufacturing

| Attribute | Profile |
|---|---|
| **Client** | **GlobalTech Manufacturing** (Fictitious Enterprise) |
| **Headquarters** | Chicago, IL, USA (Founded 1995) |
| **Scale** | $2.1B annual revenue, 8,500 employees, 15 manufacturing sites across 12 countries |
| **Product Lines** | Industrial Equipment, Automotive Components, Electronics, Medical Devices |
| **Legacy ERP** | Oracle E-Business Suite R12 (`MTL_SYSTEM_ITEMS_B`) + legacy SAP R/3 / spreadsheets |
| **Target Cloud** | Oracle Fusion Cloud Applications (Product Information Management / Inventory) |
| **Total Migration Scope** | **65,000+ master records** (Suppliers: 12,000+, Customers: 5,800+, GL Accounts: 2,400+, **Inventory Items: 45,000+ SKUs**) |
| **Target Milestone** | Q2 2027 regulatory deadline |

### Legacy Migration Pain Points
- **Manual Effort & Latency:** 3–6 months per functional module; 200+ IT hours spent per module on extraction and manual spreadsheet cleansing.
- **High Error Rates:** ~40% first-pass failure rate upon initial FBDI load into Oracle Fusion; ~35% of legacy records exhibit severe data quality defects (duplicates, invalid classifications, blank required fields, legacy UOM mismatches).
- **Audit & Compliance Risk:** Lack of automated row-level reconciliation and traceability between source extracts and packaged interface files; $2.8M budget overrun risk.

### Solution Mandate
Build an automated, deterministic, AI-driven data migration engine governed by a declarative migration contract ([`skills/inventory-item/SKILL.md`](skills/inventory-item/SKILL.md)). The pipeline normalizes source records, applies cross-table lookups, enforces multi-layer validations, isolates defects into quarantined audit tables, verifies mathematical row balance, and packages target-compliant FBDI zip archives with cryptographic manifests.

---

## 2. Architecture & Pipeline Overview

The pipeline executes as a six-stage, quality-gated workflow where each stage must satisfy formal acceptance criteria before downstream execution.

```mermaid
flowchart TD
    subgraph S1["Stage 1: Extract & Profile"]
        A["EBS Workbook\n(samples/ebs_inventory_items.xlsx)"] -->|"loader.py"| B["Source CSV (96 rows)\n(output/source_items.csv)"]
        B -->|"source_profile.py"| C["Quality Profile & Issues\n(output/source_quality_profile.md)"]
    end

    subgraph S2["Stage 2: Contract & Lint"]
        D["Migration Contract\n(skills/inventory-item/SKILL.md)"] -->|"linter.py"| E{"Quality Gates\nA, C-H, T"}
        E -->|PASS| F["Validated SKILL Contract"]
        E -->|FAIL| E1["Abort Pipeline"]
    end

    subgraph S3["Stage 3: Transformation"]
        B & F -->|"transformer.py"| G["Exclusions (7 rows)\n(output/excluded_items.csv)"]
        B & F -->|"transformer.py"| H["Transformed Tabs (89 rows)\nEgpSystemItemsInterface.csv\nEgpItemCategoriesInterface.csv"]
        H -->|"Audit Log"| I["Execution Log (743 entries)\n(output/execution_log.jsonl)"]
    end

    subgraph S4["Stage 4: Validation"]
        H -->|"validator.py\n(4 Layers: F, B, C, U)"| J{"Validation Engine"}
        J -->|Errors (25 records)| K["Quarantined Rejected Rows\n(output/rejected_rows.csv)"]
        J -->|Clean (64 records)| L["Validated Set\n(output/validated/*.csv)"]
        J --> M["Validation Report\n(output/validation_report.md)"]
    end

    subgraph S5["Stage 5: Reconciliation"]
        B & G & K & L -->|"reconciler.py"| N{"Balance Equation\n96 = 64 + 25 + 7"}
        N -->|BALANCED| O["Reconciliation Report\n(output/reconciliation_report.md)"]
        N -->|NOT BALANCED| O1["Abort Packaging"]
    end

    subgraph S6["Stage 6: FBDI Packaging"]
        L & O -->|"packager.py\n(Gates PKG-001..PKG-008)"| P["FBDI ZIP + manifest.xml\n(output/package/InventoryItemImport_*.zip)"]
        P --> Q["Package Report\n(output/package_report.md)"]
    end

    subgraph S7["Stage 7: Optional Upload"]
        P -.->|"Optional / Not Executed"| R["Oracle Fusion Cloud UCM\n& Scheduled Processes"]
    end
```

---

## 3. Project Structure

```
fusion-data-migration-skill/
├── engine/                          # Core Python migration engines
│   ├── loader.py                    # Stage 1: Extracts Excel sheets to Source CSV & loads lookups
│   ├── source_profile.py            # Stage 1: Generates source quality baseline and issue logs
│   ├── skill_parser.py              # Shared parser for SKILL.md (YAML blocks & Markdown tables)
│   ├── linter.py                    # Stage 2: Lints SKILL.md contract against quality gates A-H, T
│   ├── transformer.py               # Stage 3: Executes declarative transformations & exclusions
│   ├── validator.py                 # Stage 4: 4-layer validation & defect quarantine
│   ├── reconciler.py                # Stage 5: Mathematical row balance & partition verification
│   ├── packager.py                  # Stage 6: Integrity checking, manifest generation & ZIP packaging
│   └── run_pipeline.py              # End-to-end pipeline orchestrator CLI
├── skills/
│   └── inventory-item/
│       └── SKILL.md                 # Migration contract (Object, Target, Mapping, Rules, Package, TBDs)
├── samples/
│   ├── ebs_inventory_items.xlsx     # Realistic EBS extract with 44 injected data quality defects
│   └── generate_sample.py           # Deterministic generator for sample workbook and test cases
├── tests/
│   ├── conftest.py                  # Pytest fixtures and shared configuration
│   ├── test_loader_profile.py       # Stage 1 test suite (17 tests)
│   ├── skill_tests/
│   │   └── test_linter.py           # Stage 2 test suite for gates A-H & T (83 tests)
│   ├── transformation_tests/
│   │   └── test_transform_inventory.py # Stage 3 test suite for rules TR-001..TR-014 (97 tests)
│   ├── validation_tests/
│   │   ├── conftest.py              # Isolated pipeline execution fixture for validation
│   │   ├── vhelpers.py              # In-memory dataset test helpers
│   │   ├── test_validate_inventory.py  # Stage 4 validation test suite (159 tests)
│   │   └── test_reconcile_inventory.py # Stage 5 reconciliation test suite (19 tests)
│   └── packaging_tests/
│       ├── conftest.py              # Packaging fixtures
│       ├── test_package_inventory.py   # Stage 6 packaging & verification tests (78 tests)
│       └── test_run_pipeline.py     # Pipeline runner integration tests (19 tests)
├── docs/
│   ├── HOW-TO.md                    # Repeatable practitioner guide & object extension playbook
│   ├── data-mapping-spec.md         # Comprehensive field mapping & transformation catalog
│   ├── checklist-evidence.md        # Gates A-H evidence & test category matrix
│   ├── optional-fusion-upload.md    # Fusion Cloud upload workflow (clearly marked optional)
│   └── evidence/                    # Copied run reports, summary JSONs, manifest and sample CSVs
├── output/                          # Pipeline runtime artifacts (generated during execution)
├── requirements.txt                 # Project dependencies (openpyxl, pyyaml, pytest)
├── .gitignore                       # Git ignore configuration
└── README.md                        # Project documentation overview
```

---

## 4. Setup & Environment

### Prerequisites
- **Python 3.10+** (Tested on Python 3.10, 3.11, 3.12, 3.14)
- **Git**
- Terminal: PowerShell / Bash / Zsh

### Installation
```powershell
# Navigate to project directory
cd fusion-data-migration-skill

# (Optional) Create and activate virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1   # Windows PowerShell
# source .venv/bin/activate  # Linux / macOS

# Install required dependencies
pip install -r requirements.txt
```

---

## 5. Quick Start & Execution

### 1. Run Complete End-to-End Pipeline
```powershell
# Full run with dry-run/draft packaging (sign-off status: PENDING)
python engine/run_pipeline.py --allow-unsigned

# Full run with formal business sign-off recorded
python engine/run_pipeline.py --signoff-by "Jane Doe, Lead Data Architect" --signoff-note "Approved for Sprint 4 dry run"
```

### 2. Run Pipeline Stages Selectively
```powershell
# Run extraction and profiling only
python engine/loader.py
python engine/source_profile.py

# Lint migration contract
python engine/linter.py

# Run transformations up to reconciliation (stop before packaging)
python engine/run_pipeline.py --until reconcile

# Run packaging after reviewing validation & reconciliation reports
python engine/packager.py --allow-unsigned
```

### 3. Run Automated Test Suite
```powershell
# Execute all 472 unit and integration tests across all stages
python -m pytest -q
```

---

## 6. Actual Pipeline Execution Results

The pipeline was executed against the controlled EBS extract (`ebs_inventory_items.xlsx`) containing 96 source records and 44 deliberately injected quality defects.

| Metric | Result | Description |
|---|---|---|
| **Source Rows** | **96** | Legacy EBS records extracted from `MTL_SYSTEM_ITEMS_B` |
| **Excluded Rows** | **7** | Filtered by pre-transform business exclusions (`EX-001`: 2 exact dupes, `EX-002`: 5 inactive) |
| **Transformed Rows** | **89** | Records transformed into target FBDI tabular representations |
| **Rejected Records** | **25** | Quarantined due to failed ERROR validation rules (written to `rejected_rows.csv`) |
| **Accepted Records** | **64** | Fully compliant target records written to `output/validated/` |
| **Packaged Rows** | **64** | 64 items in `EgpSystemItemsInterface.csv` + 64 rows in `EgpItemCategoriesInterface.csv` |
| **Record Pass Rate** | **71.91%** | 64 accepted / 89 transformed records |
| **Rule Pass Rate** | **98.72%** | 3,163 passed / 3,204 record-level rule evaluations (41 failures) |
| **Completeness** | **100.00%** | 100.00% of mandatory fields populated on validated set (exceeds 99.0% target) |
| **Reconciliation Equation** | **BALANCED** | **`96 Source = 64 Packaged + 25 Rejected + 7 Excluded`** (100% accounting) |
| **Unresolved Errors** | **0** | Zero unresolved validation errors in packaged dataset |
| **Automated Tests** | **472 Passed** | 100% test pass rate across loader, linter, transformer, validator, reconciler, packager |

---

## 7. Assumptions, Known Limitations & TBDs

1. **Declarative TBDs (19 Open Items):** All Oracle Fusion FBDI interface table column definitions, exact column order, maximum field lengths, and target lookup codes are derived from best-practice FBDI specifications and flagged as `TBD-001` through `TBD-019` in [`skills/inventory-item/SKILL.md`](skills/inventory-item/SKILL.md). The contract status is maintained as `draft` until verified against a live Oracle Cloud 24x/25x template.
2. **Controlled Sample Dataset:** The pipeline operates on a representative sample of 96 records spanning all product types, boundary conditions, casing anomalies, and error categories. Production scaling for GlobalTech's 45,000+ items utilizes the identical contract without engine modifications.
3. **Manual Sign-Off Gate (PKG-008):** In local development and automated testing runs, packaging runs with `--allow-unsigned`, marking sign-off status as `PENDING` in `manifest.xml`. Production release builds require explicit execution with `--signoff-by`.
4. **Optional Fusion Cloud Upload:** The upload step to Oracle Fusion Cloud UCM via SOAP/REST or the `Load Interface File for Import` scheduled process is optional and documented in [`docs/optional-fusion-upload.md`](docs/optional-fusion-upload.md). No actual upload was executed in this offline environment, and no artificial Process IDs or fake screenshots were fabricated.
