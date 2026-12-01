---
name: inventory-item-migration
description: >-
  Migration contract for Inventory Items (item master) from Oracle EBS R12 to Oracle Fusion Cloud
  using the Item Import FBDI. Use when asked to extract, map, transform, validate or package
  inventory items for Fusion. Drives linter, transformer, validator, reconciler and packager.
version: 0.1.0
status: draft
object: Inventory Item
skill_format: 1
---

# Inventory Item Migration SKILL (EBS R12 to Fusion Item Import FBDI)

This file is both documentation and a machine-readable contract. Engines read the fenced `yaml`
blocks and the pipe tables below. Parsing rules:

- Sections are level-2 headings (`## Object`, `## Target`, ...). The heading text is the section key.
- Each YAML section holds one or more fenced `yaml` blocks. Their top-level keys are merged.
- `## Traceability` holds two pipe tables (requirement trace and test cases).
- Anything not confirmed against Oracle's published Item Import template carries a `tbd: TBD-nnn`
  reference. Every reference resolves to an entry in `## TBD Register` (the list at the end of this file).
  **Do not treat any value marked TBD as confirmed.**

## Object

```yaml
object:
  name: Inventory Item
  fusion_object: Item Import (File-Based Data Import)
  profile: >-
    Item master load into Fusion Product Information Management / Inventory using the Item Import FBDI
    (interface table EGP_SYSTEM_ITEMS_INTERFACE and related interface tables).
  tbd: TBD-001
  scope: >-
    Items from Oracle EBS R12 MTL_SYSTEM_ITEMS_B (24 extracted columns) across the master organization and
    inventory organizations, including parent (model) and child items. The capstone sample is 96 rows; the
    production scope quoted in the capstone deck is 45,000+ SKUs.
  source_system: Oracle EBS R12
  source_file: output/source_items.csv
  source_workbook: samples/ebs_inventory_items.xlsx
  source_encoding: utf-8
  source_columns:
    - INVENTORY_ITEM_ID
    - ORGANIZATION_ID
    - ORGANIZATION_CODE
    - SEGMENT1
    - DESCRIPTION
    - LONG_DESCRIPTION
    - PRIMARY_UOM_CODE
    - ITEM_TYPE
    - INVENTORY_ITEM_STATUS_CODE
    - ITEM_CLASS_CODE
    - INVENTORY_ITEM_FLAG
    - STOCK_ENABLED_FLAG
    - MTL_TRANSACTIONS_ENABLED_FLAG
    - PURCHASING_ITEM_FLAG
    - CUSTOMER_ORDER_FLAG
    - SHIPPABLE_ITEM_FLAG
    - LIST_PRICE_PER_UNIT
    - UNIT_WEIGHT
    - WEIGHT_UOM_CODE
    - PARENT_ITEM_NUMBER
    - START_DATE_ACTIVE
    - END_DATE_ACTIVE
    - CREATION_DATE
    - LAST_UPDATE_DATE
  business_key: [ORGANIZATION_CODE, SEGMENT1]
  business_key_normalization: [trim, uppercase]
  source_fields_not_migrated:
    - {field: INVENTORY_ITEM_ID, reason: "Not loaded as a Fusion column. Used to derive SOURCE_SYSTEM_REFERENCE (TR-014)."}
    - {field: ORGANIZATION_ID, reason: "Surrogate EBS id. ORGANIZATION_CODE is used instead (lookup LK-ORG)."}
    - {field: PARENT_ITEM_NUMBER, reason: "No Item Import tab column confirmed. Carried in the staging file for validation (VAL-B-010).", tbd: TBD-015}
    - {field: CREATION_DATE, reason: "Audit column. Fusion sets its own creation date."}
    - {field: LAST_UPDATE_DATE, reason: "Audit column. Fusion sets its own update date."}
  requirements:
    - {id: REQ-001, text: "Item identity is normalized (trim, upper-case) and the business key organization + item number is within length and pattern limits."}
    - {id: REQ-002, text: "Descriptions are whitespace-normalized, mandatory and within length limits. Casing anomalies are reported."}
    - {id: REQ-003, text: "Primary and weight UOM codes are converted to Fusion UOM values. Unknown or blank UOM is not loaded."}
    - {id: REQ-004, text: "Item class is converted to the Fusion item class. Unknown, blank and retired classes are not loaded."}
    - {id: REQ-005, text: "Item status is converted to the Fusion status. Inactive and obsolete items are excluded from scope."}
    - {id: REQ-006, text: "Organization codes are converted to Fusion organization codes. Unknown organizations are not loaded."}
    - {id: REQ-007, text: "Item type is converted to the Fusion item type. Unknown types are not loaded."}
    - {id: REQ-008, text: "Dates are normalized to the target format and the end date is not before the start date."}
    - {id: REQ-009, text: "List price and unit weight are numeric, non-negative and within the maximum bounds."}
    - {id: REQ-010, text: "Item flags are defaulted when blank and restricted to Y or N."}
    - {id: REQ-011, text: "Exact duplicate rows are excluded and business-key duplicates are rejected. The same item in different organizations is valid."}
    - {id: REQ-012, text: "A child item must reference a parent item that exists in the load for the same organization."}
    - {id: REQ-013, text: "Every target row carries a unique source-system reference back to the EBS record."}
    - {id: REQ-014, text: "Row counts reconcile from source to output: accepted + rejected + excluded = source rows."}
    - {id: REQ-015, text: "The delivery package follows explicit file conventions and is built only when no ERROR validation is unresolved."}
    - {id: REQ-016, text: "Every item has one category assignment that references an item in the main tab and is unique."}
```

## Target

All tab names, file names, column names, requiredness, types and lengths below are best knowledge of the
Fusion Item Import FBDI and are **unconfirmed**. They must be checked against Oracle's published template
(see TBD-001 to TBD-007).

