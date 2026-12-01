"""Validation tests (Sub-Task 4). Test names follow the TC-Vxx cases of the SKILL.md traceability table.

Two kinds of tests:
* Sample data: transformer -> validator run once (session fixture ``pipeline``), rows addressed by Excel row
  number, the numbering used by the INJECTED_ISSUES sheet.
* Rule type tests: a clean copy of the validated set is mutated in memory and evaluated with
  ``Validator.evaluate``; each check type has a positive (passes) and a negative (fails) case.
"""
import copy
import json
import shutil

import pytest

import linter
import loader
import validator
from skill_parser import load_skill
from validator import ValidationError, Validator
from vhelpers import CATS, MAIN, SKILL_PATH, read_csv

EXPECTED_REJECTED_EXCEL_ROWS = {45, 46, 47, 48, 49, 50, 51, 52, 53, 62, 63, 64, 65, 67, 68, 69, 70, 71, 73, 74,
                                75, 82, 86, 89, 97}
# Injected issue types that must PASS validation (boundary-valid, valid variants, valid references).
PASSING_TYPES = {"BOUNDARY_ITEM_NUMBER_MIN", "BOUNDARY_ITEM_NUMBER_MAX", "BOUNDARY_DESC_240", "BOUNDARY_ZERO_VALUES",
                 "BOUNDARY_MAX_VALUES", "BOUNDARY_LONG_DESC_2000", "MULTI_ORG_VALID", "CHILD_ITEM_VALID",
                 "UOM_CASE_VARIANT", "ITEM_CLASS_CASE_VARIANT", "DESC_WHITESPACE", "SPECIAL_CHARS", "GOLDEN",
                 "PARENT_ITEM"}
# Issue types removed by the exclusion rules before validation (reconciled by VAL-R-001 instead).
EXCLUDED_TYPES = {"DUP_EXACT", "INACTIVE_STATUS"}


# ---------------------------------------------------------------------------- helpers
@pytest.fixture(scope="module")
def val(pipeline):
    return pipeline["validator"]


@pytest.fixture(scope="module")
def clean_ds(pipeline, val):
    """The validated set (every record passed all ERROR rules) as a Dataset."""
    return val.build_validated(pipeline["run"].evaluation)


@pytest.fixture(scope="module")
def injected(workbook_path):
    return loader.read_sheet(workbook_path, "INJECTED_ISSUES")[1]


@pytest.fixture(scope="module")
def golden(workbook_path):
    return loader.read_sheet(workbook_path, "GOLDEN_RECORDS")[1]


def excel_row(pipeline, pos, tab=MAIN):
    """Excel row of the main tab row at 0-based position ``pos`` of the transformed set."""
    return int(pipeline["staging"][pos]["SOURCE_ROW_NUMBER"]) + 1


def result(pipeline, row, rule):
    return pipeline["by_row_rule"].get((row, rule))


def failed(pipeline, row, rule):
    r = result(pipeline, row, rule)
    return r is not None and r["RESULT"] == "FAIL"


def failing_rules(pipeline, row, severity=None):
    return {r["RULE_ID"] for (er, _), r in pipeline["by_row_rule"].items()
            if er == row and r["RESULT"] == "FAIL" and (severity is None or r["SEVERITY"] == severity)}


class Mut:
    """Mutable copy of the clean validated set with convenience editors."""

    def __init__(self, clean):
        self.ds = copy.deepcopy(clean)

    def idx(self, item_number, org=None):
        for i, r in enumerate(self.ds.tabs[MAIN]):
            if r["ITEM_NUMBER"] == item_number and (org is None or r["ORGANIZATION_CODE"] == org):
                return i
        raise KeyError(item_number)

    def set(self, i, **cols):
        self.ds.tabs[MAIN][i].update(cols)
        return self

    def carry(self, i, **cols):
        self.ds.carry[i].update(cols)
        return self

    def cat(self, i, **cols):
        self.ds.tabs[CATS][i].update(cols)
        return self

    def add_copy(self, i, main=None, carry=None, cat=None):
        """Append a copy of record i (main row, staging carry and category row) with changes applied."""
        self.ds.tabs[MAIN].append({**self.ds.tabs[MAIN][i], **(main or {})})
        self.ds.carry.append({**self.ds.carry[i], **(carry or {})})
        self.ds.tabs[CATS].append({**self.ds.tabs[CATS][i], **(cat or {})})
        return len(self.ds.tabs[MAIN]) - 1

    def evaluate(self, val):
        return val.evaluate(self.ds)


def fails(ev, rule_id, pos=None):
    return [r for r in ev.results if r.rule_id == rule_id and not r.ok and (pos is None or r.pos == pos)]


def passes(ev, rule_id, pos):
    rs = [r for r in ev.results if r.rule_id == rule_id and r.pos == pos]
    return bool(rs) and all(r.ok for r in rs)


def error_rules(ev):
    return {r.rule_id for r in ev.results if not r.ok and r.severity == "ERROR"}


@pytest.fixture()
def mut(clean_ds):
    return Mut(clean_ds)


