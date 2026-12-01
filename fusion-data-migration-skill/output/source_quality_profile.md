# Source Quality Profile - EBS Inventory Items

- As-of date for 'end date in past': 2025-01-01
- Total source rows: 96
- Distinct business keys (org + item number, normalised): 90
- Rows with at least one issue: 44
- Rows with no issue detected: 52

### Duplicates

| Check | Count |
|---|---|
| exact_duplicate_rows | 2 |
| business_key_duplicate_groups | 6 |
| business_key_duplicate_extra_rows | 6 |
| business_key_duplicate_extra_rows_not_exact | 4 |

### Blanks

| Check | Count |
|---|---|
| blank_description | 5 |
| blank_uom | 1 |
| blank_item_class | 1 |

### Invalid codes

| Check | Count |
|---|---|
| invalid_uom | 3 |
| invalid_item_class | 2 |
| retired_item_class | 2 |
| invalid_status | 1 |
| invalid_org | 1 |
| invalid_item_type | 1 |

### Inactive

| Check | Count |
|---|---|
| inactive_status | 5 |
| end_date_in_past | 6 |
| inactive_either | 7 |

### Description quality

| Check | Count |
|---|---|
| whitespace | 4 |
| all_upper | 2 |
| all_lower | 2 |
| too_long | 1 |
| control_characters | 1 |

### Needs normalisation (valid after trim and upper-case)

| Check | Count |
|---|---|
| uom | 1 |
| item_class | 1 |
| item_number | 1 |

### Other

| Check | Count |
|---|---|
| end_date_before_start_date | 1 |
| item_number_too_long | 0 |
| negative_price | 1 |
| orphan_child_items | 1 |

### Boundary observations

| Check | Count |
|---|---|
| item_number_len_min | 1 |
| item_number_len_max | 40 |
| description_len_max | 241 |
| rows_with_zero_price | 2 |

### All issue types (rows flagged)

| Check | Count |
|---|---|
| exact_duplicate_row | 2 |
| business_key_duplicate | 6 |
| blank_description | 5 |
| description_whitespace | 4 |
| description_all_upper | 2 |
| description_all_lower | 2 |
| description_too_long | 1 |
| control_characters | 1 |
| blank_uom | 1 |
| invalid_uom | 3 |
| uom_needs_normalisation | 1 |
| blank_item_class | 1 |
| invalid_item_class | 2 |
| retired_item_class | 2 |
| item_class_needs_normalisation | 1 |
| invalid_status | 1 |
| invalid_org | 1 |
| invalid_item_type | 1 |
| inactive_status | 5 |
| end_date_in_past | 6 |
| end_date_before_start_date | 1 |
| item_number_too_long | 0 |
| item_number_needs_normalisation | 1 |
| negative_price | 1 |
| orphan_child_item | 1 |