```yaml
target:
  fbdi_template: Item Import FBDI (workbook name and version TBD)
  tbd: TBD-001
  parameters:
    BATCH_ID: {source: cli, default: "1", tbd: TBD-007}
    RUN_ID: {source: cli, default: "run-local", tbd: TBD-013}
    AS_OF: {source: cli, default: "2025-01-01", note: "Reference date for date based validation. Fixed default keeps runs reproducible."}
  tabs:
    - id: TAB-1
      name: EgpSystemItemsInterface
      file: EgpSystemItemsInterface.csv
      interface_table: EGP_SYSTEM_ITEMS_INTERFACE
      required: true
      required_tbd: TBD-004
      in_scope: true
      tbd: TBD-001
      file_tbd: TBD-002
      key_columns: [ORGANIZATION_CODE, ITEM_NUMBER]
      columns:
        - {name: TRANSACTION_TYPE, required: true, type: string, tbd: TBD-007}
        - {name: BATCH_ID, required: true, type: string, tbd: TBD-007}
        - {name: ORGANIZATION_CODE, required: true, type: string, tbd: TBD-003}
        - {name: ITEM_NUMBER, required: true, type: string, max_length: 40, tbd: TBD-005}
        - {name: DESCRIPTION, required: true, type: string, max_length: 240, tbd: TBD-005}
        - {name: LONG_DESCRIPTION, required: false, type: string, max_length: 4000, tbd: TBD-005}
        - {name: PRIMARY_UOM_NAME, required: true, type: string, tbd: TBD-003}
        - {name: ITEM_CLASS_NAME, required: true, type: string, tbd: TBD-003}
        - {name: USER_ITEM_TYPE, required: true, type: string, tbd: TBD-003}
        - {name: INVENTORY_ITEM_STATUS_CODE, required: true, type: string, tbd: TBD-003}
        - {name: START_DATE_ACTIVE, required: false, type: date, tbd: TBD-009}
        - {name: END_DATE_ACTIVE, required: false, type: date, tbd: TBD-009}
        - {name: LIST_PRICE_PER_UNIT, required: false, type: number, tbd: TBD-003}
        - {name: UNIT_WEIGHT, required: false, type: number, tbd: TBD-003}
        - {name: WEIGHT_UOM_CODE, required: false, type: string, tbd: TBD-003}
        - {name: INVENTORY_ITEM_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: STOCK_ENABLED_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: MTL_TRANSACTIONS_ENABLED_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: PURCHASING_ITEM_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: CUSTOMER_ORDER_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: SHIPPABLE_ITEM_FLAG, required: false, type: flag, tbd: TBD-010}
        - {name: SOURCE_SYSTEM_CODE, required: false, type: string, tbd: TBD-011}
        - {name: SOURCE_SYSTEM_REFERENCE, required: false, type: string, tbd: TBD-011}
    - id: TAB-2
      name: EgpItemCategoriesInterface
      file: EgpItemCategoriesInterface.csv
      interface_table: EGP_ITEM_CATEGORIES_INTERFACE
      required: false
      required_tbd: TBD-004
      in_scope: true
      tbd: TBD-006
      file_tbd: TBD-002
      key_columns: [ORGANIZATION_CODE, ITEM_NUMBER, CATEGORY_SET_NAME]
      columns:
        - {name: TRANSACTION_TYPE, required: true, type: string, tbd: TBD-007}
        - {name: BATCH_ID, required: true, type: string, tbd: TBD-007}
        - {name: ORGANIZATION_CODE, required: true, type: string, tbd: TBD-006}
        - {name: ITEM_NUMBER, required: true, type: string, max_length: 40, tbd: TBD-006}
        - {name: CATEGORY_SET_NAME, required: true, type: string, tbd: TBD-006}
        - {name: CATEGORY_NAME, required: true, type: string, tbd: TBD-018}
  staging:
    file: staging_items.csv
    purpose: >-
      Non-FBDI working file written by the transformer. It holds the main tab columns plus carry fields so that
      validation can run checks that need data outside the FBDI tabs (parent-child, source row accounting).
    carry_fields:
      - {name: SOURCE_ROW_NUMBER, generated: true, note: "1-based data row index in the Source CSV (Excel row = index + 1)."}
      - {name: PARENT_ITEM_NUMBER, source: PARENT_ITEM_NUMBER, rules: [TR-001, TR-002]}
  other_tabs_out_of_scope:
    - {name: "Item revisions, attachments, UDAs, supplier or cross-reference associations, structures", tbd: TBD-019}
```

## Mapping

Every target column of every in-scope tab has exactly one mapping row. A mapping row has exactly one of
`source` (a source column, or a list of source columns for derived values) or `constant`. `rules` is the ordered
pipeline of rule IDs (section Transform) applied to the source value. Rule IDs must exist.