# ---------------------------------------------------------------------------- skill contract
def test_validator_reads_every_rule_from_skill(pipeline):
    skill_rules = [r["id"] for r in load_skill(SKILL_PATH).data("Validate")["validate"]["rules"]]
    reported = [r["id"] for r in pipeline["report"]["rules"]]
    assert reported == skill_rules
    deferred = {r["id"] for r in pipeline["report"]["rules"] if r["status"] == "DEFERRED_TO_RECONCILER"}
    assert deferred == {"VAL-R-001", "VAL-R-002", "VAL-R-003"}


def test_every_check_type_in_skill_has_a_handler():
    doc = load_skill(SKILL_PATH)
    used = {r["check"]["type"] for r in doc.data("Validate")["validate"]["rules"] if r["layer"] != "reconciliation"}
    assert used <= Validator.check_types()
    catalog = {"required", "required_if", "max_length", "regex", "numeric", "range", "date_format", "date_order",
               "allowed_values", "allowed_from_lookup", "casing", "unique", "exists_in", "parent_exists",
               "active_end_date", "completeness_ratio"}
    assert catalog <= Validator.check_types()


def test_rules_are_driven_by_skill_not_hardcoded(tmp_path, clean_ds, workbook_path, val):
    """Changing a limit in a copy of SKILL.md changes the result without touching the engine."""
    text = SKILL_PATH.read_text(encoding="utf-8")
    needle = "check: {type: max_length, field: DESCRIPTION, max: 240}"
    assert needle in text
    alt = tmp_path / "SKILL.md"
    alt.write_text(text.replace(needle, "check: {type: max_length, field: DESCRIPTION, max: 30}"), encoding="utf-8")
    strict = Validator(alt, output_dir=tmp_path, workbook=workbook_path)
    assert len(fails(strict.evaluate(copy.deepcopy(clean_ds)), "VAL-F-003")) > 0
    assert fails(val.evaluate(copy.deepcopy(clean_ds)), "VAL-F-003") == []


def test_unsupported_check_type_is_refused(tmp_path, workbook_path):
    text = SKILL_PATH.read_text(encoding="utf-8")
    alt = tmp_path / "SKILL.md"
    alt.write_text(text.replace("check: {type: max_length, field: DESCRIPTION, max: 240}",
                                "check: {type: bogus_check, field: DESCRIPTION}"), encoding="utf-8")
    with pytest.raises(ValidationError, match="bogus_check"):
        Validator(alt, output_dir=tmp_path, workbook=workbook_path)


def test_validation_input_is_the_transformed_output_not_the_raw_source(pipeline, val):
    assert not hasattr(val, "source_csv")
    assert pipeline["report"]["inputs"]["tabs"][MAIN] == 89 and pipeline["report"]["inputs"]["staging"] == 89


# ---------------------------------------------------------------------------- TC-V01 / TC-V10
def test_tc_v01_valid_record_passes_every_rule(pipeline, clean_ds, val):
    ev = Mut(clean_ds).evaluate(val)
    assert error_rules(ev) == set()
    assert ev.rejected == {} and ev.orphans == {}
    first = [r for r in ev.results if r.pos == 0]
    assert first and all(r.ok for r in first if r.severity == "ERROR")


def test_tc_v10_golden_records_produce_zero_errors(pipeline, golden):
    assert len(golden) == 10
    for g in golden:
        row = int(g["EXCEL_ROW"])
        assert failing_rules(pipeline, row, "ERROR") == set(), f"golden row {row}"
        assert row - 1 in {int(r["SOURCE_ROW_NUMBER"]) for r in pipeline["validated_staging"]}


# ---------------------------------------------------------------------------- INJECTED_ISSUES
def test_injected_failing_issue_types_are_detected(pipeline, injected, val):
    """Every injected issue that must fail is caught by at least one rule that lists it in `detects`."""
    detects = {}
    for rule in val.rules:
        for t in rule.get("detects") or []:
            detects.setdefault(t, set()).add(rule["id"])
    transformed_rows = {int(r["SOURCE_ROW_NUMBER"]) + 1 for r in pipeline["staging"]}
    checked = 0
    for item in injected:
        t, row = item["ISSUE_TYPE"], int(item["EXCEL_ROW"])
        if t in PASSING_TYPES or t in EXCLUDED_TYPES or row not in transformed_rows:
            continue
        assert t in detects, f"no rule detects {t}"
        assert failing_rules(pipeline, row) & detects[t], f"{t} at Excel row {row} not detected by {sorted(detects[t])}"
        checked += 1
    assert checked >= 30


def test_injected_valid_issue_types_pass_without_errors(pipeline, injected):
    for item in injected:
        if item["ISSUE_TYPE"] in PASSING_TYPES:
            assert failing_rules(pipeline, int(item["EXCEL_ROW"]), "ERROR") == set(), item


def test_injected_excluded_types_do_not_reach_validation(pipeline, injected):
    present = {int(r["SOURCE_ROW_NUMBER"]) + 1 for r in pipeline["staging"]}
    for item in injected:
        if item["ISSUE_TYPE"] in EXCLUDED_TYPES:
            assert int(item["EXCEL_ROW"]) not in present


