"""Tests for the extract step (loader.py) and the source quality profile (source_profile.py)."""
import csv
from collections import Counter

import pytest

import loader
import source_profile
from loader import read_sheet

EXPECTED_COLUMNS = [
    "INVENTORY_ITEM_ID", "ORGANIZATION_ID", "ORGANIZATION_CODE", "SEGMENT1", "DESCRIPTION",
    "LONG_DESCRIPTION", "PRIMARY_UOM_CODE", "ITEM_TYPE", "INVENTORY_ITEM_STATUS_CODE",
    "ITEM_CLASS_CODE", "INVENTORY_ITEM_FLAG", "STOCK_ENABLED_FLAG", "MTL_TRANSACTIONS_ENABLED_FLAG",
    "PURCHASING_ITEM_FLAG", "CUSTOMER_ORDER_FLAG", "SHIPPABLE_ITEM_FLAG", "LIST_PRICE_PER_UNIT",
    "UNIT_WEIGHT", "WEIGHT_UOM_CODE", "PARENT_ITEM_NUMBER", "START_DATE_ACTIVE", "END_DATE_ACTIVE",
    "CREATION_DATE", "LAST_UPDATE_DATE",
]


@pytest.fixture(scope="module")
def csv_path(tmp_path_factory, workbook_path):
    out = tmp_path_factory.mktemp("extract") / "source_items.csv"
    loader.extract(workbook_path, out)
    return out


@pytest.fixture(scope="module")
def rows(csv_path):
    return source_profile.read_source_csv(csv_path)[1]


@pytest.fixture(scope="module")
def summary_and_issues(rows, workbook_path):
    return source_profile.profile(rows, loader.load_lookups(workbook_path))


@pytest.fixture(scope="module")
def truth(workbook_path):
    """Ground truth from the INJECTED_ISSUES sheet: issue type -> set of Excel row numbers."""
    _, recs = read_sheet(workbook_path, "INJECTED_ISSUES")
    out = {}
    for r in recs:
        out.setdefault(r["ISSUE_TYPE"], set()).add(int(r["EXCEL_ROW"]))
    return out


# ------------------------------------------------------------------ workbook / loader
def test_workbook_has_expected_sheets(workbook_path):
    from openpyxl import load_workbook
    wb = load_workbook(workbook_path, read_only=True)
    assert set(wb.sheetnames) >= {"SOURCE_ITEMS", "UOM_MAP", "ITEM_CLASS_MAP", "STATUS_MAP", "ORG_CODES",
                                  "ITEM_TYPE_MAP", "INJECTED_ISSUES", "GOLDEN_RECORDS"}
    wb.close()


def test_row_count_in_range(rows):
    assert 60 <= len(rows) <= 100


def test_csv_header_and_row_count_match_sheet(csv_path, workbook_path):
    header, sheet_rows = read_sheet(workbook_path, "SOURCE_ITEMS")
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        csv_header = next(reader)
        n = sum(1 for _ in reader)
    assert csv_header == header == EXPECTED_COLUMNS
    assert n == len(sheet_rows)


def test_csv_preserves_raw_values(rows):
    """The extract must not cleanse: whitespace, casing and bad codes stay as-is."""
    assert any(r["DESCRIPTION"] != r["DESCRIPTION"].strip() for r in rows)
    assert any(r["PRIMARY_UOM_CODE"] == "XX" for r in rows)
    assert any(r["SEGMENT1"] != r["SEGMENT1"].strip() for r in rows)


def test_csv_special_characters_roundtrip(rows):
    descs = [r["DESCRIPTION"] for r in rows]
    assert any("\u00d8" in d and "\u00fc" in d for d in descs)
    assert any('"L"' in d and "," in d for d in descs)
    assert any("\n" in d for d in descs)


def test_dates_written_iso(rows):
    assert all(len(r["CREATION_DATE"]) == 10 and r["CREATION_DATE"][4] == "-" for r in rows)


def test_missing_sheet_raises(workbook_path):
    with pytest.raises(ValueError):
        read_sheet(workbook_path, "NO_SUCH_SHEET")


def test_lookups_loaded(workbook_path):
    lk = loader.load_lookups(workbook_path)
    assert {r["UOM_CODE"] for r in lk["UOM_MAP"]} >= {"EA", "KG", "BOX"}
    assert any(r["ACTIVE_FLAG"] == "N" for r in lk["ITEM_CLASS_MAP"])
    assert {r["FUSION_ORG_CODE"] for r in lk["ORG_CODES"]} >= {"SEA", "DAL", "CHI", "MST"}


# ------------------------------------------------------------------ profile
def test_profile_total_rows(summary_and_issues, rows):
    summary, _ = summary_and_issues
    assert summary["total_rows"] == len(rows)
    assert summary["rows_with_any_issue"] + summary["rows_clean"] == len(rows)