```yaml
mapping:
  # ---- TAB-1 EgpSystemItemsInterface -------------------------------------------------------
  - {id: M-001, tab: EgpSystemItemsInterface, target: TRANSACTION_TYPE, constant: "CREATE", notes: "Load as new items. Value TBD.", tbd: TBD-007}
  - {id: M-002, tab: EgpSystemItemsInterface, target: BATCH_ID, constant: "${BATCH_ID}", notes: "Runtime parameter BATCH_ID.", tbd: TBD-007}
  - {id: M-003, tab: EgpSystemItemsInterface, target: ORGANIZATION_CODE, source: ORGANIZATION_CODE, rules: [TR-007], notes: "EBS org code to Fusion org code (LK-ORG)."}
  - {id: M-004, tab: EgpSystemItemsInterface, target: ITEM_NUMBER, source: SEGMENT1, rules: [TR-001, TR-002], notes: "Trim and upper-case. Business key part."}
  - {id: M-005, tab: EgpSystemItemsInterface, target: DESCRIPTION, source: DESCRIPTION, rules: [TR-001, TR-003], notes: "Trim then collapse internal whitespace and line breaks."}
  - {id: M-006, tab: EgpSystemItemsInterface, target: LONG_DESCRIPTION, source: LONG_DESCRIPTION, rules: [TR-001, TR-003, TR-012], notes: "Falls back to DESCRIPTION when blank. Uses DESCRIPTION computed by M-005 (mapping order matters)."}
  - {id: M-007, tab: EgpSystemItemsInterface, target: PRIMARY_UOM_NAME, source: PRIMARY_UOM_CODE, rules: [TR-004], notes: "EBS UOM code to Fusion UOM (LK-UOM). Fusion column name TBD."}
  - {id: M-008, tab: EgpSystemItemsInterface, target: ITEM_CLASS_NAME, source: ITEM_CLASS_CODE, rules: [TR-005], notes: "EBS item class to Fusion item class (LK-ITEM-CLASS). Retired classes map to blank."}
  - {id: M-009, tab: EgpSystemItemsInterface, target: USER_ITEM_TYPE, source: ITEM_TYPE, rules: [TR-008], notes: "EBS item type to Fusion item type (LK-ITEM-TYPE). Fusion column name TBD."}
  - {id: M-010, tab: EgpSystemItemsInterface, target: INVENTORY_ITEM_STATUS_CODE, source: INVENTORY_ITEM_STATUS_CODE, rules: [TR-006], notes: "EBS status to Fusion status (LK-STATUS)."}
  - {id: M-011, tab: EgpSystemItemsInterface, target: START_DATE_ACTIVE, source: START_DATE_ACTIVE, rules: [TR-001, TR-011], notes: "Normalize to the target date format."}
  - {id: M-012, tab: EgpSystemItemsInterface, target: END_DATE_ACTIVE, source: END_DATE_ACTIVE, rules: [TR-001, TR-011], notes: "Normalize to the target date format. Blank stays blank."}
  - {id: M-013, tab: EgpSystemItemsInterface, target: LIST_PRICE_PER_UNIT, source: LIST_PRICE_PER_UNIT, rules: [TR-001], notes: "Numeric text passes through. Range is checked by validation."}
  - {id: M-014, tab: EgpSystemItemsInterface, target: UNIT_WEIGHT, source: UNIT_WEIGHT, rules: [TR-001], notes: "Numeric text passes through. Range is checked by validation."}
  - {id: M-015, tab: EgpSystemItemsInterface, target: WEIGHT_UOM_CODE, source: WEIGHT_UOM_CODE, rules: [TR-004], notes: "Same UOM conversion as the primary UOM."}
  - {id: M-016, tab: EgpSystemItemsInterface, target: INVENTORY_ITEM_FLAG, source: INVENTORY_ITEM_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-017, tab: EgpSystemItemsInterface, target: STOCK_ENABLED_FLAG, source: STOCK_ENABLED_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-018, tab: EgpSystemItemsInterface, target: MTL_TRANSACTIONS_ENABLED_FLAG, source: MTL_TRANSACTIONS_ENABLED_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-019, tab: EgpSystemItemsInterface, target: PURCHASING_ITEM_FLAG, source: PURCHASING_ITEM_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-020, tab: EgpSystemItemsInterface, target: CUSTOMER_ORDER_FLAG, source: CUSTOMER_ORDER_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-021, tab: EgpSystemItemsInterface, target: SHIPPABLE_ITEM_FLAG, source: SHIPPABLE_ITEM_FLAG, rules: [TR-001, TR-002, TR-010, TR-009], notes: "Default N when blank, then restrict to Y or N."}
  - {id: M-022, tab: EgpSystemItemsInterface, target: SOURCE_SYSTEM_CODE, constant: "EBS_R12", notes: "Constant identifying the legacy system. Value TBD.", tbd: TBD-011}
  - {id: M-023, tab: EgpSystemItemsInterface, target: SOURCE_SYSTEM_REFERENCE, source: [ORGANIZATION_CODE, INVENTORY_ITEM_ID], rules: [TR-014], notes: "Derived: ORGANIZATION_CODE-INVENTORY_ITEM_ID.", tbd: TBD-011}
  # ---- TAB-2 EgpItemCategoriesInterface ---------------------------------------------------
  - {id: M-101, tab: EgpItemCategoriesInterface, target: TRANSACTION_TYPE, constant: "CREATE", notes: "Value TBD.", tbd: TBD-007}
  - {id: M-102, tab: EgpItemCategoriesInterface, target: BATCH_ID, constant: "${BATCH_ID}", notes: "Same batch as TAB-1.", tbd: TBD-007}
  - {id: M-103, tab: EgpItemCategoriesInterface, target: ORGANIZATION_CODE, source: ORGANIZATION_CODE, rules: [TR-007], notes: "Same conversion as M-003."}
  - {id: M-104, tab: EgpItemCategoriesInterface, target: ITEM_NUMBER, source: SEGMENT1, rules: [TR-001, TR-002], notes: "Same normalization as M-004."}
  - {id: M-105, tab: EgpItemCategoriesInterface, target: CATEGORY_SET_NAME, constant: "Inventory Category", notes: "Placeholder category set name. Confirm with the Fusion configuration.", tbd: TBD-006}
  - {id: M-106, tab: EgpItemCategoriesInterface, target: CATEGORY_NAME, source: ITEM_CLASS_CODE, rules: [TR-005], notes: "Item class is reused as the category. Business decision to confirm.", tbd: TBD-018}
```

## Transform

Rule types come from the capstone catalog: `trim`, `uppercase`, `lowercase`, `map`, `date`, `digits_only`,
`concat`, `default`, `conditional`, `lookup`, `regex_replace`. Rule IDs are unique and must appear in the
execution log and in the transformed output trace. Every rule has `logic` and at least one `expected` example.
For multi-field rules `input` is a mapping of field name to value. Reference scopes in `conditional`:
`current` (value in the pipeline), `source` (raw source column), `target` (target column already computed
earlier in the mapping order).