# ---------------------------------------------------------------------------- TC-V02 blanks / completeness
@pytest.mark.parametrize("rows,rule", [
    ([49, 50, 51, 52, 53], "VAL-C-002"), ([62, 63, 64, 65], "VAL-C-003"), ([67, 68, 69, 70, 71], "VAL-C-004"),
    ([73], "VAL-C-005"), ([74], "VAL-C-001"), ([75], "VAL-C-006"),
])
def test_tc_v02_required_rules_catch_blanks(pipeline, rows, rule):
    for row in rows:
        assert failed(pipeline, row, rule), f"{rule} row {row}"
        assert row in {int(r["EXCEL_ROW"]) for r in pipeline["rejected"] if r["EXCEL_ROW"]}


def test_tc_v02_category_name_blank_for_unmapped_class(pipeline):
    for row in (67, 68, 69, 70, 71, 74):
        assert failed(pipeline, row, "VAL-C-008")


@pytest.mark.parametrize("field,rule", [
    ("ORGANIZATION_CODE", "VAL-C-001"), ("ITEM_NUMBER", "VAL-C-001"), ("DESCRIPTION", "VAL-C-002"),
    ("PRIMARY_UOM_NAME", "VAL-C-003"), ("ITEM_CLASS_NAME", "VAL-C-004"), ("INVENTORY_ITEM_STATUS_CODE", "VAL-C-005"),
    ("USER_ITEM_TYPE", "VAL-C-006"), ("TRANSACTION_TYPE", "VAL-C-007"), ("BATCH_ID", "VAL-C-007"),
])
def test_required_negative_and_positive(mut, val, field, rule):
    i = mut.idx("EL-RES-1001")
    assert passes(mut.evaluate(val), rule, i)
    ev = mut.set(i, **{field: "  "}).evaluate(val)
    assert fails(ev, rule, i) and i in ev.rejected


def test_required_category_columns(mut, val):
    i = 0
    assert passes(mut.evaluate(val), "VAL-C-008", i)
    ev = mut.cat(i, CATEGORY_NAME="").evaluate(val)
    assert fails(ev, "VAL-C-008", i) and i in ev.rejected


def test_required_if_weight_uom(mut, val):
    i = mut.idx("EL-RES-1001")
    assert passes(mut.evaluate(val), "VAL-B-011", i)
    ev = mut.set(i, WEIGHT_UOM_CODE="").evaluate(val)
    assert fails(ev, "VAL-B-011", i)
    ev = Mut(mut.ds).set(i, WEIGHT_UOM_CODE="", UNIT_WEIGHT="").evaluate(val)
    assert passes(ev, "VAL-B-011", i)


# ---------------------------------------------------------------------------- TC-V03 boundaries (max_length, range)
@pytest.mark.parametrize("field,length,rule,ok", [
    ("ITEM_NUMBER", 40, "VAL-F-001", True), ("ITEM_NUMBER", 41, "VAL-F-001", False),
    ("DESCRIPTION", 240, "VAL-F-003", True), ("DESCRIPTION", 241, "VAL-F-003", False),
    ("LONG_DESCRIPTION", 4000, "VAL-F-004", True), ("LONG_DESCRIPTION", 4001, "VAL-F-004", False),
])
def test_tc_v03_length_boundaries(mut, val, field, length, rule, ok):
    i = mut.idx("EL-RES-1001")
    value = ("A" * length) if field == "ITEM_NUMBER" else ("Ab" * length)[:length]
    ev = mut.set(i, **{field: value}).evaluate(val)
    assert (not fails(ev, rule, i)) is ok


def test_tc_v03_category_item_number_length(mut, val):
    i = 0
    assert passes(mut.cat(i, ITEM_NUMBER="A" * 40).evaluate(val), "VAL-F-011", i)
    assert fails(Mut(mut.ds).cat(i, ITEM_NUMBER="A" * 41).evaluate(val), "VAL-F-011", i)


@pytest.mark.parametrize("field,value,rule,ok", [
    ("LIST_PRICE_PER_UNIT", "0", "VAL-B-001", True), ("LIST_PRICE_PER_UNIT", "9999999.99", "VAL-B-001", True),
    ("LIST_PRICE_PER_UNIT", "-0.01", "VAL-B-001", False), ("LIST_PRICE_PER_UNIT", "10000000", "VAL-B-001", False),
    ("UNIT_WEIGHT", "0", "VAL-B-002", True), ("UNIT_WEIGHT", "99999.999", "VAL-B-002", True),
    ("UNIT_WEIGHT", "-1", "VAL-B-002", False), ("UNIT_WEIGHT", "100000", "VAL-B-002", False),
])
def test_tc_v03_range_boundaries(mut, val, field, value, rule, ok):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, **{field: value}).evaluate(val)
    assert (not fails(ev, rule, i)) is ok


def test_tc_v03_sample_boundary_rows(pipeline):
    for row in (83, 84, 85, 87, 88, 90):
        assert failing_rules(pipeline, row, "ERROR") == set(), row
    assert failed(pipeline, 86, "VAL-F-003")
    assert failed(pipeline, 89, "VAL-B-001")


