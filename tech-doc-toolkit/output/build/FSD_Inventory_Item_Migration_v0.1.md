# FSD: Inventory Item Migration

**Functional Specification Document**

| Attribute | Value |
|---|---|
| Document type | Functional Specification Document |
| Object | Inventory Item Migration |
| Programme | GlobalTech Manufacturing: Oracle EBS R12 to Oracle Fusion Cloud |
| Version | 0.1 |
| Status | draft |
| Date | TBD-001 |
| Authors | TBD-002 |
| Sign-off | PENDING (required: yes) |
| Approver | TBD-003 |
| Open items | 40 open TBDs, 4 unresolved conflicts |
| Requirements bundle | output/requirements_bundle.md, generated 2026-11-30 14:38:26Z |

> **DRAFT: this document is not final. Stakeholder sign-off is required before it is final (sign-off status: PENDING).**

Values written as TBD-nnn are not known yet. Each one is listed in the TBD register (section 14.1).

**Contents**

- [1 Document Control](#1-document-control)
  - [1.1 Revision History](#11-revision-history)
  - [1.2 Approvals and Sign-off](#12-approvals-and-sign-off)
- [2 Introduction](#2-introduction)
  - [2.1 Purpose](#21-purpose)
  - [2.2 Scope](#22-scope)
  - [2.3 Assumptions and Constraints](#23-assumptions-and-constraints)
  - [2.4 References](#24-references)
- [3 Business Context](#3-business-context)
  - [3.1 Business Overview](#31-business-overview)
  - [3.2 Current State (As-Is)](#32-current-state-as-is)
  - [3.3 Future State (To-Be)](#33-future-state-to-be)
- [4 Solution Overview](#4-solution-overview)
  - [4.1 Process Flow](#41-process-flow)
  - [4.2 Actors and Roles](#42-actors-and-roles)
- [5 Functional Requirements](#5-functional-requirements)
- [6 Business Rules](#6-business-rules)
- [7 Data Requirements](#7-data-requirements)
  - [7.1 Source Data](#71-source-data)
  - [7.2 Target Data](#72-target-data)
  - [7.3 Field Mapping](#73-field-mapping)
  - [7.4 Transformation Rules](#74-transformation-rules)
  - [7.5 Reference Data and Lookups](#75-reference-data-and-lookups)
- [8 Validation and Reconciliation](#8-validation-and-reconciliation)
  - [8.1 Validation Rules](#81-validation-rules)
  - [8.2 Reconciliation](#82-reconciliation)
  - [8.3 Error Handling and Rejected Records](#83-error-handling-and-rejected-records)
- [9 Interfaces and Integration](#9-interfaces-and-integration)
- [10 Non-Functional Requirements](#10-non-functional-requirements)
- [11 Security and Access](#11-security-and-access)
- [12 Cutover and Rollback](#12-cutover-and-rollback)
- [13 Testing and Acceptance](#13-testing-and-acceptance)
- [14 Open Items, Risks and Conflicts](#14-open-items-risks-and-conflicts)
  - [14.1 TBD Register](#141-tbd-register)
  - [14.2 Source Conflicts](#142-source-conflicts)
  - [14.3 Risks and Issues](#143-risks-and-issues)
- [15 Traceability Matrix](#15-traceability-matrix)
- [16 Appendix](#16-appendix)
  - [16.1 Glossary](#161-glossary)
  - [16.2 Source Register](#162-source-register)

**List of tables**

- Table 1 (T-01): Document metadata
- Table 2: Revision history
- Table 3 (T-02): Approvers and sign-off status
- Table 4 (T-03): Scope points that are open or in conflict
- Table 5 (T-04): Assumptions and constraints
- Table 6: Source register
- Table 7 (T-05): Actors and roles
- Table 8 (T-06): Functional requirements
- Table 9 (T-07): Business rules
- Table 10 (T-08): Source data
- Table 11 (T-09): Target data structures
- Table 12 (T-10): Field mapping
- Table 13 (T-11): Transformation rules
- Table 14 (T-12): Reference data and lookups
- Table 15 (T-13): Quality targets
- Table 16 (T-14): Validation rules
- Table 17 (T-15): Reconciliation checks
- Table 18 (T-16): Interface inventory
- Table 19 (T-17): Non-functional requirements
- Table 20 (T-18): Security and access
- Table 21 (T-19): Test scenarios and acceptance criteria
- Table 22: TBD register
- Table 23: Conflict register
- Table 24 (T-20): Risks and issues
- Table 25: Requirement traceability matrix
- Table 26: Glossary
- Table 27: Source register

**List of figures**

- Figure 1 (DG-01): System context diagram
- Figure 2 (DG-02): End-to-end process flow
- Figure 3 (DG-03): Source to target data model
- Figure 4 (DG-04): Data flow from EBS to Fusion
- Figure 5 (DG-05): Record status lifecycle
- Figure 6 (DG-06): Load sequence diagram

## 1 Document Control

This document specifies the migration of the Inventory Item master (RICE type Conversion) from Oracle EBS R12 to Oracle Fusion Cloud [S1, S2]. It is written only from the five requirement sources S1 to S5; every unknown carries a registered marker (TBD-001 to TBD-040) and every source disagreement is listed in the conflict register.

**Table 1 (T-01): Document metadata**

| Attribute | Value | Source |
|---|---|---|
| Title | FSD: Inventory Item Migration | [S1] |
| RICE object | Conversion: Inventory Items (item master) | [S1, S2] |
| Programme | GlobalTech Manufacturing: Oracle EBS R12 to Oracle Fusion Cloud | [S1] |
| Version | 0.1 | This document |
| Status | draft | This document |
| Date | TBD-001 | This document |
| Authors | TBD-002 | This document |
| Requirements bundle | output/requirements_bundle.md, generated 2026-11-30 14:38:26Z | This document |
| Sign-off status | PENDING | This document |

> **Note.** The business input describes GlobalTech Manufacturing as a fictitious manufacturer and marks the BRD as a synthetic sample input, not a client document [S1].

### 1.1 Revision History

**Table 2: Revision history**

| Version | Date | Author | Summary |
|---|---|---|---|
| 0.1 | TBD-001 | TBD-002 | First draft authored from the requirements bundle (S1 to S5): all sections written, 4 conflicts and 10 gaps carried as registered markers |

### 1.2 Approvals and Sign-off

Business stakeholder sign-off is required before the item load is packaged [S1:BRU-7] and before this document is final. The sign-off status is PENDING; no approval, approver name or date is recorded.

**Table 3 (T-02): Approvers and sign-off status**

| Role | Name | Status | Source |
|---|---|---|---|
| Business owner (sign-off of the item load) | TBD-017 | PENDING | [S1, S2:US-008] [G-03] [G-09] [Q-01] |
| Approver of the validation and reconciliation reports | TBD-025 | PENDING | [S5] [Q-07] |
| Business owner named for sign-off in the user stories | TBD-011 | PENDING | [S2:US-008] [G-03] |
| Approver of this document | TBD-003 | PENDING | [S1] |
| Steering committee (change requests above the approval limit) | TBD-037 | PENDING | [S4:D-1] [C-04] |

> **Warning.** The business owner is not named in any source: TBD-017, TBD-019. Sign-off must not be recorded until a named person approves.

## 2 Introduction

This FSD covers the migration of the Inventory Item master from Oracle E-Business Suite R12 to Oracle Fusion Cloud Applications with the File-Based Data Import (FBDI) framework [S1]. The purpose, scope, assumptions and references are given in the sections below; the requirements, rules, data, validation and cutover topics follow.

### 2.1 Purpose

The BRD states the business need for migrating the Inventory Item master from Oracle E-Business Suite R12 to Oracle Fusion Cloud Applications with FBDI [S1]. The RICE type of the object is Conversion [S2]. This FSD turns the requirements in S1 to S5 into functional requirements, business rules, data requirements and validation rules for that migration [S1, S2, S3, S4, S5].

- BO-1: Reach 95%+ data quality for the migrated items [S1:BO-1].
- BO-2: Reduce migration effort by 60% compared with the manual approach [S1:BO-2]; the NFR sheet carries the same target [S3:NFR-006].
- BO-3: Reach 90% first-pass success on load [S1:BO-3].
- BO-4: Provide an automated audit trail with row-level reconciliation [S1:BO-4].
- BO-5: Build a reusable framework for the other migration objects [S1:BO-5].

### 2.2 Scope

The scope below is taken from the BRD [S1]. Scope points that the sources leave open or contradict are shown in T-03.

- In scope: inventory item master data from the EBS table MTL_SYSTEM_ITEMS_B, 24 extracted columns [S1].
- In scope: volume of 45,000+ inventory SKUs across the legacy organizations [S1, S4]; one source states 65,000+, see [C-01].
- In scope: transformation to the Fusion item import structures, a main item tab and an optional item category tab; exact tab names and columns are TBD-027 [S1].
- In scope: validation, reconciliation and packaging of the FBDI ZIP [S1].
- Out of scope: Suppliers, Customers and GL Accounts, which are separate migration objects [S1].
- Out of scope: execution of the Fusion upload, which is optional and documented only [S1].

**Table 4 (T-03): Scope points that are open or in conflict**

| Topic | Status | Reference | Source |
|---|---|---|---|
| Inactive and Obsolete items | Sources disagree: excluded in S1, migrate as Inactive in S4 | [C-02] TBD-006 | [S1:BRU-4, S4] |
| Item volume | 45,000+ in S1 and S4, 65,000+ in S2 | [C-01] TBD-005 | [S1, S2, S4] |
| Item revisions, bills of material, costing and on-hand balances | Scope not confirmed | [G-01] TBD-009 | [S1] |
| First-wave organizations | Not stated | [G-10] [Q-02] TBD-018, TBD-020 | [S1] |
| Items shared by several sites | Load once to the master organization or once per organization is open | [Q-08] TBD-026 | [S5] |
| Production organization list for the 15 sites | Not stated; the sample organizations are MST, IO1, IO2 and IO3 | TBD-029 | [S1] |

### 2.3 Assumptions and Constraints

**Table 5 (T-04): Assumptions and constraints**

| ID | Statement | Source |
|---|---|---|
| AC-01 | The go-live deadline is Q2 2027 and it is a fixed regulatory deadline. | [S1, S2, S4, S5] |
| AC-02 | Sample data is used for the capstone; the production run uses the same rules. | [S1] |
| AC-03 | The maximum item number length is 40. | [S1] |
| AC-04 | The maximum description length is 240 in S1 and S3 and 255 in S5; the value is not decided, see [C-03] TBD-007. | [S1, S3, S5] |
| AC-05 | The first-pass success target is 90% and the completeness target is 99%. | [S1, S2, S3] |
| AC-06 | The source system is Oracle EBS R12 and the target system is Oracle Fusion Cloud. | [S1] |
| AC-07 | The Fusion tab names and columns are not confirmed against Oracle's published FBDI template: TBD-027. | [S1] |
| AC-08 | The Fusion-side code values used in the sample mappings are placeholders until confirmed: TBD-028. | [S1, S2:US-003] |
| AC-09 | The rollback approach is not defined: TBD-016. | [S1, S2] |

### 2.4 References

**Table 6: Source register**

| Tag | File | Role | Authority |
|---|---|---|---|
| S1 | brd_inventory_item_migration.md | Business Requirements Document | authoritative |
| S2 | user_stories_rice_requirements.xlsx | User stories and RICE requirements | high |
| S3 | nfr_sheet.xlsx | Non-functional requirements sheet | high |
| S4 | meeting_notes_item_workshop.md | Workshop meeting notes | medium |
| S5 | email_item_description_and_approval.eml | E-mail from the business owner | medium |

## 3 Business Context

The business situation is summarised from the BRD [S1]: a manufacturer with 15 sites that must migrate from Oracle EBS R12 to Oracle Fusion Cloud before a fixed regulatory deadline.

### 3.1 Business Overview

GlobalTech Manufacturing is a fictitious manufacturer founded in 1995 and headquartered in Chicago, USA. It reports $2.1B revenue, 8,500 employees and 15 manufacturing sites across 12 countries [S1].

The product lines are Industrial Equipment, Automotive Components, Electronics and Medical Devices [S1]. The legacy ERP is Oracle EBS R12 and the target is Oracle Fusion Cloud Applications; the programme has a fixed regulatory deadline of Q2 2027 [S1, S2, S4, S5].

The business need is an item master in Fusion that meets the objectives BO-1 to BO-5 in the purpose section [S1].

### 3.2 Current State (As-Is)

The legacy ERP is Oracle EBS R12 [S1]. The pain points below are enterprise-wide and not specific to items [S1].

- Manual migration takes 3 to 6 months per module and 200+ IT hours per module for extraction [S1].
- About 40% of records fail on the first load attempt and 35% of records have data quality issues [S1]; the NFR sheet repeats the 40% first-load failure rate [S3:NFR-003].
- There is no automated reconciliation, which creates an audit compliance risk [S1].
- There is no rollback plan and the cutover downtime is 72 hours [S1, S3:NFR-008].
- The budget overrun risk is $2.8M [S1].

### 3.3 Future State (To-Be)

Items are migrated from Oracle EBS R12 to Oracle Fusion Cloud with the FBDI framework, through extraction, validation, reconciliation and packaging of an FBDI ZIP, with an automated audit trail and a reusable framework [S1]. DG-01 shows the context. The upload into Fusion is optional and documented only [S1]; the load method is TBD-038.

![Figure 1 (DG-01): System context diagram](diagrams/DG-01.png)

*Figure 1 (DG-01): Context of the item migration. EBS R12 supplies the item master, the migration produces an FBDI ZIP for Fusion, and the business owner, auditor and steering committee interact with it [S1, S2, S4]*

## 4 Solution Overview

The solution extracts the item master from EBS R12, normalizes and converts it, validates and reconciles the result, and packages it as an FBDI ZIP after stakeholder sign-off [S1, S2]. The steps are listed in the process flow and drawn in DG-02.

### 4.1 Process Flow

1. Extract the item master from Oracle EBS R12 to a source file with the 24 MTL_SYSTEM_ITEMS_B columns [S2:US-001].
2. Produce a source quality profile so that quality issues are profiled before load [S2:US-001].
3. Normalize the item identity: trim and upper-case the item number so that duplicates are found reliably [S2:US-002].
4. Exclude exact duplicate rows (first row kept) and reject rows with the same organization and item number but different content [S1:BRU-1, S1:BRU-2, S2:US-005].
5. Convert unit of measure, item class, status, organization and item type to Fusion values; unknown, blank or retired codes are not loaded and are reported [S2:US-003, S1:BR-003].
6. Apply the inactive-item policy by rule; the policy is unresolved [C-02] [S2:US-004].
7. Validate the result; rejected rows are quarantined with the failing rule [S1:BRU-6].
8. Reconcile row counts: source rows = accepted + rejected + excluded [S1:BR-009].
9. Send the validation and reconciliation reports to the stakeholders [S4]; the approver is TBD-025.
10. Package the FBDI ZIP only when no ERROR is unresolved and the stakeholder has signed off [S1:BR-010, S2:US-008].
11. Load into Oracle Fusion Cloud is optional and documented only; the method is TBD-038 [S1].

> **Note.** The step order follows the order of the user stories US-001 to US-008 and the workshop notes [S2, S4]; no source states a single authoritative order of the exclusion and conversion steps.

![Figure 2 (DG-02): End-to-end process flow](diagrams/DG-02.png)

*Figure 2 (DG-02): Process flow from extraction to packaging with the validation and sign-off gates; the inactive-item policy is shown in the list above because it is unresolved [C-02] [S1, S2]*

### 4.2 Actors and Roles

The roles below are named in the user stories and the workshop notes [S2, S4]. The names of the people are TBD-037; the business owner is TBD-017.

**Table 7 (T-05): Actors and roles**

| Role | Responsibility | Name | Source |
|---|---|---|---|
| Data migration lead | Wants the item master extracted to a source file and profiled | TBD-037 | [S2:US-001, S4] |
| Data steward | Wants item numbers normalized and duplicates excluded or rejected | TBD-037 | [S2:US-002, S2:US-005] |
| Fusion functional consultant | Wants reference codes converted and child items checked against parents | TBD-037 | [S2:US-003, S2:US-006, S4] |
| Business owner (Supply Chain) | Decides the inactive-item policy and signs off before packaging | TBD-017 | [S2:US-004, S2:US-008, S5] |
| Auditor | Wants source rows reconciled to accepted, rejected and excluded rows | TBD-037 | [S2:US-007] |
| Product data manager | Wants every item assigned one category | TBD-037 | [S2:US-009] |
| Steering committee | Approves change requests above the approval limit | TBD-037 | [S4:D-1] |

## 5 Functional Requirements

**Table 8 (T-06): Functional requirements**

| ID | Requirement | Priority | Source | Source ref |
|---|---|---|---|---|
| FR-001 | The system shall extract the item master from Oracle EBS R12 to a source file that holds the 24 MTL_SYSTEM_ITEMS_B columns and shall produce a source quality profile.<br>Note: Volume is 45,000+ in S1 and S4 and 65,000+ in S2 [C-01]. | Must | S1, S2 | US-001 |
| FR-002 | The system shall make the item identity (organization plus item number) normalized, with the item number trimmed and upper-cased, of length 1 to 40, and unique.<br>Note: The same item number in different organizations is valid [S1:BRU-3]. | Must | S1, S2 | BR-001, US-002 |
| FR-003 | The system shall require an item description that is whitespace-normalized and within the length limit.<br>Note: The length limit is 240 or 255 [C-03]. | TBD-036 | S1 | BR-002 |
| FR-004 | The system shall convert unit of measure, item class, status, organization and item type to Fusion values, shall not load unknown, blank or retired codes and shall report them.<br>Note: Fusion-side values are placeholders: TBD-028. | Must | S1, S2 | BR-003, US-003 |
| FR-005 | The system shall normalize dates and shall ensure that the end date is not before the start date.<br>Note: Target date format: TBD-033. | TBD-036 | S1 | BR-004 |
| FR-006 | The system shall ensure that list price and unit weight are numeric, non-negative and within bounds.<br>Note: Bounds: TBD-035. | TBD-036 | S1 | BR-005 |
| FR-007 | The system shall default blank item flags and shall restrict item flags to Y or N.<br>Note: Default value: TBD-034. | TBD-036 | S1 | BR-006 |
| FR-008 | The system shall handle inactive items according to the agreed policy by rule and shall count excluded rows in the reconciliation.<br>Note: The policy is unresolved [C-02]. | Must | S1, S2, S4 | US-004, BRU-4 |
| FR-009 | The system shall exclude exact duplicates, shall reject rows with the same organization and item number but different content, and shall keep the same item in different organizations as valid.<br>Note: Keep the first row of an exact duplicate [S1:BRU-1]. | Must | S1, S2 | US-005, BRU-1, BRU-2, BRU-3 |
| FR-010 | The system shall ensure that each child item references a parent that exists in the load for the same organization and shall reject orphan children with the failing rule.<br>Note: Parent-before-child load order: TBD-030. | Should | S1, S2, S4 | BR-007, US-006 |
| FR-011 | The system shall give every target row a unique source-system reference.<br>Note: Derivation: TBD-031. | TBD-036 | S1 | BR-008 |
| FR-012 | The system shall reconcile every run so that source rows equal accepted plus rejected plus excluded rows.<br>Note: The same rule is stated in S1, S2 and S3. | Must | S1, S2, S3 | BR-009, US-007, NFR-004 |
| FR-013 | The system shall build the FBDI package only when no ERROR validation is unresolved and a stakeholder has signed off.<br>Note: Sign-off owner: TBD-011, TBD-019. | Must | S1, S2, S4 | BR-010, US-008, BRU-7 |
| FR-014 | The system shall assign every item one category; the category set follows the item class unless the business decides otherwise.<br>Note: Category structure is open: TBD-023 [Q-05]; acceptance criteria are not agreed: TBD-010 [G-02]. | Should | S1, S2 | BR-011, US-009 |
| FR-015 | The system shall quarantine rejected rows with the failing rule, shall not repair them automatically and shall return them to the business as a correction list.<br>Note: Owner for correction at source: TBD-014. | TBD-036 | S1, S4 | BRU-6 |

## 6 Business Rules

**Table 9 (T-07): Business rules**

| ID | Rule | Rationale | Source | Source ref |
|---|---|---|---|---|
| BRL-001 | Exact duplicate source rows are excluded and the first row is kept. | Stated in the BRD; the workshop notes also say exact duplicates are dropped [S1, S4]. | S1, S4 | BRU-1 |
| BRL-002 | Rows that share the same organization and item number but differ in content are rejected, not merged. | Same-key rows with different content go to the quarantine list for the business to correct at source [S1, S4]. | S1, S4 | BRU-2 |
| BRL-003 | The same item number in different organizations is valid (multi-organization). | Stated in the BRD and repeated in the user story acceptance criteria [S1, S2]. | S1, S2 | BRU-3, US-005 |
| BRL-004 | Inactive and Obsolete items are out of scope and excluded from the load (S1); the workshop asks to migrate them as Inactive (S4). | The sources disagree and the conflict is unresolved [C-02]; the decision is TBD-006. | S1, S2, S4 | BRU-4, US-004 |
| BRL-005 | Items that use a retired item class (OBS-CLASS in the sample) are not loaded. | Stated in the BRD [S1]. | S1 | BRU-5 |
| BRL-006 | Rejected rows are quarantined with the failing rule and are not repaired automatically. | Rejected rows are returned to the business as a correction list [S1, S4:D-2]. | S1, S4 | BRU-6 |
| BRL-007 | Stakeholder sign-off is required before packaging. | Stated in the BRD and decided in the workshop (D-3); the approver is TBD-025 [S1, S4:D-3]. | S1, S2, S4 | BRU-7, US-008 |
| BRL-008 | The maximum item number length is 40. | Stated as a key fact in the BRD [S1]; the user story requires length 1 to 40 [S2:US-002]. | S1, S2 | US-002 |
| BRL-009 | The maximum description length is 240 (S1, S3) or 255 (S5); planners ask that descriptions are not truncated (S5). | Whether Fusion accepts 255 has to be checked against the FBDI template; the conflict is unresolved [C-03], decision TBD-007. | S1, S3, S5 | BR-002 |
| BRL-010 | Scope or rule changes above the approval limit go to the steering committee; the limit is USD 25,000 (S4) or USD 50,000 (S5) and S1 gives no value (TBD-008). | Decision D-1 in the workshop notes; the e-mail corrects the figure [S4:D-1, S5]. Unresolved [C-04], decision TBD-008. | S1, S4, S5 |  |
| BRL-011 | The package is built only when no ERROR validation is unresolved. | Stated in the BRD; the user story says no ZIP while an ERROR is unresolved or sign-off is missing [S1:BR-010, S2:US-008]. | S1, S2 | BR-010, US-008 |

## 7 Data Requirements

The data requirements cover the source object in EBS R12, the Fusion target structures, the field mapping, the transformation rules and the reference data [S1, S2]. Field names are the concept names used in the sources; the exact Fusion tab names and column names are TBD-027.

### 7.1 Source Data

**Table 10 (T-08): Source data**

| Attribute | Value | Source |
|---|---|---|
| Source system | Oracle EBS R12 | [S1] |
| Source object | MTL_SYSTEM_ITEMS_B | [S1] |
| Extracted columns | 24 | [S1, S2:US-001] |
| Business key | Organization plus item number | [S1:BR-001, S2:US-002] |
| Item number length | 1 to 40 | [S1, S2:US-002] |
| Volume | 45,000+ in S1 and S4, 65,000+ in S2; unresolved [C-01] TBD-005 | [S1, S2, S4] |
| Sample organizations | MST (master), IO1, IO2 and IO3 | [S1] |
| Production organization list | TBD-029 | [S1] |
| Reference mappings | Unit of measure, item class, item status, organization codes and item type | [S1] |

### 7.2 Target Data

**Table 11 (T-09): Target data structures**

| Structure | Status | Name and columns | Source |
|---|---|---|---|
| Main item tab | In scope | TBD-027 | [S1] |
| Item category tab | Optional | TBD-027 | [S1, S2:US-009] |
| FBDI ZIP package | Built by the packaging step after sign-off | TBD-040 | [S1, S2:US-008] |

DG-03 shows the source object, the reference mappings and the two target tabs. The entity and attribute names in the figure are concept names from the sources, not Fusion column names, which are TBD-027 [S1].

![Figure 3 (DG-03): Source to target data model](diagrams/DG-03.png)

*Figure 3 (DG-03): Source object, reference mappings, main item tab and optional category tab; entity names are concepts, the Fusion names are TBD-027 [S1, S2]*

### 7.3 Field Mapping

The mapping lists the item attributes named in the BRD and the user stories [S1, S2]. Source and target field names are concept names; the Fusion column names are TBD-027. The Rule column points to the transformation rules (TF) and validation rules (VL) in this document.

**Table 12 (T-10): Field mapping**

| Mapping ID | Source field | Target field | Rule | Notes | Source |
|---|---|---|---|---|---|
| FM-001 | Organization | Main tab: organization (column TBD-027) | TF-003, VL-005 | Converted to the Fusion organization; part of the business key | [S1:BR-003, S1:BR-001] |
| FM-002 | Item number | Main tab: item number (column TBD-027) | TF-001, VL-001, VL-004 | Trimmed and upper-cased; length 1 to 40; unique with the organization | [S1:BR-001, S2:US-002] |
| FM-003 | Item description | Main tab: description (column TBD-027) | TF-002, VL-002, VL-003 | Mandatory and whitespace-normalized; length limit is in conflict [C-03] | [S1:BR-002, S5] |
| FM-004 | Unit of measure | Main tab: unit of measure (column TBD-027) | TF-003, VL-005 | Converted to the Fusion value TBD-028 | [S1:BR-003] |
| FM-005 | Item class | Main tab: item class (column TBD-027) | TF-003, VL-005, VL-006 | Converted; a retired class is not loaded | [S1:BR-003, S1:BRU-5] |
| FM-006 | Item status | Main tab: status (column TBD-027) | TF-003, TF-008, VL-005 | Converted; Inactive and Obsolete items follow the unresolved policy [C-02] | [S1:BR-003, S1:BRU-4, S4] |
| FM-007 | Item type | Main tab: item type (column TBD-027) | TF-003, VL-005 | Converted to the Fusion value TBD-028 | [S1:BR-003] |
| FM-008 | Start date and end date | Main tab: dates (columns TBD-027) | TF-004, VL-007 | Normalized to the target format TBD-033; end date not before start date | [S1:BR-004] |
| FM-009 | List price | Main tab: list price (column TBD-027) | VL-008 | Numeric, non-negative, within bounds TBD-035 | [S1:BR-005] |
| FM-010 | Unit weight | Main tab: unit weight (column TBD-027) | VL-008 | Numeric, non-negative, within bounds TBD-035 | [S1:BR-005] |
| FM-011 | Item flags | Main tab: item flags (columns TBD-027) | TF-006, VL-009 | Defaulted when blank (default TBD-034); restricted to Y or N | [S1:BR-006] |
| FM-012 | Parent item | Parent reference (column TBD-027) | VL-010 | Parent must exist in the load for the same organization; load order TBD-030 | [S1:BR-007, S2:US-006, S4] |
| FM-013 | Derived reference | Main tab: source-system reference (column TBD-027) | TF-009, VL-011 | Unique for every target row; derivation TBD-031 | [S1:BR-008] |
| FM-014 | Item class | Category tab: category (column TBD-027) | TF-010, VL-012 | One category per item; follows the item class unless the business decides otherwise TBD-023 | [S1:BR-011, S2:US-009, S4] |

### 7.4 Transformation Rules

**Table 13 (T-11): Transformation rules**

| Rule ID | Type | Logic | Expected result | Source |
|---|---|---|---|---|
| TF-001 | Normalize | Trim and upper-case the item number | Duplicates are found reliably and the item identity is unique | [S1:BR-001, S2:US-002] |
| TF-002 | Normalize | Normalize whitespace in the item description | Descriptions are whitespace-normalized | [S1:BR-002] |
| TF-003 | Lookup | Convert unit of measure, item class, status, organization and item type with the reference mappings | Fusion values (TBD-028); unknown, blank or retired codes are not loaded and are reported | [S1:BR-003, S2:US-003] |
| TF-004 | Date | Normalize dates to the target format TBD-033 | Dates are normalized and the end date is not before the start date | [S1:BR-004] |
| TF-005 | Exclude | Exclude exact duplicate source rows and keep the first row | Excluded rows are counted in the reconciliation | [S1:BRU-1, S2:US-004] |
| TF-006 | Default | Default a blank item flag (default TBD-034) and restrict flags to Y or N | Flags hold Y or N | [S1:BR-006] |
| TF-007 | Reject | Reject rows with the same organization and item number but different content | Rejected rows are quarantined with the failing rule | [S1:BRU-2, S1:BRU-6] |
| TF-008 | Exclude | Apply the inactive-item policy by rule: S1 excludes Inactive and Obsolete items, S4 migrates them as Inactive | Policy applied by rule and excluded rows counted; the policy is unresolved [C-02] TBD-006 | [S1:BRU-4, S2:US-004, S4] |
| TF-009 | Derive | Give every target row a unique source-system reference (derivation TBD-031) | Every target row carries a unique reference | [S1:BR-008] |
| TF-010 | Assign | Assign one category to every item; follow the item class unless the business decides otherwise | Each item has one category assignment | [S1:BR-011, S2:US-009] |

### 7.5 Reference Data and Lookups

The sources name five reference mappings: unit of measure, item class, item status, organization codes and item type [S1]. The Fusion-side code values are placeholders until confirmed: TBD-028 [S1, S2:US-003]. DG-04 shows how the mappings feed the conversion.

**Table 14 (T-12): Reference data and lookups**

| Lookup | Source value | Target value | Source |
|---|---|---|---|
| Organization | MST (master) | TBD-028 | [S1] |
| Organization | IO1 | TBD-028 | [S1] |
| Organization | IO2 | TBD-028 | [S1] |
| Organization | IO3 | TBD-028 | [S1] |
| Item class | OBS-CLASS (retired class in the sample) | Not loaded | [S1:BRU-5] |
| Item status | Inactive | TBD-028 (policy unresolved [C-02]) | [S1:BRU-4, S4] |
| Item status | Obsolete | TBD-028 (policy unresolved [C-02]) | [S1:BRU-4, S4] |
| Unit of measure | TBD-028 | TBD-028 | [S1:BR-003] |
| Item type | TBD-028 | TBD-028 | [S1:BR-003] |

![Figure 4 (DG-04): Data flow from EBS to Fusion](diagrams/DG-04.png)

*Figure 4 (DG-04): Data flow from the EBS extract through conversion, validation and reconciliation to the FBDI ZIP; excluded and rejected rows leave the main flow [S1, S2, S4]*

## 8 Validation and Reconciliation

The migrated output is validated and reconciled before packaging [S1, S3]. The quality targets are in T-13.

**Table 15 (T-13): Quality targets**

| Target | Value | Measure | Source |
|---|---|---|---|
| Data quality | 95%+ | Validated records divided by transformed records | [S1:BO-1, S3:NFR-001] |
| Completeness | 99% | Filled required cells divided by required cells | [S1, S3:NFR-002] |
| First-pass success | 90% | Records loaded without error divided by records loaded | [S1:BO-3, S3:NFR-003] |
| Auditability | 100% of runs | Reconciliation status BALANCED | [S3:NFR-004] |
| Traceability | 100% of rules | Rule ID present in the execution log | [S3:NFR-005] |

### 8.1 Validation Rules

The rules are derived from the business requirements, the business rules and the NFR sheet [S1, S3]. The layer is assigned by the author from the nature of the rule. The severity of each rule is not stated in any source: TBD-032.

**Table 16 (T-14): Validation rules**

| Rule ID | Layer | Severity | Logic | Source |
|---|---|---|---|---|
| VL-001 | Uniqueness | TBD-032 | Organization plus item number is unique; rows with the same key and different content are rejected, not merged; the same item in different organizations is valid | [S1:BR-001, S1:BRU-2, S1:BRU-3] |
| VL-002 | Completeness | TBD-032 | The item description is mandatory | [S1:BR-002] |
| VL-003 | Format | TBD-032 | The item description is within the length limit (240 or 255, unresolved [C-03]) | [S1:BR-002, S5] |
| VL-004 | Format | TBD-032 | The item number length is 1 to 40 | [S1, S2:US-002] |
| VL-005 | Completeness | TBD-032 | Unit of measure, item class, status, organization and item type are converted; unknown or blank values are not loaded and are reported | [S1:BR-003, S2:US-003] |
| VL-006 | Business | TBD-032 | An item with a retired item class is not loaded | [S1:BRU-5] |
| VL-007 | Business | TBD-032 | The end date is not before the start date | [S1:BR-004] |
| VL-008 | Format | TBD-032 | List price and unit weight are numeric, non-negative and within the bounds TBD-035 | [S1:BR-005] |
| VL-009 | Format | TBD-032 | Item flags are Y or N | [S1:BR-006] |
| VL-010 | Business | TBD-032 | A child item references a parent that exists in the load for the same organization; orphan children are rejected with the failing rule | [S1:BR-007, S2:US-006] |
| VL-011 | Uniqueness | TBD-032 | Every target row carries a unique source-system reference | [S1:BR-008] |
| VL-012 | Business | TBD-032 | Each item has one category assignment | [S1:BR-011] |
| VL-013 | Completeness | TBD-032 | Required fields are filled in the validated set with a completeness of 99% | [S1, S3:NFR-002] |
| VL-014 | Format | TBD-032 | Files are UTF-8 so that special characters are kept | [S3:NFR-010] |
| VL-015 | Reconciliation | TBD-032 | Source rows equal accepted plus rejected plus excluded rows | [S1:BR-009, S3:NFR-004] |

### 8.2 Reconciliation

Every run reconciles the source rows to the accepted, rejected and excluded rows, so that the load is auditable [S1:BR-009, S2:US-007, S3:NFR-004]. The reconciliation report goes to the stakeholders before packaging [S4].

**Table 17 (T-15): Reconciliation checks**

| Check | Statement | Source |
|---|---|---|
| RC-01 | Source rows = accepted + rejected + excluded for every run | [S1:BR-009, S2:US-007] |
| RC-02 | The reconciliation status is BALANCED in 100% of runs | [S3:NFR-004] |
| RC-03 | Rows excluded by the inactive-item policy are counted in the reconciliation; the policy is unresolved [C-02] | [S2:US-004] |
| RC-04 | Rule IDs trace from the specification to the log and the output for 100% of rules | [S3:NFR-005] |
| RC-05 | Row counts must balance at the end of every run and the report goes to the stakeholders before packaging | [S4] |

### 8.3 Error Handling and Rejected Records

Records leave the main flow as excluded or rejected; they are counted in the reconciliation and are not repaired automatically [S1:BRU-6, S1:BR-009]. DG-05 shows the record status lifecycle.

- Exact duplicates are excluded and the first row is kept [S1:BRU-1].
- Rows with the same organization and item number but different content are rejected and go to the quarantine list for the business to correct at source [S1:BRU-2, S4].
- Rejected rows are quarantined with the failing rule and are returned to the business as a correction list [S1:BRU-6, S4:D-2].
- The owner for correcting the rejected rows at source is not named: TBD-014 [S5] [G-06].
- Orphan children are rejected with the failing rule [S2:US-006].
- No package is built while an ERROR is unresolved or sign-off is missing [S2:US-008].

![Figure 5 (DG-05): Record status lifecycle](diagrams/DG-05.png)

*Figure 5 (DG-05): Record status lifecycle from extraction to packaging; rejected rows return to the business as a correction list [S1, S3, S4]*

## 9 Interfaces and Integration

The interfaces are the extract from EBS R12, the reference mappings, the Fusion item import structures, the FBDI ZIP and the reports exchanged with the business [S1, S2, S4]. The Fusion upload is optional and documented only; the load method and job sequence are TBD-038 [S1]. DG-06 shows the load sequence.

**Table 18 (T-16): Interface inventory**

| Interface | Direction | Content | Status | Source |
|---|---|---|---|---|
| IF-01 Item master extract | EBS R12 to source file | MTL_SYSTEM_ITEMS_B, 24 columns | In scope | [S1, S2:US-001] |
| IF-02 Reference mappings | Input to the conversion | Unit of measure, item class, status, organization and item type | In scope; target values TBD-028 | [S1] |
| IF-03 Main item tab | Migration to Fusion | Item import structure for the main item data | In scope; names and columns TBD-027 | [S1] |
| IF-04 Item category tab | Migration to Fusion | One category assignment per item | Optional; names and columns TBD-027 | [S1, S2:US-009] |
| IF-05 FBDI ZIP package | Migration to Fusion | ZIP of the tab files, built after sign-off; naming TBD-040 | In scope | [S1, S2:US-008] |
| IF-06 Fusion upload | Package to Fusion | Upload and import jobs | Optional, documented only, not executed; method TBD-038 | [S1] |
| IF-07 Validation and reconciliation reports | Migration to stakeholders | Reports sent before packaging; approver TBD-025 | In scope | [S4, S5] |
| IF-08 Correction list | Migration to the business | Rejected rows returned for correction at source; owner TBD-014 | In scope | [S4:D-2, S5] |

![Figure 6 (DG-06): Load sequence diagram](diagrams/DG-06.png)

*Figure 6 (DG-06): Sequence from the run to the optional Fusion load, with the report sign-off before packaging; the packaging role is TBD-022 [S1, S4, S5]*

## 10 Non-Functional Requirements

**Table 19 (T-17): Non-functional requirements**

| ID | Requirement | Priority | Source | Source ref |
|---|---|---|---|---|
| NF-001 | Migrated items shall meet the data quality target of 95%+, measured as validated records divided by transformed records.<br>Note: Target 95%+ [S3:NFR-001]; objective BO-1 [S1:BO-1]. | TBD-036 | S1, S3 | NFR-001 |
| NF-002 | Required fields shall be filled in the validated set with a completeness of 99%, measured as filled required cells divided by required cells.<br>Note: Target 99% [S1, S3]. | TBD-036 | S1, S3 | NFR-002 |
| NF-003 | Items shall load into Fusion on the first attempt with a first-pass success of 90%, measured as records loaded without error divided by records loaded.<br>Note: About 40% of records fail on the first load today [S3:NFR-003]. | TBD-036 | S1, S2, S3 | NFR-003 |
| NF-004 | Every run shall reconcile source rows to accepted, rejected and excluded rows in 100% of runs, with the reconciliation status BALANCED.<br>Note: Target 100% of runs [S3:NFR-004]. | TBD-036 | S3 | NFR-004 |
| NF-005 | Rule IDs shall trace from the specification to the log and the output for 100% of rules.<br>Note: Measure: rule ID present in the execution log [S3:NFR-005]. | TBD-036 | S3 | NFR-005 |
| NF-006 | Migration effort shall be reduced by 60% compared with the manual approach, measured as hours per module versus the manual baseline.<br>Note: The manual baseline is 200+ hours per module [S3:NFR-006, S1]. | TBD-036 | S1, S3 | NFR-006 |
| NF-007 | The production volume of 45,000+ items shall be processed within the cutover window.<br>Note: Throughput target: TBD-012 [G-04]; the volume is in conflict [C-01]. | TBD-036 | S3 | NFR-007 |
| NF-008 | The cutover downtime for the item load shall meet a target, measured in hours of downtime.<br>Note: Target: TBD-015 [G-07]; as-is cutover downtime is 72 hours [S3:NFR-008, S1]. | TBD-036 | S3 | NFR-008 |
| NF-009 | Only authorised roles shall be able to sign off validation and package the load.<br>Note: The authorised roles are TBD-022 [Q-04]. | TBD-036 | S3 | NFR-009 |
| NF-010 | Files shall be UTF-8 so that special characters are kept, checked by an encoding check in the package integrity step.<br>Note: Target UTF-8 [S3:NFR-010]. | TBD-036 | S3 | NFR-010 |

## 11 Security and Access

Only authorised roles can sign off validation and package the load [S3:NFR-009]. The roles are not defined in the sources: TBD-022 [Q-04].

**Table 20 (T-18): Security and access**

| Activity | Allowed roles | Source |
|---|---|---|
| Run the package step in production | TBD-022 | [S3:NFR-009] [Q-04] |
| Sign off the validation and reconciliation reports | TBD-025 | [S3:NFR-009, S5] [Q-07] |
| Sign off the item load before packaging | TBD-019 | [S1:BRU-7, S2:US-008] [Q-01] |

## 12 Cutover and Rollback

The go-live deadline is Q2 2027 and is fixed [S1, S2, S4, S5]. The cutover downtime is 72 hours today [S1, S3:NFR-008]; the target cutover downtime is TBD-015 [S3] [G-07] and the target window is TBD-024 [S4] [Q-06].

No rollback plan exists for a failed item load: TBD-013 [S1, S4] [G-05]. The rollback approach is TBD-016 [S1, S2] [G-08].

No throughput or batch window target is defined for the 45,000+ item load: TBD-012 [S3:NFR-007] [G-04]. The first-wave organizations are TBD-018 and TBD-020 [S1] [G-10] [Q-02], the priority order of the 15 sites is TBD-021 [S2] [Q-03], and the parent and child loading order is TBD-030 [S2:US-006, S4].

## 13 Testing and Acceptance

The acceptance criteria are taken from the user stories [S2] and the targets of the NFR sheet [S3]. Test case IDs are TBD-004; the user acceptance testing approach is TBD-039.

**Table 21 (T-19): Test scenarios and acceptance criteria**

| Scenario | Acceptance criteria | Test case | Source |
|---|---|---|---|
| TS-01 Extract item master | Source file holds the 24 MTL_SYSTEM_ITEMS_B columns; a source quality profile is produced. | TBD-004 | [S2:US-001] |
| TS-02 Normalize item identity | Business key is organization plus item number; length 1 to 40. | TBD-004 | [S2:US-002] |
| TS-03 Convert reference codes | Unknown, blank or retired codes are not loaded and are reported. | TBD-004 | [S2:US-003] |
| TS-04 Handle inactive items | Policy applied by rule; excluded rows are counted in the reconciliation. The policy is unresolved [C-02]. | TBD-004 | [S2:US-004] |
| TS-05 Reject duplicates | Same item in different organizations stays valid. | TBD-004 | [S2:US-005] |
| TS-06 Validate parent-child items | Orphan children are rejected with the failing rule. | TBD-004 | [S2:US-006] |
| TS-07 Reconcile row counts | Source = accepted + rejected + excluded for every run. | TBD-004 | [S2:US-007] |
| TS-08 Package after sign-off | No ZIP while an ERROR is unresolved or sign-off is missing. | TBD-004 | [S2:US-008] |
| TS-09 Assign item categories | Category set follows the item class unless the business decides otherwise; the criteria are not agreed TBD-010 [G-02]. | TBD-004 | [S2:US-009] |
| TS-10 Data quality | 95%+ of transformed records are validated. | TBD-004 | [S3:NFR-001] |
| TS-11 Completeness | 99% of required cells are filled in the validated set. | TBD-004 | [S3:NFR-002] |
| TS-12 First-pass success | 90% of records load without error. | TBD-004 | [S3:NFR-003] |

## 14 Open Items, Risks and Conflicts

The requirements bundle carries 4 conflicts, 10 gaps and 8 open questions [S1, S2, S3, S4, S5]. All are registered here: 4 conflicts in the conflict register, and 40 TBDs in the register of unknowns (4 document unknowns, 4 conflict decisions, 10 gaps, 8 open questions and 14 further unknowns). All 40 TBDs are OPEN and no conflict is resolved.

### 14.1 TBD Register

**Table 22: TBD register**

| ID | Description | Section | Owner | Origin | Status |
|---|---|---|---|---|---|
| TBD-001 | Document date: no source states a date | 1.1 Revision History | TBD |  | OPEN |
| TBD-002 | Document author: no source names an author | 1.1 Revision History | TBD |  | OPEN |
| TBD-003 | Document approver, approval date and sign-off of this FSD | 1.2 Approvals and Sign-off | TBD |  | OPEN |
| TBD-004 | Test case IDs: no source names any test case | 15 Traceability Matrix | TBD |  | OPEN |
| TBD-005 | Decision owner and decision for the item volume (45,000+ or 65,000+) | 14.2 Source Conflicts | TBD | C-01 | OPEN |
| TBD-006 | Decision owner and decision for inactive items in scope (No in S1, Yes in S4) | 14.2 Source Conflicts | TBD | C-02 | OPEN |
| TBD-007 | Decision owner and decision for the description maximum length (240 or 255) | 14.2 Source Conflicts | TBD | C-03 | OPEN |
| TBD-008 | Decision owner and decision for the approval limit in USD (USD 25,000 or USD 50,000; no value in S1) | 14.2 Source Conflicts | TBD | C-04 | OPEN |
| TBD-009 | Scope of item revisions, bills of material, costing and on-hand balances is not confirmed | 2.2 Scope | TBD | G-01 | OPEN |
| TBD-010 | Acceptance criteria for the category assignment are not agreed | 13 Testing and Acceptance | TBD | G-02 | OPEN |
| TBD-011 | Business owner for sign-off of the item load is not named | 1.2 Approvals and Sign-off | TBD | G-03 | OPEN |
| TBD-012 | Throughput or batch window target for the 45,000+ item load is not defined | 10 Non-Functional Requirements | TBD | G-04 | OPEN |
| TBD-013 | No agreed rollback plan for a failed item load | 12 Cutover and Rollback | TBD | G-05 | OPEN |
| TBD-014 | Owner for correcting the rejected rows at source is not named | 8.3 Error Handling and Rejected Records | TBD | G-06 | OPEN |
| TBD-015 | Cutover downtime target (hours) is not defined | 12 Cutover and Rollback | TBD | G-07 | OPEN |
| TBD-016 | Rollback approach is not defined | 12 Cutover and Rollback | TBD | G-08 | OPEN |
| TBD-017 | Business owner is not stated in any source | 1.2 Approvals and Sign-off | TBD | G-09 | OPEN |
| TBD-018 | First-wave organizations are not stated in any source | 2.2 Scope | TBD | G-10 | OPEN |
| TBD-019 | Who is the business owner who signs off the item load | 1.2 Approvals and Sign-off | TBD | Q-01 | OPEN |
| TBD-020 | Which of the 15 sites and organizations are loaded in the first wave | 2.2 Scope | TBD | Q-02 | OPEN |
| TBD-021 | Priority order of the 15 sites for the item load | 12 Cutover and Rollback | TBD | Q-03 | OPEN |
| TBD-022 | Roles that may run the package step in production | 11 Security and Access | TBD | Q-04 | OPEN |
| TBD-023 | Whether the item category set follows the EBS item class or a new Fusion catalog structure | 7.3 Field Mapping | TBD | Q-05 | OPEN |
| TBD-024 | Target cutover downtime window, given the current 72 hours | 12 Cutover and Rollback | TBD | Q-06 | OPEN |
| TBD-025 | Who from the business signs off the validation and reconciliation reports before packaging | 1.2 Approvals and Sign-off | TBD | Q-07 | OPEN |
| TBD-026 | Whether items shared by several sites are loaded once to the master organization or once per organization | 2.2 Scope | TBD | Q-08 | OPEN |
| TBD-027 | Exact Fusion item import tab names and columns until confirmed against Oracle's published FBDI template | 7.2 Target Data | TBD |  | OPEN |
| TBD-028 | Complete source code lists and Fusion-side code values for unit of measure, item class, status, organization and item type (sample values are placeholders) | 7.5 Reference Data and Lookups | TBD |  | OPEN |
| TBD-029 | Production organization list for the 15 sites | 7.1 Source Data | TBD |  | OPEN |
| TBD-030 | Parent and child loading order (parent before child) to be agreed with the Fusion consultant | 7.3 Field Mapping | TBD |  | OPEN |
| TBD-031 | Derivation rule of the unique source-system reference carried by every target row | 7.3 Field Mapping | TBD |  | OPEN |
| TBD-032 | Severity (error or warning) of each validation rule is not stated in any source | 8.1 Validation Rules | TBD |  | OPEN |
| TBD-033 | Target date format used when dates are normalized | 7.4 Transformation Rules | TBD |  | OPEN |
| TBD-034 | Default value applied to a blank item flag | 7.4 Transformation Rules | TBD |  | OPEN |
| TBD-035 | Numeric bounds for list price and unit weight | 8.1 Validation Rules | TBD |  | OPEN |
| TBD-036 | Priority of the requirements taken from the BRD and the NFR sheet, which carry no priority | 5 Functional Requirements | TBD |  | OPEN |
| TBD-037 | Names of the people who hold the roles named in the sources (attendee names are not stated) | 4.2 Actors and Roles | TBD |  | OPEN |
| TBD-038 | Fusion load method and job sequence (the upload is optional and documented only) | 9 Interfaces and Integration | TBD |  | OPEN |
| TBD-039 | User acceptance testing approach and schedule | 13 Testing and Acceptance | TBD |  | OPEN |
| TBD-040 | FBDI ZIP file naming and manifest conventions | 7.2 Target Data | TBD |  | OPEN |

### 14.2 Source Conflicts

**Table 23: Conflict register**

| ID | Topic | Values by source | Status | Decision | TBD |
|---|---|---|---|---|---|
| C-01 | inventory_item_volume | S1: 45,000+ (line 87); S2: 65,000+ (sheet 'Facts' row 3); S4: 45,000+ (line 28) | UNRESOLVED | No decision<br>By: TBD-005 | TBD-005 |
| C-02 | inactive_items_in_scope | S1: No (line 88); S4: Yes (line 27) | UNRESOLVED | No decision<br>By: TBD-006 | TBD-006 |
| C-03 | description_max_length | S1: 240 (line 90); S3: 240 (sheet 'Facts' row 5); S5: 255 (line 24) | UNRESOLVED | No decision<br>By: TBD-007 | TBD-007 |
| C-04 | approval_limit_usd | S1: TBD-008 (line 91); S4: 25,000 (line 26); S5: 50,000 (line 23) | UNRESOLVED | No decision<br>By: TBD-008 | TBD-008 |

### 14.3 Risks and Issues

The risks below are stated in the sources; the pain points are enterprise-wide, not specific to items [S1].

**Table 24 (T-20): Risks and issues**

| Risk ID | Description | Related item | Source |
|---|---|---|---|
| RK-01 | No rollback plan for a failed item load | [G-05] [G-08] TBD-013, TBD-016 | [S1, S4] |
| RK-02 | No automated reconciliation creates an audit compliance risk | FR-012, NF-004 | [S1] |
| RK-03 | About 40% of records fail on the first load attempt | NF-003 | [S1, S3:NFR-003] |
| RK-04 | Budget overrun risk of $2.8M | Enterprise-wide risk, not specific to items | [S1] |
| RK-05 | Cutover downtime is 72 hours today and no target is defined | NF-008, TBD-015 | [S1, S3:NFR-008] |
| RK-06 | The Q2 2027 regulatory deadline is fixed and has not moved | TBD-018 | [S1, S5] |
| RK-07 | The sign-off owner is not named, so packaging is blocked | FR-013, TBD-011 | [S2:US-008] |
| RK-08 | No owner is named for correcting rejected rows at source | FR-015, TBD-014 | [S5] |

## 15 Traceability Matrix

Every requirement ID of the sources S1, S2 and S3 maps to at least one document ID and section [S1, S2, S3]. 30 source IDs are traced: BR-001 to BR-011, US-001 to US-009 and NFR-001 to NFR-010. Test cases are TBD-004.

**Table 25: Requirement traceability matrix**

| Source | Source ID | Statement | Document IDs | Sections | Test cases |
|---|---|---|---|---|---|
| S1 | BR-001 | Item identity (organization + item number) is normalized and unique | FR-002, BRL-002, BRL-003, BRL-008 | 5, 6, 7.3, 7.4, 8.1 | TBD-004 |
| S1 | BR-002 | Item descriptions are mandatory, whitespace-normalized and within the length limit | FR-003, BRL-009 | 5, 6, 7.3, 7.4, 8.1 | TBD-004 |
| S1 | BR-003 | Unit of measure, item class, status, organization and item type are converted to Fusion values; unknown or blank values are not loaded | FR-004, BRL-005 | 5, 6, 7.3, 7.4, 7.5, 8.1 | TBD-004 |
| S1 | BR-004 | Dates are normalized and the end date is not before the start date | FR-005 | 5, 7.3, 7.4, 8.1 | TBD-004 |
| S1 | BR-005 | List price and unit weight are numeric, non-negative and within bounds | FR-006 | 5, 7.3, 8.1 | TBD-004 |
| S1 | BR-006 | Item flags are defaulted when blank and restricted to Y or N | FR-007 | 5, 7.3, 7.4, 8.1 | TBD-004 |
| S1 | BR-007 | A child item references a parent that exists in the load for the same organization | FR-010 | 5, 7.3, 8.1 | TBD-004 |
| S1 | BR-008 | Every target row carries a unique source-system reference | FR-011 | 5, 7.3, 7.4, 8.1 | TBD-004 |
| S1 | BR-009 | Row counts reconcile: source rows = accepted + rejected + excluded | FR-012 | 5, 8.1, 8.2 | TBD-004 |
| S1 | BR-010 | The package is built only when no ERROR validation is unresolved and a stakeholder has signed off | FR-013, BRL-007, BRL-011 | 5, 6, 4.1, 8.1 | TBD-004 |
| S1 | BR-011 | Each item has one category assignment | FR-014 | 5, 7.3, 7.4, 8.1 | TBD-004 |
| S2 | US-001 | Extract item master | FR-001 | 5, 7.1, 4.1, 13 | TBD-004 |
| S2 | US-002 | Normalize item identity | FR-002, BRL-008 | 5, 7.3, 7.4, 13 | TBD-004 |
| S2 | US-003 | Convert reference codes | FR-004 | 5, 7.4, 7.5, 13 | TBD-004 |
| S2 | US-004 | Handle inactive items | FR-008, BRL-004 | 5, 6, 7.4, 13 | TBD-004 |
| S2 | US-005 | Reject duplicates | FR-009, BRL-001, BRL-002, BRL-003 | 5, 6, 7.4, 8.1, 13 | TBD-004 |
| S2 | US-006 | Validate parent-child items | FR-010 | 5, 8.1, 13 | TBD-004 |
| S2 | US-007 | Reconcile row counts | FR-012 | 5, 8.2, 13 | TBD-004 |
| S2 | US-008 | Package for FBDI after sign-off | FR-013, BRL-007, BRL-011 | 5, 6, 4.1, 13 | TBD-004 |
| S2 | US-009 | Assign item categories | FR-014 | 5, 7.3, 7.4, 13 | TBD-004 |
| S3 | NFR-001 | Migrated items meet the data quality target | NF-001 | 10, 8, 13 | TBD-004 |
| S3 | NFR-002 | Required fields are filled in the validated set | NF-002 | 10, 8.1, 13 | TBD-004 |
| S3 | NFR-003 | Items load into Fusion on the first attempt | NF-003 | 10, 13 | TBD-004 |
| S3 | NFR-004 | Every run reconciles source rows to accepted, rejected and excluded rows | NF-004, FR-012 | 10, 8.2 | TBD-004 |
| S3 | NFR-005 | Rule IDs trace from the specification to the log and the output | NF-005 | 10, 8.2 | TBD-004 |
| S3 | NFR-006 | Migration effort is reduced compared with the manual approach | NF-006 | 10, 2.1 | TBD-004 |
| S3 | NFR-007 | Production volume of 45,000+ items is processed within the cutover window | NF-007 | 10, 12 | TBD-004 |
| S3 | NFR-008 | Cutover downtime for the item load | NF-008 | 10, 12 | TBD-004 |
| S3 | NFR-009 | Only authorised roles can sign off validation and package the load | NF-009 | 10, 11 | TBD-004 |
| S3 | NFR-010 | Files are UTF-8 so special characters are kept | NF-010 | 10, 8.1, 9 | TBD-004 |

## 16 Appendix

The appendix holds the glossary of the terms used in this document and the register of the sources S1 to S5 in precedence order [S1, S2, S3, S4, S5].

### 16.1 Glossary

**Table 26: Glossary**

| Term | Definition | Source |
|---|---|---|
| Accepted, rejected, excluded | The three outcomes of a source row that are reconciled against the source row count | S1, S3 |
| BRD | Business Requirements Document; the most authoritative input for this FSD | S1 |
| Business key | Organization plus item number; it identifies an item | S1, S2 |
| EBS | Oracle E-Business Suite, the legacy ERP (release R12) and the source system | S1 |
| Exact duplicate | A source row that repeats another row in full; the first row is kept | S1 |
| FBDI | File-Based Data Import, the framework used to load items into Oracle Fusion Cloud | S1 |
| First-pass success | Items load into Fusion on the first attempt | S3 |
| FSD | Functional Specification Document; this document | S1 |
| Item class | Reference code converted to a Fusion value; a retired class is not loaded | S1 |
| Key duplicate | Rows with the same organization and item number but different content; they are rejected, not merged | S1 |
| MTL_SYSTEM_ITEMS_B | The Oracle EBS R12 source object of the item master | S1 |
| Multi-organization | The same item number in different organizations is valid | S1 |
| NFR | Non-functional requirement; the NFR sheet is source S3 | S3 |
| Orphan child | A child item whose parent does not exist in the load for the same organization | S1, S2 |
| Quarantine | Rejected rows are held with the failing rule and are not repaired automatically | S1 |
| Reconciliation | Proof that source rows equal accepted plus rejected plus excluded rows | S1, S3 |
| RICE object | Classification used in the sources; the RICE type of this object is Conversion | S2 |
| Sign-off | Stakeholder approval that is required before packaging | S1, S4 |
| SKU | Term used in the sources for the inventory items counted in volume statements | S1, S4 |
| Steering committee | Body that approves change requests above the approval limit | S4 |
| UOM | Unit of measure | S1, S2 |
| Validated set | The records that pass validation; the completeness target applies to it | S3 |

### 16.2 Source Register

**Table 27: Source register**

| Tag | File | Role | Authority |
|---|---|---|---|
| S1 | brd_inventory_item_migration.md | Business Requirements Document | authoritative |
| S2 | user_stories_rice_requirements.xlsx | User stories and RICE requirements | high |
| S3 | nfr_sheet.xlsx | Non-functional requirements sheet | high |
| S4 | meeting_notes_item_workshop.md | Workshop meeting notes | medium |
| S5 | email_item_description_and_approval.eml | E-mail from the business owner | medium |

---

*Generated by docgen build from spec.yaml (requirements bundle 2026-11-30 14:38:26Z) on 2026-12-01 09:15:55Z.*