```yaml
transform:
  lookups:
    - {id: LK-UOM, sheet: UOM_MAP, key_column: UOM_CODE, value_column: FUSION_UOM_CODE, trim: true, ignore_case: true, blank_value_is_unmapped: true, tbd: TBD-008}
    - {id: LK-ITEM-CLASS, sheet: ITEM_CLASS_MAP, key_column: ITEM_CLASS_CODE, value_column: FUSION_ITEM_CLASS, trim: true, ignore_case: true, blank_value_is_unmapped: true, tbd: TBD-008}
    - {id: LK-STATUS, sheet: STATUS_MAP, key_column: EBS_STATUS_CODE, value_column: FUSION_STATUS, active_column: IS_ACTIVE, trim: true, ignore_case: true, blank_value_is_unmapped: true, tbd: TBD-008}
    - {id: LK-ORG, sheet: ORG_CODES, key_column: EBS_ORG_CODE, value_column: FUSION_ORG_CODE, trim: true, ignore_case: true, blank_value_is_unmapped: true, tbd: TBD-008}
    - {id: LK-ITEM-TYPE, sheet: ITEM_TYPE_MAP, key_column: EBS_ITEM_TYPE, value_column: FUSION_ITEM_TYPE, trim: true, ignore_case: true, blank_value_is_unmapped: true, tbd: TBD-008}

  rules:
    - id: TR-001
      type: trim
      params: {}
      logic: "Remove leading and trailing whitespace (space, tab, line break). Whitespace-only input becomes an empty string."
      expected:
        - {input: " mr-wpe-5003 ", output: "mr-wpe-5003"}
        - {input: "   ", output: ""}
        - {input: "\t", output: ""}
    - id: TR-002
      type: uppercase
      params: {}
      logic: "Convert to upper case for code standardization."
      expected:
        - {input: "mr-wpe-5003", output: "MR-WPE-5003"}
        - {input: "", output: ""}
    - id: TR-003
      type: regex_replace
      params: {pattern: '\s+', replacement: " ", flags: ""}
      logic: "Collapse any run of whitespace, including tabs and embedded line breaks, to a single space."
      expected:
        - {input: "Hex nut M12,   zinc  plated", output: "Hex nut M12, zinc plated"}
        - {input: "Label holder\nsecond line of text", output: "Label holder second line of text"}
    - id: TR-004
      type: lookup
      params: {lookup: LK-UOM, on_unknown: blank}
      logic: "Convert the EBS UOM code to the Fusion UOM through LK-UOM (trim and ignore case). Unknown or blank codes become blank and are logged as UNMAPPED."
      expected:
        - {input: "EA", output: "Ea"}
        - {input: " ea ", output: "Ea"}
        - {input: "EACH", output: ""}
        - {input: "", output: ""}
    - id: TR-005
      type: lookup
      params: {lookup: LK-ITEM-CLASS, on_unknown: blank}
      logic: "Convert the EBS item class to the Fusion item class through LK-ITEM-CLASS. Unknown, blank and retired classes (blank Fusion value) become blank and are logged as UNMAPPED."
      expected:
        - {input: "ELEC-COMP", output: "Electronic Components"}
        - {input: " mro-sup ", output: "MRO Supplies"}
        - {input: "OBS-CLASS", output: ""}
        - {input: "ZZ-999", output: ""}
    - id: TR-006
      type: lookup
      params: {lookup: LK-STATUS, on_unknown: blank}
      logic: "Convert the EBS status to the Fusion status through LK-STATUS. Unknown statuses become blank."
      expected:
        - {input: "Active", output: "Active"}
        - {input: "Prototype", output: "Pending"}
        - {input: "Obsolete", output: "Inactive"}
        - {input: "XYZ", output: ""}
    - id: TR-007
      type: lookup
      params: {lookup: LK-ORG, on_unknown: blank}
      logic: "Convert the EBS organization code to the Fusion organization code through LK-ORG. Unknown codes become blank."
      expected:
        - {input: "IO1", output: "SEA"}
        - {input: "MST", output: "MST"}
        - {input: "ZZ9", output: ""}
    - id: TR-008
      type: lookup
      params: {lookup: LK-ITEM-TYPE, on_unknown: blank}
      logic: "Convert the EBS item type to the Fusion item type through LK-ITEM-TYPE. Unknown types become blank."
      expected:
        - {input: "P", output: "Purchased Item"}
        - {input: "MDL", output: "Model"}
        - {input: "ZZ", output: ""}
    - id: TR-009
      type: map
      params: {values: {"Y": "Y", "N": "N"}, on_unknown: blank}
      logic: "Controlled conversion of the flag value. Anything other than Y or N becomes blank so that validation reports it."
      expected:
        - {input: "Y", output: "Y"}
        - {input: "N", output: "N"}
        - {input: "X", output: ""}
    - id: TR-010
      type: default
      params: {value: "N", when: blank}
      logic: "Replace a blank value with the configured default N."
      expected:
        - {input: "", output: "N"}
        - {input: "Y", output: "Y"}
    - id: TR-011
      type: date
      params: {input_formats: ["YYYY-MM-DD", "MM/DD/YYYY"], output_format: "YYYY/MM/DD", on_invalid: blank, tbd: TBD-009}
      logic: "Parse the date with the first matching input format and write it in the target format. Blank stays blank. Unparseable text becomes blank and is logged."
      expected:
        - {input: "2015-01-05", output: "2015/01/05"}
        - {input: "09/25/2026", output: "2026/09/25"}
        - {input: "", output: ""}
        - {input: "not a date", output: ""}
    - id: TR-012
      type: conditional
      params:
        when: {scope: current, op: blank}
        then: {scope: target, field: DESCRIPTION}
        else: {scope: current}
      logic: "If the current LONG_DESCRIPTION is blank use the already computed DESCRIPTION, otherwise keep the current value."
      expected:
        - {input: {current: "", DESCRIPTION: "Cap 100nF"}, output: "Cap 100nF"}
        - {input: {current: "Ceramic capacitor", DESCRIPTION: "Cap 100nF"}, output: "Ceramic capacitor"}
    - id: TR-013
      type: digits_only
      params: {}
      logic: "Remove every character that is not 0 to 9."
      expected:
        - {input: "(800) 555-1212", output: "8005551212"}
        - {input: "100001", output: "100001"}
    - id: TR-014
      type: concat
      params:
        parts:
          - {field: ORGANIZATION_CODE, rules: [TR-001, TR-002]}
          - {literal: "-"}
          - {field: INVENTORY_ITEM_ID, rules: [TR-013]}
      logic: "Build the source-system reference as upper-cased source org code, a hyphen and the numeric EBS inventory item id."
      expected:
        - {input: {ORGANIZATION_CODE: "io1 ", INVENTORY_ITEM_ID: "100001"}, output: "IO1-100001"}

  exclusions:
    - id: EX-001
      type: exact_duplicate
      params: {compare: all_source_columns, keep: first}
      logic: "A source row whose 24 raw column values are identical to an earlier row is excluded from the load and counted as excluded in reconciliation."
      expected:
        - {excluded_excel_rows: [43, 44], kept_excel_rows: [4, 19]}
    - id: EX-002
      type: inactive_status
      params: {lookup: LK-STATUS, active_column: IS_ACTIVE, exclude_when: "N"}
      logic: "A source row whose status maps to IS_ACTIVE = N (Inactive, Obsolete) is out of migration scope and counted as excluded. Business confirmation required."
      tbd: TBD-016
      expected:
        - {excluded_excel_rows: [76, 77, 78, 79, 80]}
```

## Validate

Validation runs on the transformed FBDI tab files (and the staging file where stated), never on the raw source.
Each rule has an ID of the form `VAL-<layer>-nnn` where the layer letter is F (format), B (business),
C (completeness), U (uniqueness) or R (reconciliation). Severity is `ERROR` (blocks packaging) or `WARNING`.
`detects` lists the injected issue types (Sub-Task 1 `INJECTED_ISSUES` sheet) the rule must catch.
Check types: `required`, `required_if`, `max_length`, `regex`, `numeric`, `range`, `date_format`, `date_order`,
`allowed_values`, `allowed_from_lookup`, `casing`, `unique`, `exists_in`, `parent_exists`, `active_end_date`,
`completeness_ratio`, `reconcile`.