# ---------------------------------------------------------------------------- TC-V04 lookups
@pytest.mark.parametrize("tab,field,good,bad,rule", [
    (MAIN, "PRIMARY_UOM_NAME", "Ea", "EACH", "VAL-B-005"), (MAIN, "WEIGHT_UOM_CODE", "Kg", "KGS", "VAL-B-005"),
    (MAIN, "ITEM_CLASS_NAME", "Electronic Components", "ZZ-999", "VAL-B-006"),
    (MAIN, "INVENTORY_ITEM_STATUS_CODE", "Active", "XYZ", "VAL-B-007"),
    (MAIN, "ORGANIZATION_CODE", "SEA", "ZZ9", "VAL-B-008"), (MAIN, "USER_ITEM_TYPE", "Purchased Item", "ZZ", "VAL-B-009"),
    (CATS, "ORGANIZATION_CODE", "SEA", "ZZ9", "VAL-B-013"),
    (CATS, "CATEGORY_NAME", "Electronic Components", "OBS-CLASS", "VAL-B-014"),
])
def test_tc_v04_allowed_from_lookup(mut, val, tab, field, good, bad, rule):
    i = mut.idx("EL-RES-1001")
    edit = mut.set if tab == MAIN else mut.cat
    assert passes(edit(i, **{field: good}).evaluate(val), rule, i)
    ev = edit(i, **{field: bad}).evaluate(val)
    assert fails(ev, rule, i) and i in ev.rejected


def test_tc_v04_lookup_is_case_sensitive_on_fusion_value(mut, val):
    """A case variant is not a Fusion value; the transformer must have normalised it."""
    i = mut.idx("EL-RES-1001")
    assert fails(mut.set(i, PRIMARY_UOM_NAME="ea").evaluate(val), "VAL-B-005", i)


def test_tc_v04_lookup_allows_blank_here(mut, val):
    """Blank is the completeness rules' job (allow_blank: true on the lookup rules)."""
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, PRIMARY_UOM_NAME="", ITEM_CLASS_NAME="").evaluate(val)
    assert passes(ev, "VAL-B-005", i) and passes(ev, "VAL-B-006", i)
    assert fails(ev, "VAL-C-003", i) and fails(ev, "VAL-C-004", i)


def test_tc_v04_sample_rows_unmapped_codes(pipeline):
    for row in (62, 63, 65):
        assert failed(pipeline, row, "VAL-C-003")
    assert failed(pipeline, 75, "VAL-C-006")
    assert failed(pipeline, 73, "VAL-C-005")
    assert failed(pipeline, 74, "VAL-C-001")
    for row in (66, 72):
        assert failing_rules(pipeline, row, "ERROR") == set()


# ---------------------------------------------------------------------------- TC-V05 / uniqueness
def test_tc_v05_duplicate_business_key_rejected_first_kept(pipeline):
    for row in (45, 46, 47, 48):
        assert failed(pipeline, row, "VAL-U-001")
        assert row in {int(r["EXCEL_ROW"]) for r in pipeline["rejected"] if r["EXCEL_ROW"]}
    kept = {int(r["SOURCE_ROW_NUMBER"]) + 1 for r in pipeline["validated_staging"]}
    for first in (5, 10, 20, 27):  # the first occurrences of EL-RES-1004, ME-BLT-2002, RM-PVC-3006, MR-WPE-5003
        assert first in kept


def test_tc_v05_multi_org_rows_pass(pipeline):
    for row in range(38, 43):
        assert not failed(pipeline, row, "VAL-U-001")
        assert failing_rules(pipeline, row, "ERROR") == set()


def test_unique_business_key_positive_and_negative(mut, val):
    i = mut.idx("EL-RES-1001", "SEA")
    other_org = mut.add_copy(i, main={"ORGANIZATION_CODE": "DAL", "SOURCE_SYSTEM_REFERENCE": "X-1"},
                             cat={"ORGANIZATION_CODE": "DAL"})
    ev = mut.evaluate(val)
    assert passes(ev, "VAL-U-001", other_org) and other_org not in ev.rejected
    same_org = mut.add_copy(i, main={"ITEM_NUMBER": "el-res-1001 ", "SOURCE_SYSTEM_REFERENCE": "X-2"},
                            cat={"ITEM_NUMBER": "el-res-1001 "})
    ev = mut.evaluate(val)
    assert fails(ev, "VAL-U-001", same_org) and same_org in ev.rejected and i not in ev.rejected


def test_unique_source_system_reference(mut, val):
    i = mut.idx("EL-RES-1001")
    ref = mut.ds.tabs[MAIN][i]["SOURCE_SYSTEM_REFERENCE"]
    assert passes(mut.evaluate(val), "VAL-U-002", i)
    j = mut.add_copy(i, main={"ITEM_NUMBER": "EL-RES-9999", "SOURCE_SYSTEM_REFERENCE": ref},
                     cat={"ITEM_NUMBER": "EL-RES-9999"})
    ev = mut.evaluate(val)
    assert fails(ev, "VAL-U-002", j) and j in ev.rejected