def test_profile_counts_match_injected_ground_truth(summary_and_issues, truth):
    summary, _ = summary_and_issues
    assert summary["duplicates"]["exact_duplicate_rows"] == len(truth["DUP_EXACT"])
    assert summary["duplicates"]["business_key_duplicate_extra_rows_not_exact"] == len(truth["DUP_BUSINESS_KEY"])
    assert summary["blanks"]["blank_description"] == len(truth["BLANK_DESCRIPTION"])
    assert summary["blanks"]["blank_uom"] == 1
    assert summary["blanks"]["blank_item_class"] == len(truth["BLANK_ITEM_CLASS"])
    assert summary["invalid_codes"]["invalid_item_class"] == len(truth["INVALID_ITEM_CLASS"])
    assert summary["invalid_codes"]["retired_item_class"] == len(truth["RETIRED_ITEM_CLASS"])
    assert summary["invalid_codes"]["invalid_status"] == len(truth["UNKNOWN_STATUS"])
    assert summary["invalid_codes"]["invalid_org"] == len(truth["UNKNOWN_ORG"])
    assert summary["invalid_codes"]["invalid_item_type"] == len(truth["INVALID_ITEM_TYPE"])
    assert summary["inactive"]["inactive_status"] == len(truth["INACTIVE_STATUS"])
    assert summary["other"]["orphan_child_items"] == len(truth["ORPHAN_CHILD"])
    assert summary["other"]["negative_price"] == len(truth["NEGATIVE_PRICE"])


def test_profile_flags_the_exact_injected_rows(summary_and_issues, truth):
    _, issues = summary_and_issues
    by_issue = {}
    for i in issues:
        by_issue.setdefault(i["ISSUE"], set()).add(i["EXCEL_ROW"])
    assert by_issue["blank_description"] == truth["BLANK_DESCRIPTION"]
    assert by_issue["invalid_item_class"] == truth["INVALID_ITEM_CLASS"]
    assert by_issue["orphan_child_item"] == truth["ORPHAN_CHILD"]
    assert by_issue["inactive_status"] == truth["INACTIVE_STATUS"]
    assert by_issue["description_whitespace"] == truth["DESC_WHITESPACE"]
    assert by_issue["exact_duplicate_row"] == truth["DUP_EXACT"]


def test_profile_does_not_flag_valid_multi_org_or_golden_rows(summary_and_issues, truth):
    _, issues = summary_and_issues
    flagged_rows = {i["EXCEL_ROW"] for i in issues}
    assert not (truth["MULTI_ORG_VALID"] & flagged_rows - truth["DUP_BUSINESS_KEY"])
    assert not (truth["GOLDEN"] & flagged_rows - truth["DUP_BUSINESS_KEY"] - truth["DUP_EXACT"])


def test_profile_invalid_uom_includes_unknown_and_not_case_variant(rows, summary_and_issues, truth):
    summary, issues = summary_and_issues
    assert summary["invalid_codes"]["invalid_uom"] == 3  # EACH, XX, PCS
    assert summary["normalisation_needed"]["uom"] == len(truth["UOM_CASE_VARIANT"])
    codes = Counter(i["DETAIL"] for i in issues if i["ISSUE"] == "invalid_uom")
    assert set(codes) == {"'EACH'", "'XX'", "'PCS'"}


def test_profile_boundary_values(summary_and_issues):
    summary, _ = summary_and_issues
    assert summary["boundary"]["item_number_len_min"] == 1
    assert summary["boundary"]["item_number_len_max"] == 40
    assert summary["boundary"]["description_len_max"] == 241
    assert summary["description_quality"]["too_long"] == 1


def test_golden_records_are_clean_and_expected_values_resolve(workbook_path, rows):
    _, golden = read_sheet(workbook_path, "GOLDEN_RECORDS")
    assert len(golden) >= 5
    for g in golden:
        src = rows[int(g["EXCEL_ROW"]) - 2]
        assert src["SEGMENT1"] == g["SEGMENT1"]
        assert g["EXPECTED_FUSION_UOM"] and g["EXPECTED_FUSION_ITEM_CLASS"]
        assert g["EXPECTED_FUSION_STATUS"] == "Active"


def test_write_outputs(tmp_path, summary_and_issues):
    summary, issues = summary_and_issues
    paths = source_profile.write_outputs(summary, issues, tmp_path)
    assert all(p.exists() and p.stat().st_size > 0 for p in paths.values())
    import json
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["total_rows"] == summary["total_rows"]


def test_profile_cli_end_to_end(tmp_path, workbook_path):
    csv_out = tmp_path / "s.csv"
    rc = source_profile.main(["--csv", str(csv_out), "--workbook", str(workbook_path),
                              "--out-dir", str(tmp_path)])
    assert rc == 0
    assert csv_out.exists() and (tmp_path / "source_quality_profile.json").exists()