```yaml
validate:
  keep_policy_for_duplicates: first
  rules:
    # ---- Layer 1: format ---------------------------------------------------------------
    - id: VAL-F-001
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: max_length, field: ITEM_NUMBER, max: 40}
      logic: "ITEM_NUMBER length must not exceed 40 characters."
      expected: "Length 40 passes. Length above 40 fails."
      detects: [BOUNDARY_ITEM_NUMBER_MIN, BOUNDARY_ITEM_NUMBER_MAX]
      tbd: TBD-017
    - id: VAL-F-002
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: regex, field: ITEM_NUMBER, pattern: '^[A-Z0-9][A-Z0-9._-]*$'}
      logic: "ITEM_NUMBER contains only upper-case letters, digits, dot, underscore and hyphen, starting with a letter or digit."
      expected: "EL-RES-1001 passes. A value containing a space or lower case fails."
      detects: []
      tbd: TBD-017
    - id: VAL-F-003
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: max_length, field: DESCRIPTION, max: 240}
      logic: "DESCRIPTION length must not exceed 240 characters."
      expected: "240 characters passes. 241 characters fails."
      detects: [BOUNDARY_DESC_240, BOUNDARY_DESC_OVER]
      tbd: TBD-017
    - id: VAL-F-004
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: max_length, field: LONG_DESCRIPTION, max: 4000}
      logic: "LONG_DESCRIPTION length must not exceed 4000 characters."
      expected: "2000 characters passes."
      detects: [BOUNDARY_LONG_DESC_2000]
      tbd: TBD-017
    - id: VAL-F-005
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: numeric, field: LIST_PRICE_PER_UNIT}
      logic: "LIST_PRICE_PER_UNIT is blank or a decimal number."
      expected: "0.02 passes. abc fails."
      detects: []
    - id: VAL-F-006
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: numeric, field: UNIT_WEIGHT}
      logic: "UNIT_WEIGHT is blank or a decimal number."
      expected: "0.001 passes. abc fails."
      detects: []
    - id: VAL-F-007
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: date_format, field: START_DATE_ACTIVE, format: "YYYY/MM/DD"}
      logic: "START_DATE_ACTIVE is blank or a valid date in the target format."
      expected: "2015/01/05 passes. 2015-01-05 or 2015/13/40 fails."
      detects: []
      tbd: TBD-009
    - id: VAL-F-008
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: date_format, field: END_DATE_ACTIVE, format: "YYYY/MM/DD"}
      logic: "END_DATE_ACTIVE is blank or a valid date in the target format."
      expected: "Blank passes. 2020/06/30 passes. 30-06-2020 fails."
      detects: []
      tbd: TBD-009
    - id: VAL-F-009
      layer: format
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_values, fields: [INVENTORY_ITEM_FLAG, STOCK_ENABLED_FLAG, MTL_TRANSACTIONS_ENABLED_FLAG, PURCHASING_ITEM_FLAG, CUSTOMER_ORDER_FLAG, SHIPPABLE_ITEM_FLAG], values: ["Y", "N"]}
      logic: "Each flag column is Y or N."
      expected: "Y and N pass. Blank or X fails."
      detects: []
      tbd: TBD-010
    - id: VAL-F-010
      layer: format
      severity: WARNING
      tab: EgpSystemItemsInterface
      check: {type: casing, field: DESCRIPTION, flag: all_upper_or_all_lower}
      logic: "DESCRIPTION written entirely in upper case or entirely in lower case (at least 4 letters) is flagged for review."
      expected: "Mixed case passes. CERAMIC CAPACITOR 100NF 50V gives a warning."
      detects: [DESC_CASING]

    - id: VAL-F-011
      layer: format
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: max_length, field: ITEM_NUMBER, max: 40}
      logic: "ITEM_NUMBER length in the category tab must not exceed 40 characters."
      expected: "Length 40 passes. Length above 40 fails."
      detects: []
      tbd: TBD-017

    # ---- Layer 2: business -------------------------------------------------------------
    - id: VAL-B-001
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: range, field: LIST_PRICE_PER_UNIT, min: 0, max: 9999999.99}
      logic: "LIST_PRICE_PER_UNIT is between 0 and 9999999.99 inclusive."
      expected: "0 and 9999999.99 pass. Negative fails."
      detects: [NEGATIVE_PRICE, BOUNDARY_ZERO_VALUES, BOUNDARY_MAX_VALUES]
      tbd: TBD-017
    - id: VAL-B-002
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: range, field: UNIT_WEIGHT, min: 0, max: 99999.999}
      logic: "UNIT_WEIGHT is between 0 and 99999.999 inclusive."
      expected: "0 and 99999.999 pass. Negative or above the maximum fails."
      detects: [BOUNDARY_ZERO_VALUES, BOUNDARY_MAX_VALUES]
      tbd: TBD-017
    - id: VAL-B-003
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: date_order, start: START_DATE_ACTIVE, end: END_DATE_ACTIVE}
      logic: "END_DATE_ACTIVE must not be earlier than START_DATE_ACTIVE."
      expected: "Equal or later end date passes. Earlier end date fails."
      detects: [BAD_DATE_RANGE]
    - id: VAL-B-004
      layer: business
      severity: WARNING
      tab: EgpSystemItemsInterface
      check: {type: active_end_date, status_field: INVENTORY_ITEM_STATUS_CODE, end_field: END_DATE_ACTIVE, active_values: ["Active", "Pending"], as_of: "${AS_OF}"}
      logic: "An item with an active status and an end date before the AS_OF date is flagged for review."
      expected: "Active item with end date 2022/01/31 gives a warning."
      detects: [INACTIVE_END_DATE]
    - id: VAL-B-005
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_from_lookup, fields: [PRIMARY_UOM_NAME, WEIGHT_UOM_CODE], lookup: LK-UOM, allow_blank: true}
      logic: "UOM values are Fusion UOM values from LK-UOM. A blank value is handled by the completeness rules."
      expected: "Ea passes. A value not in the lookup fails."
      detects: [INVALID_UOM, UOM_CASE_VARIANT]
      tbd: TBD-008
    - id: VAL-B-006
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_from_lookup, fields: [ITEM_CLASS_NAME], lookup: LK-ITEM-CLASS, allow_blank: true}
      logic: "ITEM_CLASS_NAME is an active Fusion item class from LK-ITEM-CLASS."
      expected: "Electronic Components passes. Unknown value fails."
      detects: [INVALID_ITEM_CLASS, RETIRED_ITEM_CLASS, ITEM_CLASS_CASE_VARIANT]
      tbd: TBD-008
    - id: VAL-B-007
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_from_lookup, fields: [INVENTORY_ITEM_STATUS_CODE], lookup: LK-STATUS, allow_blank: true}
      logic: "INVENTORY_ITEM_STATUS_CODE is a Fusion status from LK-STATUS."
      expected: "Active passes. Unknown value fails."
      detects: [UNKNOWN_STATUS]
      tbd: TBD-008
    - id: VAL-B-008
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_from_lookup, fields: [ORGANIZATION_CODE], lookup: LK-ORG, allow_blank: true}
      logic: "ORGANIZATION_CODE is a Fusion organization code from LK-ORG."
      expected: "SEA passes. Unknown value fails."
      detects: [UNKNOWN_ORG]
      tbd: TBD-008
    - id: VAL-B-009
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: allowed_from_lookup, fields: [USER_ITEM_TYPE], lookup: LK-ITEM-TYPE, allow_blank: true}
      logic: "USER_ITEM_TYPE is a Fusion item type from LK-ITEM-TYPE."
      expected: "Purchased Item passes. Unknown value fails."
      detects: [INVALID_ITEM_TYPE]
      tbd: TBD-008
    - id: VAL-B-010
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: parent_exists, source: staging, field: PARENT_ITEM_NUMBER, key_fields: [ORGANIZATION_CODE, ITEM_NUMBER]}
      logic: "When PARENT_ITEM_NUMBER is not blank, an item with that item number must exist in the same organization in the load."
      expected: "FG-PUMP-8000-A with parent FG-PUMP-8000 passes. FG-PUMP-9999-A with parent FG-PUMP-9999 fails."
      detects: [CHILD_ITEM_VALID, ORPHAN_CHILD]
      tbd: TBD-015
    - id: VAL-B-011
      layer: business
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required_if, field: WEIGHT_UOM_CODE, if_not_blank: UNIT_WEIGHT}
      logic: "WEIGHT_UOM_CODE is required whenever UNIT_WEIGHT is populated."
      expected: "Weight 0.001 with KG mapped to Kg passes. Weight without UOM fails."
      detects: []
    - id: VAL-B-012
      layer: business
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: exists_in, fields: [ORGANIZATION_CODE, ITEM_NUMBER], ref_tab: EgpSystemItemsInterface, ref_fields: [ORGANIZATION_CODE, ITEM_NUMBER]}
      logic: "Every category row references an item that exists in the main tab."
      expected: "A category row for a loaded item passes. A category row without a main tab item fails."
      detects: []

    - id: VAL-B-013
      layer: business
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: allowed_from_lookup, fields: [ORGANIZATION_CODE], lookup: LK-ORG, allow_blank: true}
      logic: "Category tab ORGANIZATION_CODE is a Fusion organization code from LK-ORG."
      expected: "SEA passes. Unknown value fails."
      detects: []
      tbd: TBD-008
    - id: VAL-B-014
      layer: business
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: allowed_from_lookup, fields: [CATEGORY_NAME], lookup: LK-ITEM-CLASS, allow_blank: true}
      logic: "CATEGORY_NAME is an active Fusion item class from LK-ITEM-CLASS (item class is reused as category)."
      expected: "Electronic Components passes. Unknown value fails."
      detects: [INVALID_ITEM_CLASS, RETIRED_ITEM_CLASS]
      tbd: TBD-018

    # ---- Layer 3: completeness ---------------------------------------------------------
    - id: VAL-C-001
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [ORGANIZATION_CODE, ITEM_NUMBER]}
      logic: "The business key columns are populated."
      expected: "Blank Fusion organization (unknown EBS org) or blank item number fails."
      detects: [UNKNOWN_ORG]
    - id: VAL-C-002
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [DESCRIPTION]}
      logic: "DESCRIPTION is populated after trimming."
      expected: "Empty, spaces-only and tab-only source descriptions fail."
      detects: [BLANK_DESCRIPTION]
    - id: VAL-C-003
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [PRIMARY_UOM_NAME]}
      logic: "PRIMARY_UOM_NAME is populated. Unknown and blank source UOM codes arrive blank from TR-004."
      expected: "EACH, XX, PCS and blank source UOM fail."
      detects: [INVALID_UOM]
    - id: VAL-C-004
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [ITEM_CLASS_NAME]}
      logic: "ITEM_CLASS_NAME is populated. Unknown, blank and retired source classes arrive blank from TR-005."
      expected: "ZZ-999, UNKNOWN, blank and OBS-CLASS fail."
      detects: [INVALID_ITEM_CLASS, BLANK_ITEM_CLASS, RETIRED_ITEM_CLASS]
    - id: VAL-C-005
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [INVENTORY_ITEM_STATUS_CODE]}
      logic: "INVENTORY_ITEM_STATUS_CODE is populated. Unknown source statuses arrive blank from TR-006."
      expected: "Source status XYZ fails."
      detects: [UNKNOWN_STATUS]
    - id: VAL-C-006
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [USER_ITEM_TYPE]}
      logic: "USER_ITEM_TYPE is populated. Unknown source item types arrive blank from TR-008."
      expected: "Source item type ZZ fails."
      detects: [INVALID_ITEM_TYPE]
    - id: VAL-C-007
      layer: completeness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: required, fields: [TRANSACTION_TYPE, BATCH_ID]}
      logic: "Control columns are populated on every row."
      expected: "Every transformed row has CREATE and the batch id."
      detects: []
    - id: VAL-C-008
      layer: completeness
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: required, fields: [TRANSACTION_TYPE, BATCH_ID, ORGANIZATION_CODE, ITEM_NUMBER, CATEGORY_SET_NAME, CATEGORY_NAME]}
      logic: "All required category columns are populated."
      expected: "A category row with a blank CATEGORY_NAME (unmapped item class) fails."
      detects: [INVALID_ITEM_CLASS, BLANK_ITEM_CLASS, RETIRED_ITEM_CLASS]
      tbd: TBD-006
    - id: VAL-C-009
      layer: completeness
      severity: WARNING
      tab: EgpSystemItemsInterface
      check: {type: completeness_ratio, min: 0.99}
      logic: "Share of required cells that are populated across the main tab is at least 99 percent."
      expected: "Ratio is reported in the summary. Below 0.99 gives a warning."
      detects: []

    # ---- Layer 4: uniqueness -----------------------------------------------------------
    - id: VAL-U-001
      layer: uniqueness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: unique, fields: [ORGANIZATION_CODE, ITEM_NUMBER]}
      logic: "ORGANIZATION_CODE plus ITEM_NUMBER is unique in the main tab. The first occurrence is kept, later ones are rejected."
      expected: "Same item in different organizations passes. Same item twice in one organization fails (case and whitespace variants included)."
      detects: [DUP_BUSINESS_KEY, MULTI_ORG_VALID]
    - id: VAL-U-002
      layer: uniqueness
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: unique, fields: [SOURCE_SYSTEM_REFERENCE]}
      logic: "SOURCE_SYSTEM_REFERENCE is unique in the main tab."
      expected: "Each EBS inventory item id and organization appears once after exact duplicates are excluded."
      detects: [DUP_EXACT]
      tbd: TBD-011
    - id: VAL-U-003
      layer: uniqueness
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: unique, fields: [ORGANIZATION_CODE, ITEM_NUMBER, CATEGORY_SET_NAME]}
      logic: "An item has at most one category per category set in the category tab."
      expected: "A repeated key fails."
      detects: [DUP_BUSINESS_KEY]

    # ---- Reconciliation ----------------------------------------------------------------
    - id: VAL-R-001
      layer: reconciliation
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: reconcile, kind: source_total}
      logic: "Source rows = accepted + rejected + excluded."
      expected: "The equation holds for the sample: 96 source rows."
      detects: [DUP_EXACT, INACTIVE_STATUS]
    - id: VAL-R-002
      layer: reconciliation
      severity: ERROR
      tab: EgpSystemItemsInterface
      check: {type: reconcile, kind: tab_count}
      logic: "Rows in the main tab = source rows - excluded rows."
      expected: "Main tab row count equals source minus the EX-001 and EX-002 rows."
      detects: []
    - id: VAL-R-003
      layer: reconciliation
      severity: ERROR
      tab: EgpItemCategoriesInterface
      check: {type: reconcile, kind: tab_count_equals, other_tab: EgpSystemItemsInterface}
      logic: "Category tab row count equals main tab row count (one category row per item)."
      expected: "Both tabs hold the same number of rows."
      detects: []
      tbd: TBD-006
```