# ---------------------------------------------------------------------------- TC-V06 parent / child
def test_tc_v06_orphan_child_fails_valid_children_pass(pipeline):
    assert failed(pipeline, 97, "VAL-B-010")
    for row in (95, 96):
        assert result(pipeline, row, "VAL-B-010")["RESULT"] == "PASS"
        assert failing_rules(pipeline, row, "ERROR") == set()


def test_parent_exists_positive_and_negative(mut, val):
    child = mut.idx("FG-PUMP-8000-A")
    assert mut.ds.carry[child]["PARENT_ITEM_NUMBER"] == "FG-PUMP-8000"
    assert passes(mut.evaluate(val), "VAL-B-010", child)
    ev = mut.carry(child, PARENT_ITEM_NUMBER="FG-PUMP-1234").evaluate(val)
    assert fails(ev, "VAL-B-010", child) and ev.rejected[child]["reason"] == "ERROR"


def test_parent_must_be_in_same_organization(mut, val):
    child = mut.idx("FG-PUMP-8000-A")
    ev = mut.set(child, ORGANIZATION_CODE="SEA").evaluate(val)
    assert fails(ev, "VAL-B-010", child)


def test_rejected_parent_cascades_to_children(mut, val):
    parent, child = mut.idx("FG-PUMP-8000"), mut.idx("FG-PUMP-8000-A")
    ev = mut.set(parent, DESCRIPTION="").evaluate(val)
    assert ev.rejected[parent]["reason"] == "ERROR"
    assert ev.rejected[child]["reason"] == "CASCADE"
    assert ev.rejected[mut.idx("FG-PUMP-8000-B")]["reason"] == "CASCADE"
    clean = val.build_validated(ev)
    assert "FG-PUMP-8000-A" not in {r["ITEM_NUMBER"] for r in clean.tabs[MAIN]}
    assert len(clean.tabs[CATS]) == len(clean.tabs[MAIN])


# ---------------------------------------------------------------------------- TC-V07 dates
def test_tc_v07_active_with_past_end_date_is_warning_only(pipeline):
    r = result(pipeline, 81, "VAL-B-004")
    assert r["RESULT"] == "FAIL" and r["SEVERITY"] == "WARNING"
    assert failing_rules(pipeline, 81, "ERROR") == set()
    assert 81 in {int(x["SOURCE_ROW_NUMBER"]) + 1 for x in pipeline["validated_staging"]}


def test_tc_v07_end_before_start_is_error(pipeline):
    assert failed(pipeline, 82, "VAL-B-003")
    assert 82 in {int(r["EXCEL_ROW"]) for r in pipeline["rejected"] if r["EXCEL_ROW"]}


def test_date_order_positive_and_negative(mut, val):
    i = mut.idx("EL-RES-1001")
    assert passes(mut.set(i, START_DATE_ACTIVE="2020/01/01", END_DATE_ACTIVE="2020/01/01").evaluate(val), "VAL-B-003", i)
    assert passes(Mut(mut.ds).set(i, END_DATE_ACTIVE="2030/01/01").evaluate(val), "VAL-B-003", i)
    assert fails(Mut(mut.ds).set(i, END_DATE_ACTIVE="2019/12/31").evaluate(val), "VAL-B-003", i)


def test_active_end_date_positive_and_negative(mut, val):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, END_DATE_ACTIVE="2022/01/31", INVENTORY_ITEM_STATUS_CODE="Active").evaluate(val)
    w = fails(ev, "VAL-B-004", i)
    assert w and w[0].severity == "WARNING" and i not in ev.rejected and i in ev.warnings
    assert passes(Mut(mut.ds).set(i, END_DATE_ACTIVE="2031/01/31").evaluate(val), "VAL-B-004", i)
    assert passes(Mut(mut.ds).set(i, END_DATE_ACTIVE="2022/01/31", INVENTORY_ITEM_STATUS_CODE="Inactive").evaluate(val), "VAL-B-004", i)


def test_active_end_date_uses_as_of_parameter(clean_ds, workbook_path, tmp_path):
    v = Validator(SKILL_PATH, output_dir=tmp_path, workbook=workbook_path, params={"AS_OF": "2015-01-01"})
    m = Mut(clean_ds)
    i = m.idx("EL-RES-1001")
    ev = m.set(i, END_DATE_ACTIVE="2022/01/31").evaluate(v)
    assert passes(ev, "VAL-B-004", i)


# ---------------------------------------------------------------------------- TC-V08 casing
def test_tc_v08_description_casing_warnings(pipeline):
    for row in (54, 55, 56, 57):
        r = result(pipeline, row, "VAL-F-010")
        assert r["RESULT"] == "FAIL" and r["SEVERITY"] == "WARNING"
        assert failing_rules(pipeline, row, "ERROR") == set()
        assert row in {int(x["SOURCE_ROW_NUMBER"]) + 1 for x in pipeline["validated_staging"]}


@pytest.mark.parametrize("text,warn", [
    ("CERAMIC CAPACITOR 100NF 50V", True), ("ceramic capacitor 100nf", True), ("Ceramic capacitor 100nF", False),
    ("ABC 123", False), ("PN 12345", False),
])
def test_casing_positive_and_negative(mut, val, text, warn):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, DESCRIPTION=text).evaluate(val)
    assert bool(fails(ev, "VAL-F-010", i)) is warn
    assert i not in ev.rejected


