# Data Mapping & Transformation Specification

**Business Object:** Inventory Item Master (`MTL_SYSTEM_ITEMS_B` to Oracle Fusion Item Import FBDI)  
**Contract Reference:** [`skills/inventory-item/SKILL.md`](../skills/inventory-item/SKILL.md)  
**Version:** 0.1.0 (Draft)  
**Status:** Governed by Declarative Skills Architecture  

---

## 1. Document Overview & Scope

This specification establishes the official technical contract for migrating legacy **Inventory Item Master** records from **Oracle E-Business Suite (EBS R12)** into **Oracle Fusion Cloud Applications (SCM / PIM)** via the **Item Import (File-Based Data Import - FBDI)** framework.

### Scope & Volume
- **Legacy Source Table:** `MTL_SYSTEM_ITEMS_B` (plus related UOM, status, class, and organization lookups).
- **Extracted Source Attributes:** 24 columns.
- **Enterprise Volume:** GlobalTech Manufacturing portfolio of **45,000+ SKUs** across 15 operating sites in 12 countries.
- **Sample Run Volume:** Controlled sample of 96 records containing 44 deliberately injected defect variants across positive, boundary, and negative test categories.

---

## 2. Source System Data Model (Oracle EBS R12)

The extraction extracts 24 attributes representing master items, multi-org child assignments, item classifications, and operational controls.

| # | Source Column Name | Data Type | Nullable | Business Description |
|---|---|---|---|---|
| 1 | `INVENTORY_ITEM_ID` | NUMBER | No | EBS internal surrogate identifier |
| 2 | `ORGANIZATION_ID` | NUMBER | No | EBS internal inventory organization identifier |
| 3 | `ORGANIZATION_CODE` | VARCHAR2(3) | No | Legacy organization code (e.g., `MST`, `IO1`, `IO2`, `IO3`) |
| 4 | `SEGMENT1` | VARCHAR2(40) | No | Item number / SKU code |
| 5 | `DESCRIPTION` | VARCHAR2(240) | No | Short item description |
| 6 | `LONG_DESCRIPTION` | VARCHAR2(4000) | Yes | Detailed technical description |
| 7 | `PRIMARY_UOM_CODE` | VARCHAR2(3) | No | Primary Unit of Measure code (e.g., `EA`, `KG`, `BOX`) |
| 8 | `ITEM_TYPE` | VARCHAR2(30) | Yes | Item user type code (e.g., `P`, `FG`, `RM`, `MDL`) |
| 9 | `INVENTORY_ITEM_STATUS_CODE` | VARCHAR2(10) | No | Lifecycle status (e.g., `Active`, `Prototype`, `Inactive`, `Obsolete`) |
| 10 | `ITEM_CLASS_CODE` | VARCHAR2(30) | No | Item classification code (e.g., `ELEC-COMP`, `MECH-PART`, `OBS-CLASS`) |
| 11 | `INVENTORY_ITEM_FLAG` | VARCHAR2(1) | Yes | Inventory item operational control flag (`Y`/`N`) |
| 12 | `STOCK_ENABLED_FLAG` | VARCHAR2(1) | Yes | Stockable operational control flag (`Y`/`N`) |
| 13 | `MTL_TRANSACTIONS_ENABLED_FLAG` | VARCHAR2(1) | Yes | Material transaction operational control flag (`Y`/`N`) |
| 14 | `PURCHASING_ITEM_FLAG` | VARCHAR2(1) | Yes | Purchasing operational control flag (`Y`/`N`) |
| 15 | `CUSTOMER_ORDER_FLAG` | VARCHAR2(1) | Yes | Order management operational control flag (`Y`/`N`) |
| 16 | `SHIPPABLE_ITEM_FLAG` | VARCHAR2(1) | Yes | Shipping operational control flag (`Y`/`N`) |
| 17 | `LIST_PRICE_PER_UNIT` | NUMBER | Yes | Standard list price per unit |
| 18 | `UNIT_WEIGHT` | NUMBER | Yes | Physical item unit weight |
| 19 | `WEIGHT_UOM_CODE` | VARCHAR2(3) | Yes | Unit of Measure code for weight |
| 20 | `PARENT_ITEM_NUMBER` | VARCHAR2(40) | Yes | Parent model item number (for subassemblies/options) |
| 21 | `START_DATE_ACTIVE` | DATE | Yes | Item activation effective date (`YYYY-MM-DD` / `MM/DD/YYYY`) |
| 22 | `END_DATE_ACTIVE` | DATE | Yes | Item expiration date (`YYYY-MM-DD` / `MM/DD/YYYY`) |
| 23 | `CREATION_DATE` | DATE | No | EBS record creation timestamp |
| 24 | `LAST_UPDATE_DATE` | DATE | No | EBS record last update timestamp |