## Package

```yaml
package:
  tbd: TBD-013
  zip:
    name_pattern: "InventoryItemImport_{RUN_ID}.zip"
    root: flat
    tbd: TBD-013
  files:
    - {tab: EgpSystemItemsInterface, file: EgpSystemItemsInterface.csv, required: true, tbd: TBD-002}
    - {tab: EgpItemCategoriesInterface, file: EgpItemCategoriesInterface.csv, required: false, tbd: TBD-002}
  csv:
    encoding: utf-8
    delimiter: ","
    quote_char: '"'
    line_ending: CRLF
    header_row_in_intermediate_output: true
    header_row_in_package: false
    column_order: from_target_tab
    tbd: TBD-012
  manifest:
    file: manifest.xml
    format: xml
    required_elements: [object, run_id, created_utc, source_row_count, files]
    file_entry_attributes: [name, tab, row_count, sha256]
    tbd: TBD-013
  preconditions:
    - {id: PKG-007, text: "No unresolved ERROR validation result.", automated: true}
    - {id: PKG-008, text: "Business stakeholder sign-off is recorded before packaging (manual gate, documented evidence).", automated: false}
  checks:
    - {id: PKG-001, text: "ZIP opens and is not corrupted."}
    - {id: PKG-002, text: "Every required file listed in package.files is present and no unexpected file exists."}
    - {id: PKG-003, text: "CSV columns and column order match the target tab definition."}
    - {id: PKG-004, text: "Files are UTF-8 and special characters survive (unicode, quotes, commas, embedded line breaks)."}
    - {id: PKG-005, text: "Packaged row counts equal transformed row counts minus rejected rows and match the manifest."}
    - {id: PKG-006, text: "manifest.xml is well-formed and lists every file with name, tab, row count and sha256."}
  optional_upload:
    note: "Documented only. Not executed (no Fusion instance in the capstone)."
    import_process: "Load Interface File for Import, then Import Items (job names TBD)."
    ucm_account: TBD
    tbd: TBD-014
```