# ---------------------------------------------------------------------------- TC-V11 format rules
@pytest.mark.parametrize("value,ok", [("EL-RES-1001", True), ("A.B_C-1", True), ("el-res-1001", False),
                                     ("EL RES 1001", False), ("-EL-RES", False), ("EL#RES", False)])
def test_tc_v11_item_number_pattern(mut, val, value, ok):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, ITEM_NUMBER=value).evaluate(val)
    assert (not fails(ev, "VAL-F-002", i)) is ok


@pytest.mark.parametrize("field,rule", [("LIST_PRICE_PER_UNIT", "VAL-F-005"), ("UNIT_WEIGHT", "VAL-F-006")])
@pytest.mark.parametrize("value,ok", [("0.02", True), ("", True), ("12", True), ("abc", False), ("1,5", False), ("1e3", False)])
def test_tc_v11_numeric(mut, val, field, rule, value, ok):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, **{field: value}).evaluate(val)
    assert (not fails(ev, rule, i)) is ok


@pytest.mark.parametrize("field,rule", [("START_DATE_ACTIVE", "VAL-F-007"), ("END_DATE_ACTIVE", "VAL-F-008")])
@pytest.mark.parametrize("value,ok", [("2015/01/05", True), ("", True), ("2015-01-05", False), ("2015/13/40", False),
                                     ("30-06-2020", False), ("2015/1/5", False), ("2015/02/30", False)])
def test_tc_v11_date_format(mut, val, field, rule, value, ok):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, **{field: value}).evaluate(val)
    assert (not fails(ev, rule, i)) is ok


@pytest.mark.parametrize("flag", ["INVENTORY_ITEM_FLAG", "STOCK_ENABLED_FLAG", "MTL_TRANSACTIONS_ENABLED_FLAG",
                                  "PURCHASING_ITEM_FLAG", "CUSTOMER_ORDER_FLAG", "SHIPPABLE_ITEM_FLAG"])
@pytest.mark.parametrize("value,ok", [("Y", True), ("N", True), ("", False), ("X", False), ("y", False)])
def test_tc_v11_flag_values(mut, val, flag, value, ok):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, **{flag: value}).evaluate(val)
    assert (not fails(ev, "VAL-F-009", i)) is ok


# ---------------------------------------------------------------------------- TC-V12 category tab
def test_tc_v12_category_without_item_fails_foreign_key(mut, val):
    i = mut.idx("EL-RES-1001", "SEA")
    assert passes(mut.evaluate(val), "VAL-B-012", i)
    del mut.ds.tabs[MAIN][i]
    del mut.ds.carry[i]
    ev = mut.evaluate(val)
    assert fails(ev, "VAL-B-012", i)
    assert (CATS, i) in ev.orphans
    assert any(not r.ok for r in ev.orphans[(CATS, i)])


def test_tc_v12_orphan_category_row_is_rejected_and_not_validated(mut, val):
    i = mut.idx("EL-RES-1001", "SEA")
    del mut.ds.tabs[MAIN][i]
    del mut.ds.carry[i]
    ev = mut.evaluate(val)
    clean = val.build_validated(ev)
    assert len(clean.tabs[CATS]) == len(clean.tabs[MAIN]) == len(mut.ds.tabs[MAIN])
    rows = val.rejected_rows(ev)
    assert [r["RECORD_TYPE"] for r in rows] == ["ORPHAN_CATEGORY"]
    assert "EL-RES-1001" in rows[0]["RECORD_KEY"] and "VAL-B-012" in rows[0]["ERROR_RULES"]


def test_item_without_category_row_is_rejected(mut, val):
    i = mut.idx("EL-RES-1001", "SEA")
    del mut.ds.tabs[CATS][i]
    ev = mut.evaluate(val)
    assert i in ev.rejected and "no EgpItemCategoriesInterface row" in ev.rejected[i]["detail"]
    clean = val.build_validated(ev)
    assert len(clean.tabs[CATS]) == len(clean.tabs[MAIN])


def test_tc_v12_category_duplicate_fails_uniqueness_and_rejects_record(mut, val):
    i = mut.idx("EL-RES-1002")
    mut.ds.tabs[CATS].append(dict(mut.ds.tabs[CATS][i]))
    ev = mut.evaluate(val)
    dup = len(mut.ds.tabs[CATS]) - 1
    assert fails(ev, "VAL-U-003", dup) and passes(ev, "VAL-U-003", i)
    assert i in ev.rejected


def test_tc_v12_sample_category_rows_match_items(pipeline):
    assert len(pipeline["validated_cats"]) == len(pipeline["validated_main"])
    assert {(r["ORGANIZATION_CODE"], r["ITEM_NUMBER"]) for r in pipeline["validated_cats"]} == \
           {(r["ORGANIZATION_CODE"], r["ITEM_NUMBER"]) for r in pipeline["validated_main"]}
    assert not any(failed(pipeline, row, "VAL-B-012") for row in range(2, 98))