---

## 3. Target FBDI Data Structures

The target FBDI package consists of two interface tables and an internal tracking staging structure.

### 3.1 Tab 1: `EgpSystemItemsInterface` (Required)
- **Interface Table:** `EGP_SYSTEM_ITEMS_INTERFACE`
- **Output CSV File:** `EgpSystemItemsInterface.csv`
- **Target Column Count:** 23 columns
- **Composite Key:** `[ORGANIZATION_CODE, ITEM_NUMBER]`

| Pos | Target Column Name | Required | Data Type | Max Length | Notes / Oracle Spec |
|---|---|---|---|---|---|
| 1 | `TRANSACTION_TYPE` | Yes | String | 10 | Constant: `CREATE` |
| 2 | `BATCH_ID` | Yes | String | 30 | Execution batch ID parameter (`${BATCH_ID}`) |
| 3 | `ORGANIZATION_CODE` | Yes | String | 18 | Converted Fusion Organization Code |
| 4 | `ITEM_NUMBER` | Yes | String | 40 | Trimmed, upper-cased Item Number |
| 5 | `DESCRIPTION` | Yes | String | 240 | Whitespace-normalized Item Description |
| 6 | `LONG_DESCRIPTION` | No | String | 4000 | Detailed description (falls back to `DESCRIPTION`) |
| 7 | `PRIMARY_UOM_NAME` | Yes | String | 25 | Converted Fusion Primary UOM Name |
| 8 | `ITEM_CLASS_NAME` | Yes | String | 80 | Converted Fusion Item Class Name |
| 9 | `USER_ITEM_TYPE` | Yes | String | 30 | Converted Fusion User Item Type |
| 10 | `INVENTORY_ITEM_STATUS_CODE` | Yes | String | 30 | Converted Fusion Lifecycle Status |
| 11 | `START_DATE_ACTIVE` | No | Date | 10 | Normalized Target Date (`YYYY/MM/DD`) |
| 12 | `END_DATE_ACTIVE` | No | Date | 10 | Normalized Target Date (`YYYY/MM/DD`) |
| 13 | `LIST_PRICE_PER_UNIT` | No | Number | 15,2 | Standard Unit Price |
| 14 | `UNIT_WEIGHT` | No | Number | 15,3 | Physical Item Unit Weight |
| 15 | `WEIGHT_UOM_CODE` | No | String | 25 | Converted Fusion Weight UOM Code |
| 16 | `INVENTORY_ITEM_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 17 | `STOCK_ENABLED_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 18 | `MTL_TRANSACTIONS_ENABLED_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 19 | `PURCHASING_ITEM_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 20 | `CUSTOMER_ORDER_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 21 | `SHIPPABLE_ITEM_FLAG` | No | Flag | 1 | Flag: `Y` or `N` (defaults to `N`) |
| 22 | `SOURCE_SYSTEM_CODE` | No | String | 30 | Constant: `EBS_R12` |
| 23 | `SOURCE_SYSTEM_REFERENCE` | No | String | 50 | Derived: `<ORG_CODE>-<INVENTORY_ITEM_ID>` |

---

### 3.2 Tab 2: `EgpItemCategoriesInterface` (Optional / Secondary)
- **Interface Table:** `EGP_ITEM_CATEGORIES_INTERFACE`
- **Output CSV File:** `EgpItemCategoriesInterface.csv`
- **Target Column Count:** 6 columns
- **Composite Key:** `[ORGANIZATION_CODE, ITEM_NUMBER, CATEGORY_SET_NAME]`

| Pos | Target Column Name | Required | Data Type | Notes |
|---|---|---|---|---|
| 1 | `TRANSACTION_TYPE` | Yes | String | Constant: `CREATE` |
| 2 | `BATCH_ID` | Yes | String | Execution batch ID parameter (`${BATCH_ID}`) |
| 3 | `ORGANIZATION_CODE` | Yes | String | Converted Fusion Organization Code |
| 4 | `ITEM_NUMBER` | Yes | String | Trimmed, upper-cased Item Number |
| 5 | `CATEGORY_SET_NAME` | Yes | String | Constant: `Inventory Category` |
| 6 | `CATEGORY_NAME` | Yes | String | Derived from mapped Fusion Item Class |

---

### 3.3 Staging Working Structure: `staging_items.csv` (Non-FBDI)
Carries internal metadata fields alongside all 23 main tab fields to enable parent-child relationship verification (`VAL-B-010`) and row-level lineage tracking.
- `SOURCE_ROW_NUMBER`: 1-based source row index (Source Excel Row = `SOURCE_ROW_NUMBER + 1`).
- `PARENT_ITEM_NUMBER`: Trimmed, upper-cased parent item number.

---

## 4. Comprehensive Field Mapping Matrix

### 4.1 Main Item Interface (`EgpSystemItemsInterface`)

| Mapping ID | Target Field | Source Field / Constant | Applied Rules | Required | Business Notes |
|---|---|---|---|---|---|
| `M-001` | `TRANSACTION_TYPE` | Constant: `"CREATE"` | — | Yes | Designates new record creation in Fusion |
| `M-002` | `BATCH_ID` | Constant: `"${BATCH_ID}"` | — | Yes | Runtime execution parameter (default: 1) |
| `M-003` | `ORGANIZATION_CODE` | `ORGANIZATION_CODE` | `TR-007` | Yes | Converts EBS org code to Fusion org code via `LK-ORG` |
| `M-004` | `ITEM_NUMBER` | `SEGMENT1` | `TR-001`, `TR-002` | Yes | Trims whitespace and standardizes to uppercase |
| `M-005` | `DESCRIPTION` | `DESCRIPTION` | `TR-001`, `TR-003` | Yes | Trims and collapses internal whitespace/newlines |
| `M-006` | `LONG_DESCRIPTION` | `LONG_DESCRIPTION` | `TR-001`, `TR-003`, `TR-012` | No | Trims, collapses whitespace; if blank, defaults to `DESCRIPTION` |
| `M-007` | `PRIMARY_UOM_NAME` | `PRIMARY_UOM_CODE` | `TR-004` | Yes | Maps EBS UOM code to Fusion UOM via `LK-UOM` |
| `M-008` | `ITEM_CLASS_NAME` | `ITEM_CLASS_CODE` | `TR-005` | Yes | Maps EBS class to Fusion class via `LK-ITEM-CLASS` |
| `M-009` | `USER_ITEM_TYPE` | `ITEM_TYPE` | `TR-008` | Yes | Maps EBS item type to Fusion user type via `LK-ITEM-TYPE` |
| `M-010` | `INVENTORY_ITEM_STATUS_CODE` | `INVENTORY_ITEM_STATUS_CODE` | `TR-006` | Yes | Maps EBS status to Fusion lifecycle status via `LK-STATUS` |
| `M-011` | `START_DATE_ACTIVE` | `START_DATE_ACTIVE` | `TR-001`, `TR-011` | No | Parses date and normalizes to `YYYY/MM/DD` |
| `M-012` | `END_DATE_ACTIVE` | `END_DATE_ACTIVE` | `TR-001`, `TR-011` | No | Parses date and normalizes to `YYYY/MM/DD` |
| `M-013` | `LIST_PRICE_PER_UNIT` | `LIST_PRICE_PER_UNIT` | `TR-001` | No | Trims whitespace; numeric bounds enforced in validation |
| `M-014` | `UNIT_WEIGHT` | `UNIT_WEIGHT` | `TR-001` | No | Trims whitespace; numeric bounds enforced in validation |
| `M-015` | `WEIGHT_UOM_CODE` | `WEIGHT_UOM_CODE` | `TR-004` | No | Maps EBS weight UOM to Fusion UOM via `LK-UOM` |
| `M-016` | `INVENTORY_ITEM_FLAG` | `INVENTORY_ITEM_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-017` | `STOCK_ENABLED_FLAG` | `STOCK_ENABLED_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-018` | `MTL_TRANSACTIONS_ENABLED_FLAG` | `MTL_TRANSACTIONS_ENABLED_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-019` | `PURCHASING_ITEM_FLAG` | `PURCHASING_ITEM_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-020` | `CUSTOMER_ORDER_FLAG` | `CUSTOMER_ORDER_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-021` | `SHIPPABLE_ITEM_FLAG` | `SHIPPABLE_ITEM_FLAG` | `TR-001`, `TR-002`, `TR-010`, `TR-009` | No | Defaults blank to `N`, validates `Y`/`N` |
| `M-022` | `SOURCE_SYSTEM_CODE` | Constant: `"EBS_R12"` | — | No | Fixed legacy source system code |
| `M-023` | `SOURCE_SYSTEM_REFERENCE` | `[ORGANIZATION_CODE, INVENTORY_ITEM_ID]` | `TR-014` | No | Derived unique key: `<ORG_CODE>-<ITEM_ID>` |

---

### 4.2 Category Interface (`EgpItemCategoriesInterface`)

| Mapping ID | Target Field | Source Field / Constant | Applied Rules | Required | Business Notes |
|---|---|---|---|---|---|
| `M-101` | `TRANSACTION_TYPE` | Constant: `"CREATE"` | — | Yes | Designates new record creation |
| `M-102` | `BATCH_ID` | Constant: `"${BATCH_ID}"` | — | Yes | Matches Batch ID of parent item |
| `M-103` | `ORGANIZATION_CODE` | `ORGANIZATION_CODE` | `TR-007` | Yes | Converted Fusion Organization Code |
| `M-104` | `ITEM_NUMBER` | `SEGMENT1` | `TR-001`, `TR-002` | Yes | Trimmed and upper-cased Item Number |
| `M-105` | `CATEGORY_SET_NAME` | Constant: `"Inventory Category"` | — | Yes | Target Category Set in Fusion Cloud |
| `M-106` | `CATEGORY_NAME` | `ITEM_CLASS_CODE` | `TR-005` | Yes | Fusion Item Class reused as default Category |

---

## 5. Transformation Rules & Exclusions Catalog

### 5.1 Pre-Transformation Exclusions

| Rule ID | Exclusion Type | Parameters | Business Logic & Scope |
|---|---|---|---|
| `EX-001` | `exact_duplicate` | `compare: all_source_columns, keep: first` | Identifies exact 24-column duplicate rows; preserves first instance, excludes subsequent copies from target files. |
| `EX-002` | `inactive_status` | `lookup: LK-STATUS, active_column: IS_ACTIVE, exclude_when: N` | Excludes records where EBS status indicates inactive/obsolete lifecycle (`IS_ACTIVE = N`). |

---

### 5.2 Transformation Rules Catalog

| Rule ID | Rule Type | Parameters | Transformation Logic | Sample Input $\rightarrow$ Output |
|---|---|---|---|---|
| `TR-001` | `trim` | `{}` | Strips leading/trailing whitespace, tabs, and carriage returns. Empty/whitespace-only becomes `""`. | `" mr-wpe-5003 "` $\rightarrow$ `"mr-wpe-5003"` |
| `TR-002` | `uppercase` | `{}` | Converts all string characters to uppercase. | `"mr-wpe-5003"` $\rightarrow$ `"MR-WPE-5003"` |
| `TR-003` | `regex_replace` | `pattern: '\s+', replacement: " "` | Collapses consecutive whitespace characters, tabs, and newlines to a single space. | `"Hex nut  M12,\n zinc"` $\rightarrow$ `"Hex nut M12, zinc"` |
| `TR-004` | `lookup` | `lookup: LK-UOM, on_unknown: blank` | Cross-references EBS UOM code against `LK-UOM` lookup table (case-insensitive). | `"EA"` $\rightarrow$ `"Ea"`; `"EACH"` $\rightarrow$ `""` |
| `TR-005` | `lookup` | `lookup: LK-ITEM-CLASS, on_unknown: blank` | Cross-references EBS Item Class against `LK-ITEM-CLASS`. Retired/unmapped become `""`. | `"ELEC-COMP"` $\rightarrow$ `"Electronic Components"` |
| `TR-006` | `lookup` | `lookup: LK-STATUS, on_unknown: blank` | Cross-references EBS Status code against `LK-STATUS`. | `"Prototype"` $\rightarrow$ `"Pending"` |
| `TR-007` | `lookup` | `lookup: LK-ORG, on_unknown: blank` | Cross-references EBS Org Code against `LK-ORG`. | `"IO1"` $\rightarrow$ `"SEA"`; `"MST"` $\rightarrow$ `"MST"` |
| `TR-008` | `lookup` | `lookup: LK-ITEM-TYPE, on_unknown: blank` | Cross-references EBS Item Type against `LK-ITEM-TYPE`. | `"P"` $\rightarrow$ `"Purchased Item"`; `"MDL"` $\rightarrow$ `"Model"` |
| `TR-009` | `map` | `values: {Y: Y, N: N}, on_unknown: blank` | Enforces boolean flags to strictly `Y` or `N`. Invalid values become `""`. | `"Y"` $\rightarrow$ `"Y"`; `"X"` $\rightarrow$ `""` |
| `TR-010` | `default` | `value: "N", when: blank` | Populates blank or unassigned operational flags with default value `"N"`. | `""` $\rightarrow$ `"N"`; `"Y"` $\rightarrow$ `"Y"` |
| `TR-011` | `date` | `inputs: ["YYYY-MM-DD", "MM/DD/YYYY"], output: "YYYY/MM/DD"` | Parses date strings and converts to target Fusion format `YYYY/MM/DD`. | `"2015-01-05"` $\rightarrow$ `"2015/01/05"` |
| `TR-012` | `conditional` | `when: blank, then: target.DESCRIPTION` | Conditional fallback: if `LONG_DESCRIPTION` is empty, copies target `DESCRIPTION`. | `""` $\rightarrow$ `"Cap 100nF"` |
| `TR-013` | `digits_only` | `{}` | Strips all non-digit characters from string. | `"(800) 555-1212"` $\rightarrow$ `"8005551212"` |
| `TR-014` | `concat` | `parts: [TR-001/002(ORG), "-", TR-013(ITEM_ID)]` | Concatenates normalized org code with item ID to construct source reference. | `("io1 ", "100001")` $\rightarrow$ `"IO1-100001"` |

---

## 6. Reference Lookup Tables

### 6.1 Unit of Measure (`LK-UOM` $\rightarrow$ Sheet: `UOM_MAP`)
| EBS UOM Code | EBS UOM Name | UOM Class | Fusion Target UOM |
|---|---|---|---|
| `EA` | Each | Quantity | `Ea` |
| `BOX` | Box | Quantity | `Box` |
| `CS` | Case | Quantity | `Case` |
| `KG` | Kilogram | Weight | `Kg` |
| `LB` | Pound | Weight | `Lb` |
| `M` | Meter | Length | `M` |
| `FT` | Foot | Length | `Ft` |
| `L` | Liter | Volume | `L` |
| `HR` | Hour | Time | `Hr` |

---

### 6.2 Item Classification (`LK-ITEM-CLASS` $\rightarrow$ Sheet: `ITEM_CLASS_MAP`)
| EBS Class Code | EBS Class Name | Fusion Target Item Class | Active Flag | Notes |
|---|---|---|---|---|
| `ELEC-COMP` | Electronic Components | `Electronic Components` | `Y` | Active |
| `MECH-PART` | Mechanical Parts | `Mechanical Parts` | `Y` | Active |
| `RAW-MAT` | Raw Materials | `Raw Materials` | `Y` | Active |
| `PACK-MAT` | Packaging Materials | `Packaging Materials` | `Y` | Active |
| `MRO-SUP` | MRO Supplies | `MRO Supplies` | `Y` | Active |
| `SERV-ITEM` | Service Items | `Service Items` | `Y` | Active |
| `FIN-GOOD` | Finished Goods | `Finished Goods` | `Y` | Active |
| `OBS-CLASS` | Obsolete Class | *(Unmapped / Blank)* | `N` | Retired class; triggers validation quarantine |

---

### 6.3 Lifecycle Status (`LK-STATUS` $\rightarrow$ Sheet: `STATUS_MAP`)
| EBS Status Code | Fusion Target Status | Active Flag (`IS_ACTIVE`) | Exclusion Action |
|---|---|---|---|
| `Active` | `Active` | `Y` | Included |
| `Pending` | `Pending` | `Y` | Included |
| `Prototype` | `Pending` | `Y` | Included |
| `Inactive` | `Inactive` | `N` | Excluded via `EX-002` |
| `Obsolete` | `Inactive` | `N` | Excluded via `EX-002` |

---

### 6.4 Inventory Organizations (`LK-ORG` $\rightarrow$ Sheet: `ORG_CODES`)
| EBS Org Code | EBS Org ID | Org Description | Fusion Target Org Code | Master Org Flag |
|---|---|---|---|---|
| `MST` | 204 | Item Master Organization | `MST` | Yes |
| `IO1` | 207 | Seattle Manufacturing Plant | `SEA` | No |
| `IO2` | 208 | Dallas Distribution Center | `DAL` | No |
| `IO3` | 209 | Chicago Assembly Plant | `CHI` | No |

---

### 6.5 Item Types (`LK-ITEM-TYPE` $\rightarrow$ Sheet: `ITEM_TYPE_MAP`)
| EBS Item Type | EBS Description | Fusion Target User Item Type |
|---|---|---|
| `P` | Purchased Item | `Purchased Item` |
| `RM` | Raw Material | `Raw Material` |
| `SA` | Subassembly | `Subassembly` |
| `FG` | Finished Good | `Finished Good` |
| `MDL` | Model / Configurable | `Model` |
| `SV` | Service Item | `Service` |

---

## 7. Multi-Layer Validation Rules Catalog

| Rule ID | Layer | Severity | Check Type | Target Tab | Validation Logic |
|---|---|---|---|---|---|
| `VAL-F-001` | Format | ERROR | `regex` | `EgpSystemItemsInterface` | `ITEM_NUMBER` contains valid characters (`^[A-Za-z0-9._-]+$`) |
| `VAL-F-002` | Format | ERROR | `max_length` | `EgpSystemItemsInterface` | `ITEM_NUMBER` length $\le 40$ characters |
| `VAL-F-003` | Format | ERROR | `max_length` | `EgpSystemItemsInterface` | `DESCRIPTION` length $\le 240$ characters |
| `VAL-F-004` | Format | ERROR | `max_length` | `EgpSystemItemsInterface` | `LONG_DESCRIPTION` length $\le 4000$ characters |
| `VAL-F-005` | Format | ERROR | `numeric` | `EgpSystemItemsInterface` | `LIST_PRICE_PER_UNIT` is a valid decimal number |
| `VAL-F-006` | Format | ERROR | `numeric` | `EgpSystemItemsInterface` | `UNIT_WEIGHT` is a valid decimal number |
| `VAL-F-007` | Format | ERROR | `date_format` | `EgpSystemItemsInterface` | `START_DATE_ACTIVE` matches `YYYY/MM/DD` |
| `VAL-F-008` | Format | ERROR | `date_format` | `EgpSystemItemsInterface` | `END_DATE_ACTIVE` matches `YYYY/MM/DD` |
| `VAL-F-009` | Format | ERROR | `allowed_values` | `EgpSystemItemsInterface` | Operational flags contain strictly `Y` or `N` |
| `VAL-F-010` | Format | WARNING | `casing` | `EgpSystemItemsInterface` | `DESCRIPTION` casing check (warns on ALL CAPS or all lower) |
| `VAL-F-011` | Format | ERROR | `max_length` | `EgpItemCategoriesInterface` | `ITEM_NUMBER` length $\le 40$ characters in category tab |
| `VAL-B-001` | Business | ERROR | `range` | `EgpSystemItemsInterface` | `LIST_PRICE_PER_UNIT` $\ge 0.00$ and $\le 9,999,999.99$ |
| `VAL-B-002` | Business | ERROR | `range` | `EgpSystemItemsInterface` | `UNIT_WEIGHT` $\ge 0.000$ and $\le 99,999.999$ |
| `VAL-B-003` | Business | ERROR | `date_order` | `EgpSystemItemsInterface` | `END_DATE_ACTIVE` $\ge$ `START_DATE_ACTIVE` |
| `VAL-B-004` | Business | WARNING | `active_end_date` | `EgpSystemItemsInterface` | Warns if status is `Active` but `END_DATE_ACTIVE` is in the past |
| `VAL-B-005` | Business | ERROR | `allowed_from_lookup` | `EgpSystemItemsInterface` | `PRIMARY_UOM_NAME` matches active Fusion UOMs (`LK-UOM`) |
| `VAL-B-006` | Business | ERROR | `allowed_from_lookup` | `EgpSystemItemsInterface` | `ITEM_CLASS_NAME` matches active Fusion Classes (`LK-ITEM-CLASS`) |
| `VAL-B-007` | Business | ERROR | `allowed_from_lookup` | `EgpSystemItemsInterface` | `INVENTORY_ITEM_STATUS_CODE` matches active Statuses (`LK-STATUS`) |
| `VAL-B-008` | Business | ERROR | `allowed_from_lookup` | `EgpSystemItemsInterface` | `ORGANIZATION_CODE` matches valid Fusion Orgs (`LK-ORG`) |
| `VAL-B-009` | Business | ERROR | `allowed_from_lookup` | `EgpSystemItemsInterface` | `USER_ITEM_TYPE` matches valid Fusion Item Types (`LK-ITEM-TYPE`) |
| `VAL-B-010` | Business | ERROR | `parent_exists` | `EgpSystemItemsInterface` | `PARENT_ITEM_NUMBER` must exist in same Org in the load |
| `VAL-B-011` | Business | ERROR | `required_if` | `EgpSystemItemsInterface` | `WEIGHT_UOM_CODE` mandatory if `UNIT_WEIGHT` is populated |
| `VAL-B-012` | Business | ERROR | `exists_in` | `EgpItemCategoriesInterface` | Category item must exist in `EgpSystemItemsInterface` |
| `VAL-B-013` | Business | ERROR | `allowed_from_lookup` | `EgpItemCategoriesInterface` | Category `ORGANIZATION_CODE` matches `LK-ORG` |
| `VAL-B-014` | Business | ERROR | `allowed_from_lookup` | `EgpItemCategoriesInterface` | `CATEGORY_NAME` matches valid Fusion Classes (`LK-ITEM-CLASS`) |
| `VAL-C-001` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `ORGANIZATION_CODE` is mandatory |
| `VAL-C-002` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `DESCRIPTION` is mandatory |
| `VAL-C-003` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `PRIMARY_UOM_NAME` is mandatory |
| `VAL-C-004` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `ITEM_CLASS_NAME` is mandatory |
| `VAL-C-005` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `INVENTORY_ITEM_STATUS_CODE` is mandatory |
| `VAL-C-006` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `USER_ITEM_TYPE` is mandatory |
| `VAL-C-007` | Completeness | ERROR | `required` | `EgpSystemItemsInterface` | `TRANSACTION_TYPE` and `BATCH_ID` are mandatory |
| `VAL-C-008` | Completeness | ERROR | `required` | `EgpItemCategoriesInterface` | All mandatory fields in Category tab are populated |
| `VAL-C-009` | Completeness | WARNING | `completeness_ratio` | `EgpSystemItemsInterface` | Dataset completeness of required fields $\ge 99.0\%$ |
| `VAL-U-001` | Uniqueness | ERROR | `unique` | `EgpSystemItemsInterface` | Composite key `[ORGANIZATION_CODE, ITEM_NUMBER]` is unique |
| `VAL-U-002` | Uniqueness | ERROR | `unique` | `EgpSystemItemsInterface` | `SOURCE_SYSTEM_REFERENCE` is unique |
| `VAL-U-003` | Uniqueness | ERROR | `unique` | `EgpItemCategoriesInterface` | Composite key `[ORGANIZATION_CODE, ITEM_NUMBER, CATEGORY_SET_NAME]` is unique |
| `VAL-R-001` | Reconciliation | ERROR | `reconcile` | `EgpSystemItemsInterface` | Total Source = Accepted + Rejected + Excluded |
| `VAL-R-002` | Reconciliation | ERROR | `reconcile` | `EgpSystemItemsInterface` | Transformed Main Tab Rows = Source - Excluded |
| `VAL-R-003` | Reconciliation | ERROR | `reconcile` | `EgpItemCategoriesInterface` | Category Tab Row Count = Main Tab Row Count |

---

## 8. Non-Migrated Legacy Attributes

The following 5 attributes from the EBS extract are intentionally excluded from FBDI interface payload generation:

1. `INVENTORY_ITEM_ID`: Legacy surrogate primary key. Retained only in audit logs and concatenated into `SOURCE_SYSTEM_REFERENCE` (`TR-014`).
2. `ORGANIZATION_ID`: Legacy surrogate foreign key. Normalized to `ORGANIZATION_CODE` and converted via `LK-ORG`.
3. `PARENT_ITEM_NUMBER`: Carried in `staging_items.csv` for referential hierarchy validation (`VAL-B-010`), but not mapped to standard item FBDI tabs.
4. `CREATION_DATE`: Legacy audit timestamp. Oracle Fusion generates cloud creation metadata upon import.
5. `LAST_UPDATE_DATE`: Legacy audit timestamp. Oracle Fusion generates cloud update metadata upon import.

---

## 9. Open Assumptions & TBD Register

The migration contract records 19 open technical assumptions (`TBD-001` through `TBD-019`) pending confirmation against a live Oracle Fusion Cloud 24x/25x Item Import FBDI workbook template:

- **TBD-001 to TBD-005:** Exact interface table names (`EGP_SYSTEM_ITEMS_INTERFACE`), tab names, column ordering, and maximum field lengths.
- **TBD-006 & TBD-018:** Category set naming (`Inventory Category`) and reuse of item class as default category.
- **TBD-007:** Default `TRANSACTION_TYPE` (`CREATE`) and batch numbering conventions.
- **TBD-008:** Fusion target lookup codes (placeholder values in workbook lookup sheets).
- **TBD-009 & TBD-010:** Date formatting (`YYYY/MM/DD`) and boolean flag encoding (`Y`/`N`).
- **TBD-011:** `SOURCE_SYSTEM_CODE` (`EBS_R12`) and reference key format.
- **TBD-012 & TBD-013:** Packaging structure, headerless CSV convention, and `manifest.xml` schema.
- **TBD-014 to TBD-019:** ESS scheduled process names, parent-child load sequencing, inactive record exclusion policy, validation thresholds, and out-of-scope tabs.