## Traceability

Requirement to rule to test case. Rule IDs are `TR-*` (transform), `EX-*` (exclusion), `VAL-*` (validation) and
`PKG-*` (packaging). Test cases are listed in the second table. Planned test files are created in Sub-Tasks 3 to 5.

| Requirement | Rules | Test Cases |
|---|---|---|
| REQ-001 | TR-001, TR-002, VAL-F-001, VAL-F-002, VAL-C-001, VAL-U-001 | TC-T01, TC-T03, TC-T09, TC-V01, TC-V02, TC-V03, TC-V05, TC-V10, TC-V11 |
| REQ-002 | TR-001, TR-003, TR-012, VAL-F-003, VAL-F-004, VAL-F-010, VAL-C-002 | TC-T02, TC-T03, TC-T10, TC-T13, TC-V02, TC-V03, TC-V08 |
| REQ-003 | TR-004, VAL-B-005, VAL-B-011, VAL-C-003 | TC-T04, TC-T06, TC-V02, TC-V04 |
| REQ-004 | TR-005, VAL-B-006, VAL-C-004 | TC-T04, TC-T05, TC-V02, TC-V04 |
| REQ-005 | TR-006, EX-002, VAL-B-004, VAL-B-007, VAL-C-005 | TC-T04, TC-T15, TC-V02, TC-V04, TC-V07 |
| REQ-006 | TR-007, VAL-B-008 | TC-T04, TC-V04 |
| REQ-007 | TR-008, VAL-B-009, VAL-C-006 | TC-T04, TC-V02, TC-V04 |
| REQ-008 | TR-011, VAL-F-007, VAL-F-008, VAL-B-003 | TC-T11, TC-V07, TC-V11 |
| REQ-009 | VAL-F-005, VAL-F-006, VAL-B-001, VAL-B-002 | TC-T03, TC-V03 |
| REQ-010 | TR-009, TR-010, VAL-F-009 | TC-T12, TC-V11 |
| REQ-011 | EX-001, VAL-U-001 | TC-T07, TC-V05 |
| REQ-012 | VAL-B-010 | TC-T08, TC-V06 |
| REQ-013 | TR-013, TR-014, VAL-U-002 | TC-T14, TC-V05 |
| REQ-014 | VAL-R-001, VAL-R-002, VAL-C-009 | TC-V09, TC-V13 |
| REQ-015 | VAL-C-007, PKG-001, PKG-002, PKG-003, PKG-004, PKG-005, PKG-006, PKG-007, PKG-008 | TC-P01, TC-P02, TC-P03, TC-P04, TC-S01 |
| REQ-016 | VAL-B-012, VAL-B-013, VAL-B-014, VAL-C-008, VAL-F-011, VAL-U-003, VAL-R-003 | TC-T16, TC-V12 |

