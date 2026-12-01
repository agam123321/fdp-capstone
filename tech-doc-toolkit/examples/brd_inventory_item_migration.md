# Business Requirements Document: Inventory Item Migration

| Attribute | Value |
|---|---|
| Project | GlobalTech Manufacturing: Oracle EBS R12 to Oracle Fusion Cloud |
| RICE object | Conversion: Inventory Items (item master) |
| Document status | Sample input for the documentation capstone (synthetic, not a client document) |
| Business owner | TBD |
| Approver | TBD |

## 1. Purpose

This BRD states the business need for migrating the Inventory Item master from Oracle E-Business Suite R12 to Oracle Fusion Cloud Applications with the File-Based Data Import (FBDI) framework. It is the most authoritative input for the Functional Specification Document (FSD).

## 2. Business Context

GlobalTech Manufacturing is a fictitious manufacturer founded in 1995 and headquartered in Chicago, USA. It reports $2.1B revenue, 8,500 employees and 15 manufacturing sites across 12 countries. Product lines are Industrial Equipment, Automotive Components, Electronics and Medical Devices.

The legacy ERP is Oracle EBS R12. The target is Oracle Fusion Cloud Applications. The programme has a fixed regulatory deadline of Q2 2027.

Current migration pain points (enterprise-wide, not specific to items):

- Manual migration takes 3 to 6 months per module and 200+ IT hours per module for extraction.
- About 40% of records fail on the first load attempt and 35% of records have data quality issues.
- There is no automated reconciliation, which creates an audit compliance risk.
- There is no rollback plan and the cutover downtime is 72 hours.
- Budget overrun risk is $2.8M.

## 3. Objectives

- BO-1: Reach 95%+ data quality for the migrated items.
- BO-2: Reduce migration effort by 60% compared with the manual approach.
- BO-3: Reach 90% first-pass success on load.
- BO-4: Provide an automated audit trail with row-level reconciliation.
- BO-5: Build a reusable framework for the other migration objects.

## 4. Scope

### 4.1 In scope

- Inventory item master data from the EBS table MTL_SYSTEM_ITEMS_B (24 extracted columns).
- Volume: 45,000+ inventory SKUs across the legacy organizations.
- Transformation to the Fusion item import structures: the main item tab and an optional item category tab. Exact Fusion tab names and columns are TBD until confirmed against Oracle's published FBDI template [migration TBD-001, TBD-003].
- Validation, reconciliation and packaging of the FBDI ZIP.

### 4.2 Out of scope

- Suppliers, Customers and GL Accounts. They are separate migration objects.
- Execution of the Fusion upload. It is optional and is documented only.

## 5. Business Requirements

| ID | Requirement | Migration contract ref |
|---|---|---|
| BR-001 | Item identity (organization + item number) is normalized and unique. | REQ-001, REQ-011 |
| BR-002 | Item descriptions are mandatory, whitespace-normalized and within the length limit. | REQ-002 |
| BR-003 | Unit of measure, item class, status, organization and item type are converted to Fusion values. Unknown or blank values are not loaded. | REQ-003 to REQ-007 |
| BR-004 | Dates are normalized and the end date is not before the start date. | REQ-008 |
| BR-005 | List price and unit weight are numeric, non-negative and within bounds. | REQ-009 |
| BR-006 | Item flags are defaulted when blank and restricted to Y or N. | REQ-010 |
| BR-007 | A child item references a parent that exists in the load for the same organization. | REQ-012 |
| BR-008 | Every target row carries a unique source-system reference. | REQ-013 |
| BR-009 | Row counts reconcile: source rows = accepted + rejected + excluded. | REQ-014 |
| BR-010 | The package is built only when no ERROR validation is unresolved and a stakeholder has signed off. | REQ-015 |
| BR-011 | Each item has one category assignment. | REQ-016 |

## 6. Business Rules

- BRU-1: Exact duplicate source rows are excluded (first row kept).
- BRU-2: Rows that share the same organization and item number but differ in content are rejected, not merged.
- BRU-3: The same item number in different organizations is valid (multi-organization).
- BRU-4: Inactive and Obsolete items are out of scope and are excluded from the load.
- BRU-5: Items that use a retired item class (OBS-CLASS in the sample) are not loaded.
- BRU-6: Rejected rows are quarantined with the failing rule, not repaired automatically.
- BRU-7: Stakeholder sign-off is required before packaging.

## 7. Source and Reference Data

- Source object: Oracle EBS R12 MTL_SYSTEM_ITEMS_B.
- Reference mappings: unit of measure, item class, item status, organization codes and item type.
- Sample organizations in the controlled extract are MST (master), IO1, IO2 and IO3. The production organization list for the 15 sites is TBD.
- Fusion-side code values used in the sample mappings are placeholders until confirmed (TBD).

## 8. Key Facts

- FACT go_live_deadline = Q2 2027
- FACT inventory_item_volume = 45,000+
- FACT inactive_items_in_scope = No
- FACT item_number_max_length = 40
- FACT description_max_length = 240
- FACT approval_limit_usd = TBD
- FACT first_pass_success_target_pct = 90
- FACT completeness_target_pct = 99
- FACT source_system = Oracle EBS R12
- FACT target_system = Oracle Fusion Cloud

## 9. Assumptions and Constraints

- The Q2 2027 regulatory deadline is fixed.
- Sample data is used for the capstone. The production run uses the same rules.
- Rollback approach: TBD.

## 10. Open Items

- GAP: Item revisions, bills of material, costing and on-hand balances are not mentioned in any source, so their scope is not confirmed.
- OPEN QUESTION: Who is the business owner who signs off the item load?
- OPEN QUESTION: Which of the 15 sites and organizations are loaded in the first wave?