# ---------------------------------------------------------------------------- completeness ratio (TC-V13)
def test_tc_v13_completeness_ratio_measure(pipeline):
    c = pipeline["report"]["summary"]["completeness"]
    assert c["threshold"] == 0.99
    t, v = c["transformed"], c["validated_set"]
    assert t["required_cells"] == t["required_columns"] * 89
    assert t["populated_cells"] + t["missing_cells"] == t["required_cells"]
    assert t["ratio"] < 0.99 and t["meets_threshold"] is False
    assert v["ratio"] == 1.0 and v["meets_threshold"] is True


def test_tc_v13_completeness_ratio_rule_positive_and_negative(mut, val):
    ev = mut.evaluate(val)
    assert ev.metrics["VAL-C-009"]["ratio"] == 1.0 and not fails(ev, "VAL-C-009")
    for i in range(0, 10):
        mut.set(i, DESCRIPTION="", PRIMARY_UOM_NAME="", ITEM_CLASS_NAME="")
    ev = mut.evaluate(val)
    f = fails(ev, "VAL-C-009")
    assert f and f[0].severity == "WARNING" and f[0].pos is None
    assert ev.metrics["VAL-C-009"]["ratio"] < 0.99
    assert ev.unresolved_count == 0  # a WARNING never counts as unresolved ERROR


# ---------------------------------------------------------------------------- severity and rejection policy
def test_warning_never_rejects_a_record(mut, val):
    i = mut.idx("EL-RES-1001")
    ev = mut.set(i, DESCRIPTION="ALL UPPER CASE TEXT", END_DATE_ACTIVE="2022/01/31").evaluate(val)
    assert i in ev.warnings and i not in ev.rejected and not ev.errors


def test_error_rejects_record_and_names_the_rules(pipeline):
    row = {int(r["EXCEL_ROW"]): r for r in pipeline["rejected"] if r["EXCEL_ROW"]}
    assert set(row) == EXPECTED_REJECTED_EXCEL_ROWS
    assert row[82]["ERROR_RULES"] == "VAL-B-003" and row[82]["WARNING_RULES"] == "VAL-B-004"
    assert row[45]["ERROR_RULES"] == "VAL-U-001;VAL-U-003"
    assert all(r["REJECT_REASON"] in ("ERROR", "CASCADE") for r in pipeline["rejected"])
    assert all(int(r["ERROR_COUNT"]) >= 1 for r in pipeline["rejected"] if r["REJECT_REASON"] == "ERROR")


def test_rejected_rows_csv_keeps_source_values_for_correction(pipeline):
    rej = {int(r["EXCEL_ROW"]): r for r in pipeline["rejected"] if r["EXCEL_ROW"]}
    assert rej[89]["LIST_PRICE_PER_UNIT"].startswith("-")
    assert rej[97]["PARENT_ITEM_NUMBER"] == "FG-PUMP-9999"
    assert len(rej[86]["DESCRIPTION"]) == 241
    assert {"ITEM_NUMBER", "ORGANIZATION_CODE", "SOURCE_ROW_NUMBER", "ERROR_MESSAGES"} <= set(rej[86])


def test_validated_set_excludes_every_rejected_record(pipeline):
    rejected = {int(r["SOURCE_ROW_NUMBER"]) for r in pipeline["rejected"]}
    kept = {int(r["SOURCE_ROW_NUMBER"]) for r in pipeline["validated_staging"]}
    assert not rejected & kept
    assert len(kept) + len(rejected) == 89
    assert len(pipeline["validated_main"]) == len(pipeline["validated_cats"]) == len(pipeline["validated_staging"]) == 64


def test_validated_set_has_same_columns_as_transformer_output(pipeline):
    out = pipeline["out"]
    from vhelpers import header_of
    for name in ("EgpSystemItemsInterface.csv", "EgpItemCategoriesInterface.csv", "staging_items.csv"):
        assert header_of(out / "validated" / name) == header_of(out / name)


def test_validated_set_revalidates_clean(pipeline):
    rv = pipeline["report"]["validated_set"]["revalidation"]
    assert rv == {"rejected_records": 0, "orphan_rows": 0, "dataset_errors": 0, "error_failures": 0}
    assert pipeline["run"].unresolved_errors == 0


# ---------------------------------------------------------------------------- reports
def test_report_summary_statistics(pipeline):
    rep = pipeline["report"]
    s = rep["summary"]
    assert rep["status"] == "PASS_WITH_REJECTIONS" and rep["unresolved_errors"] == 0
    assert s["records_total"] == 89 and s["records_accepted"] == 64 and s["records_rejected"] == 25
    assert s["record_pass_rate"] == round(64 / 89, 4)
    assert s["rule_evaluations"] == s["rule_evaluations_passed"] + s["rule_evaluations_failed"]
    assert s["rule_pass_rate"] == round(s["rule_evaluations_passed"] / s["rule_evaluations"], 4)
    assert s["error_failures"] >= 25 and s["warning_failures"] == 6
    assert s["records_with_warnings_accepted"] == 5  # row 82 has a warning but is rejected
    assert set(s["rejected_records_by_rule"]) <= {r["id"] for r in rep["rules"] if r["status"] == "FAIL"}