| Test Case | Category | Stage | Data Reference | Planned File |
|---|---|---|---|---|
| TC-T01 | normal | transformation | Rows 2, 10, 48, 58 to 61: trim and upper-case of item number and description | tests/transformation_tests/test_transform_inventory.py |
| TC-T02 | blank | transformation | Rows 49 to 53: empty, spaces and tab descriptions; row 64 blank UOM; row 69 blank class | tests/transformation_tests/test_transform_inventory.py |
| TC-T03 | boundary | transformation | Rows 83 to 90: item number length 1 and 40, description 240 and 241, zero and maximum price and weight | tests/transformation_tests/test_transform_inventory.py |
| TC-T04 | unknown_code | transformation | Rows 62, 63, 65, 67, 68, 73, 74, 75: unknown UOM, class, status, org, item type map to blank | tests/transformation_tests/test_transform_inventory.py |
| TC-T05 | unknown_code | transformation | Rows 70, 71: retired item class OBS-CLASS maps to blank | tests/transformation_tests/test_transform_inventory.py |
| TC-T06 | normal | transformation | Rows 66, 72: case and whitespace variants of UOM and item class resolve | tests/transformation_tests/test_transform_inventory.py |
| TC-T07 | duplicate | transformation | Rows 43, 44 excluded (EX-001); rows 45 to 48 keep the same business key | tests/transformation_tests/test_transform_inventory.py |
| TC-T08 | parent_child | transformation | Rows 94 to 97: PARENT_ITEM_NUMBER carried to staging | tests/transformation_tests/test_transform_inventory.py |
| TC-T09 | golden | transformation | GOLDEN_RECORDS rows 2, 10, 16, 17, 20, 24, 26, 29, 30, 32: exact expected Fusion values | tests/transformation_tests/test_transform_inventory.py |
| TC-T10 | normal | transformation | Rows 91 to 93: unicode, quotes, ampersand, comma, angle brackets, embedded line break | tests/transformation_tests/test_transform_inventory.py |
| TC-T11 | boundary | transformation | Rows 76 to 82: date normalization including past end dates and end before start | tests/transformation_tests/test_transform_inventory.py |
| TC-T12 | blank | transformation | Flag columns: blank defaults to N; unexpected value becomes blank | tests/transformation_tests/test_transform_inventory.py |
| TC-T13 | blank | transformation | Rule examples of TR-012: blank long description falls back to description | tests/transformation_tests/test_transform_inventory.py |
| TC-T14 | normal | transformation | Rule examples of TR-013 and TR-014: SOURCE_SYSTEM_REFERENCE derivation | tests/transformation_tests/test_transform_inventory.py |
| TC-T15 | normal | transformation | Rows 76 to 80: inactive and obsolete status excluded (EX-002) | tests/transformation_tests/test_transform_inventory.py |
| TC-T16 | normal | transformation | Category tab: one row per item, CATEGORY_NAME from item class | tests/transformation_tests/test_transform_inventory.py |
| TC-V01 | normal | validation | Valid record passes every rule | tests/validation_tests/test_validate_inventory.py |
| TC-V02 | blank | validation | Rows 49 to 53, 62 to 65, 67 to 71, 73 to 75: required rules catch blanks | tests/validation_tests/test_validate_inventory.py |
| TC-V03 | boundary | validation | Rows 83 to 90: length and range rules at the boundaries and over the limit | tests/validation_tests/test_validate_inventory.py |
| TC-V04 | unknown_code | validation | Unknown codes injected directly into the tab: allowed-from-lookup rules | tests/validation_tests/test_validate_inventory.py |
| TC-V05 | duplicate | validation | Rows 45 to 48 fail uniqueness; multi-org rows 38 to 42 pass | tests/validation_tests/test_validate_inventory.py |
| TC-V06 | parent_child | validation | Row 97 orphan child fails; rows 95 and 96 pass | tests/validation_tests/test_validate_inventory.py |
| TC-V07 | boundary | validation | Row 81 active with past end date (warning); row 82 end before start (error) | tests/validation_tests/test_validate_inventory.py |
| TC-V08 | normal | validation | Rows 54 to 57 description casing warnings | tests/validation_tests/test_validate_inventory.py |
| TC-V09 | reconciliation | validation | Source 96 = accepted + rejected + excluded on the sample | tests/validation_tests/test_reconcile_inventory.py |
| TC-V10 | golden | validation | Golden records produce zero ERROR results | tests/validation_tests/test_validate_inventory.py |
| TC-V11 | normal | validation | Format rules: pattern, date format and flag values positive and negative | tests/validation_tests/test_validate_inventory.py |
| TC-V12 | duplicate | validation | Category tab foreign key and uniqueness | tests/validation_tests/test_validate_inventory.py |
| TC-V13 | reconciliation | validation | Completeness ratio and per-tab count reconciliation | tests/validation_tests/test_reconcile_inventory.py |
| TC-P01 | normal | packaging | ZIP opens and holds the expected files | tests/packaging_tests/test_package_inventory.py |
| TC-P02 | normal | packaging | manifest.xml is valid and lists file names and row counts | tests/packaging_tests/test_package_inventory.py |
| TC-P03 | reconciliation | packaging | Manifest row counts reconcile with the transformed files | tests/packaging_tests/test_package_inventory.py |
| TC-P04 | blank | packaging | Packaging refuses to run with unresolved ERROR validations | tests/packaging_tests/test_package_inventory.py |
| TC-S01 | normal | skill | Linter passes on this SKILL.md and fails on deliberately broken copies | tests/skill_tests/test_linter.py |

## TBD Register

Every item here is unconfirmed against Oracle's published Item Import template (or needs a business decision).
Each one must be resolved before the SKILL status moves from `draft` to `final`. All Fusion-side lookup values and
all FBDI structure details in this file are placeholders until then.

```yaml
tbd_register:
  - {id: TBD-001, item: "Item Import FBDI template name and version, and the full list of tabs (EgpSystemItemsInterface is assumed to be the main tab).", action: "Download the current Item Import template from Oracle and list all tabs.", status: open}
  - {id: TBD-002, item: "CSV file names inside the ZIP for each tab (EgpSystemItemsInterface.csv, EgpItemCategoriesInterface.csv).", action: "Confirm against the template macro output.", status: open}
  - {id: TBD-003, item: "Column names and order of the main tab (for example PRIMARY_UOM_NAME, ITEM_CLASS_NAME, USER_ITEM_TYPE, WEIGHT_UOM_CODE).", action: "Compare with the template header row.", status: open}
  - {id: TBD-004, item: "Which main tab columns the template marks as mandatory.", action: "Confirm from the template and Oracle documentation.", status: open}
  - {id: TBD-005, item: "Data types and maximum lengths of ITEM_NUMBER, DESCRIPTION and LONG_DESCRIPTION (40, 240 and 4000 are EBS-side assumptions from Sub-Task 1).", action: "Confirm Fusion limits.", status: open}
  - {id: TBD-006, item: "Whether the categories tab is part of the load, its columns, and the category set name value.", action: "Confirm with the template and the Fusion catalog setup.", status: open}
  - {id: TBD-007, item: "TRANSACTION_TYPE allowed value (CREATE assumed) and how BATCH_ID is assigned.", action: "Confirm in the template.", status: open}
  - {id: TBD-008, item: "All Fusion-side lookup values (UOM, item class, status, organization, item type). They are placeholders in the sample workbook.", action: "Replace with values from the target Fusion setup.", status: open}
  - {id: TBD-009, item: "Date format in the CSV (YYYY/MM/DD assumed) and the exact date column names.", action: "Confirm in the template.", status: open}
  - {id: TBD-010, item: "Flag representation (Y/N assumed) and the default for blank flags (N assumed).", action: "Confirm with business and the template.", status: open}
  - {id: TBD-011, item: "Use of SOURCE_SYSTEM_CODE and SOURCE_SYSTEM_REFERENCE and their format.", action: "Confirm with the template.", status: open}
  - {id: TBD-012, item: "CSV conventions in the ZIP: header row, delimiter, quoting, encoding, line ending.", action: "Confirm from the template and a sample load.", status: open}
  - {id: TBD-013, item: "ZIP naming and the manifest. The capstone deck refers to manifest.xml; Oracle's template may not require one.", action: "Confirm what Oracle requires and what the capstone expects.", status: open}
  - {id: TBD-014, item: "Upload details: UCM account and import job names.", action: "Confirm in Oracle documentation (optional step).", status: open}
  - {id: TBD-015, item: "How parent-child (model and child) relationships are loaded. No parent column is assumed in the Item Import tab.", action: "Confirm whether a separate structure or relationship load is needed.", status: open}
  - {id: TBD-016, item: "Business decision: exclude inactive and obsolete items from migration scope.", action: "Obtain stakeholder confirmation.", status: open}
  - {id: TBD-017, item: "Validation limits and patterns: item number pattern, price maximum 9999999.99, weight maximum 99999.999, length limits.", action: "Confirm with Fusion limits and business.", status: open}
  - {id: TBD-018, item: "Using the item class as the category name in the categories tab.", action: "Confirm the category mapping with business.", status: open}
  - {id: TBD-019, item: "Other Item Import tabs (revisions, attachments, UDAs, associations, structures) and whether they are needed.", action: "Confirm scope.", status: open}
```