def test_report_per_rule_and_layer_counts(pipeline):
    rep = pipeline["report"]
    rules = {r["id"]: r for r in rep["rules"]}
    assert rules["VAL-C-002"]["failed"] == 5 and rules["VAL-C-002"]["evaluated"] == 89
    assert rules["VAL-C-002"]["failing_excel_rows"] == [49, 50, 51, 52, 53]
    assert rules["VAL-F-001"]["status"] == "PASS" and rules["VAL-F-001"]["failed"] == 0
    assert rules["VAL-U-001"]["failed"] == 4 and rules["VAL-R-001"]["status"] == "DEFERRED_TO_RECONCILER"
    assert set(rep["layers"]) == {"format", "business", "completeness", "uniqueness"}
    for layer in rep["layers"].values():
        assert layer["passed"] + layer["failed"] == layer["evaluated"]
    assert sum(r["failed"] for r in rep["rules"] if r["layer"] != "reconciliation") == \
           sum(v["failed"] for v in rep["layers"].values())


def test_report_files_json_md_csv(pipeline):
    out = pipeline["out"]
    rep = json.loads((out / "validation_report.json").read_text(encoding="utf-8"))
    assert rep["summary"] == pipeline["report"]["summary"]
    assert rep["signoff"]["gate"] == "PKG-008" and rep["signoff"]["status"] == "PENDING"
    md = (out / "validation_report.md").read_text(encoding="utf-8")
    for needle in ("# Validation Report", "## Rejected row handling", "## Layers", "## Sign-off gate", "VAL-U-001", "99%"):
        assert needle in md
    rows = pipeline["results"]
    assert set(rows[0]) == {"RULE_ID", "LAYER", "SEVERITY", "TAB", "ROW_POSITION", "SOURCE_ROW_NUMBER", "EXCEL_ROW",
                            "RECORD_KEY", "RESULT", "FIELDS", "VALUE", "MESSAGE"}
    assert {r["RESULT"] for r in rows} == {"PASS", "FAIL"}
    assert len([r for r in rows if r["RULE_ID"] == "VAL-C-002"]) == 89
    assert any(r["RECORD_KEY"] == "(dataset)" and r["RULE_ID"] == "VAL-C-009" for r in rows)


def test_rejection_policy_is_documented_in_the_report(pipeline):
    text = " ".join(pipeline["report"]["rejection_policy"])
    for needle in ("REJECTED", "rejected_rows.csv", "validated", "CASCADE", "first occurrence", "WARNING"):
        assert needle in text


# ---------------------------------------------------------------------------- CLI
def _copy_out(pipeline, tmp_path):
    dst = tmp_path / "out"
    shutil.copytree(pipeline["out"], dst)
    return dst


def test_cli_exit_zero_when_only_rejections(pipeline, tmp_path, capsys):
    dst = _copy_out(pipeline, tmp_path)
    assert validator.main(["--skill", str(SKILL_PATH), "--output-dir", str(dst), "--quiet"]) == 0
    assert "PASS_WITH_REJECTIONS" in capsys.readouterr().out


def test_cli_strict_exits_nonzero_when_rows_rejected(pipeline, tmp_path):
    dst = _copy_out(pipeline, tmp_path)
    assert validator.main(["--skill", str(SKILL_PATH), "--output-dir", str(dst), "--quiet", "--strict"]) == 1


def test_cli_exit_nonzero_on_unresolved_errors(pipeline, tmp_path, monkeypatch):
    """If rejected records were NOT removed from the validated set, ERRORs stay unresolved and the CLI fails."""
    dst = _copy_out(pipeline, tmp_path)
    monkeypatch.setattr(Validator, "build_validated", lambda self, ev: ev.dataset)
    assert validator.main(["--skill", str(SKILL_PATH), "--output-dir", str(dst), "--quiet"]) == 1
    rep = json.loads((dst / "validation_report.json").read_text(encoding="utf-8"))
    assert rep["status"] == "FAIL" and rep["unresolved_errors"] > 0


def test_cli_exit_two_on_missing_input(tmp_path):
    assert validator.main(["--skill", str(SKILL_PATH), "--output-dir", str(tmp_path), "--quiet"]) == 2


def test_cli_exit_two_when_lint_fails(pipeline, tmp_path):
    dst = _copy_out(pipeline, tmp_path)
    alt = tmp_path / "SKILL.md"
    alt.write_text(SKILL_PATH.read_text(encoding="utf-8").replace("id: VAL-U-003", "id: VAL-U-001"), encoding="utf-8")
    assert linter.lint_file(alt).passed() is False
    assert validator.main(["--skill", str(alt), "--output-dir", str(dst), "--quiet"]) == 2


def test_cli_exit_two_on_missing_column(pipeline, tmp_path):
    dst = _copy_out(pipeline, tmp_path)
    path = dst / "EgpSystemItemsInterface.csv"
    lines = path.read_text(encoding="utf-8").split("\r\n")
    lines[0] = lines[0].replace("ITEM_NUMBER,", "ITEM_NO,")
    path.write_text("\r\n".join(lines), encoding="utf-8", newline="")
    assert validator.main(["--skill", str(SKILL_PATH), "--output-dir", str(dst), "--quiet"]) == 2
