"""Transformation tests (Sub-Task 3). Test names follow the TC-Txx cases of the SKILL.md traceability table.

The transformer is run once on the sample workbook into a temporary folder. Rows are addressed by
Excel row number (SOURCE_ROW_NUMBER + 1), the same numbering used by the INJECTED_ISSUES sheet.
"""
import csv
import json
import re
import shutil
from pathlib import Path

import pytest

import linter
import loader
import transformer
from skill_parser import load_skill
from transformer import LintFailed, TransformError, Transformer

ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
MAIN = "EgpSystemItemsInterface"
CATS = "EgpItemCategoriesInterface"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def skill():
    return load_skill(SKILL_PATH)


@pytest.fixture(scope="module")
def run(tmp_path_factory, workbook_path):
    out = tmp_path_factory.mktemp("transform_out")
    source_csv = out / "source_items.csv"  # does not exist yet: the transformer must generate it
    t = Transformer(SKILL_PATH, source_csv=source_csv, workbook=workbook_path, output_dir=out)
    result = t.run()
    source = read_csv(source_csv)
    staging = read_csv(out / "staging_items.csv")
    return {
        "t": t, "result": result, "out": out, "source": source, "staging": staging,
        "by_row": {int(r["SOURCE_ROW_NUMBER"]) + 1: r for r in staging},
        "main": read_csv(out / "EgpSystemItemsInterface.csv"),
        "cats": read_csv(out / "EgpItemCategoriesInterface.csv"),
        "excluded": read_csv(out / "excluded_items.csv"),
        "log": [json.loads(line) for line in (out / "execution_log.jsonl").read_text(encoding="utf-8").splitlines()],
        "summary": json.loads((out / "transform_summary.json").read_text(encoding="utf-8")),
    }


@pytest.fixture(scope="module")
def sheets(workbook_path):
    return {n: loader.read_sheet(workbook_path, n)[1] for n in ("GOLDEN_RECORDS", "INJECTED_ISSUES")}


def src(run, excel_row):
    return run["source"][excel_row - 2]


def log_for(run, excel_row, **match):
    return [e for e in run["log"] if e["excel_row"] == excel_row and all(e.get(k) == v for k, v in match.items())]


# ---------------------------------------------------------------------------- rule examples from SKILL.md
def _examples():
    doc = load_skill(SKILL_PATH)
    for rule in doc.data("Transform")["transform"]["rules"]:
        for i, ex in enumerate(rule["expected"]):
            yield pytest.param(rule["id"], ex["input"], ex["output"], id=f"{rule['id']}-{i}")


@pytest.fixture(scope="module")
def engine(workbook_path):
    return Transformer(SKILL_PATH, workbook=workbook_path)


@pytest.mark.parametrize("rule_id,given,expected", list(_examples()))
def test_rule_examples_from_skill(engine, rule_id, given, expected):
    """Every `expected` example of every rule in SKILL.md is reproduced by the engine."""
    assert engine.evaluate_example(rule_id, given) == expected


def test_every_rule_type_in_catalog_has_a_handler():
    catalog = {"trim", "uppercase", "lowercase", "map", "lookup", "date", "digits_only", "concat",
               "default", "conditional", "regex_replace"}
    assert catalog <= set(Transformer.handlers())


def test_lowercase_handler(engine, skill):
    engine.rules["TMP-LC"] = {"id": "TMP-LC", "type": "lowercase", "params": {}}
    try:
        assert engine.evaluate_example("TMP-LC", "MiXeD") == "mixed"
    finally:
        del engine.rules["TMP-LC"]


# ---------------------------------------------------------------------------- lint gate and CLI
def broken_skill(tmp_path) -> Path:
    text = SKILL_PATH.read_text(encoding="utf-8")
    broken = tmp_path / "SKILL.md"
    broken.write_text(text.replace("## Mapping\n", "## Mapping Renamed\n", 1), encoding="utf-8")
    return broken


def test_lint_failure_refuses_to_transform(tmp_path, workbook_path):
    skill_copy = broken_skill(tmp_path)
    assert not linter.lint_file(skill_copy).passed()
    out = tmp_path / "out"
    t = Transformer(skill_copy, workbook=workbook_path, output_dir=out)
    with pytest.raises(LintFailed) as exc:
        t.run()
    assert exc.value.result.errors
    assert not out.exists() or not any(out.iterdir())


def test_cli_exit_codes(tmp_path, workbook_path, capsys):
    out = tmp_path / "ok"
    code = transformer.main(["--workbook", str(workbook_path), "--source", str(tmp_path / "s.csv"),
                             "--output-dir", str(out), "--run-id", "cli-run", "--batch-id", "7"])
    assert code == 0
    assert (out / "EgpSystemItemsInterface.csv").exists()
    assert read_csv(out / "EgpSystemItemsInterface.csv")[0]["BATCH_ID"] == "7"
    assert json.loads((out / "transform_summary.json").read_text(encoding="utf-8"))["run_id"] == "cli-run"
    assert "Lint passed" in capsys.readouterr().out

    bad_out = tmp_path / "bad"
    assert transformer.main(["--skill", str(broken_skill(tmp_path)), "--workbook", str(workbook_path),
                             "--source", str(tmp_path / "s2.csv"), "--output-dir", str(bad_out)]) == 1
    assert not bad_out.exists() or not any(bad_out.iterdir())
    assert transformer.main(["--skill", str(tmp_path / "missing.md")]) == 2


def test_unknown_parameter_and_unsupported_rule_type(tmp_path, workbook_path):
    with pytest.raises(TransformError):
        Transformer(SKILL_PATH, workbook=workbook_path, params={"NOPE": "1"})
    text = SKILL_PATH.read_text(encoding="utf-8").replace("type: digits_only", "type: reverse_text", 1)
    p = tmp_path / "SKILL.md"
    p.write_text(text, encoding="utf-8")
    # the linter (gate E) normally rejects an unknown rule type first; the engine still guards itself
    engine = Transformer(p, workbook=workbook_path)
    with pytest.raises(TransformError, match="unsupported rule type"):
        engine._check_skill()
    with pytest.raises(LintFailed):
        engine.run()


def test_source_csv_generated_when_missing(run):
    assert run["result"].source_generated is True
    assert len(run["source"]) == 96
    assert run["summary"]["source_generated_by_loader"] is True


def test_existing_source_csv_is_used(tmp_path, workbook_path):
    source_csv = tmp_path / "source_items.csv"
    loader.extract(workbook_path, source_csv)
    res = Transformer(SKILL_PATH, source_csv=source_csv, workbook=workbook_path, output_dir=tmp_path / "o").run()
    assert res.source_generated is False


# ---------------------------------------------------------------------------- output structure
def test_tab_files_follow_skill_columns_and_order(run, skill):
    for tab in skill.data("Target")["target"]["tabs"]:
        path = run["out"] / tab["file"]
        header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
        assert header == [c["name"] for c in tab["columns"]]


def test_staging_columns_and_extra_files(run, skill):
    staging = skill.data("Target")["target"]["staging"]
    main_cols = [c["name"] for c in skill.data("Target")["target"]["tabs"][0]["columns"]]
    header = (run["out"] / staging["file"]).read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header == main_cols + [c["name"] for c in staging["carry_fields"]]
    for name in ("excluded_items.csv", "execution_log.jsonl", "transform_summary.json"):
        assert (run["out"] / name).exists()


def test_output_is_utf8_with_crlf_line_endings(run):
    raw = (run["out"] / "EgpSystemItemsInterface.csv").read_bytes()
    raw.decode("utf-8")
    assert raw.count(b"\r\n") == len(run["main"]) + 1
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_row_accounting_balances(run):
    s = run["summary"]
    assert s["source_rows"] == 96
    assert s["excluded_rows"] == 7
    assert s["transformed_rows"] == len(run["main"]) == len(run["cats"]) == len(run["staging"]) == 89
    assert s["row_accounting"] == {"source": 96, "excluded": 7, "transformed": 89, "balanced": True}
    assert s["excluded_by_rule"] == {"EX-001": 2, "EX-002": 5}


def test_staging_matches_main_tab_row_for_row(run):
    for m, st in zip(run["main"], run["staging"]):
        assert all(m[k] == st[k] for k in m)


def test_tabs_ordered_like_source(run):
    numbers = [int(r["SOURCE_ROW_NUMBER"]) for r in run["staging"]]
    assert numbers == sorted(numbers)


# ---------------------------------------------------------------------------- TC-T01 .. TC-T16
def test_tc_t01_normal_trim_and_uppercase(run):
    assert run["by_row"][48]["ITEM_NUMBER"] == "MR-WPE-5003"  # source ' mr-wpe-5003 '
    assert src(run, 48)["SEGMENT1"] == " mr-wpe-5003 "
    assert run["by_row"][58]["DESCRIPTION"] == "Ceramic capacitor 330nF 50V"
    assert run["by_row"][59]["DESCRIPTION"] == "Hex nut M12, zinc plated"
    assert run["by_row"][60]["DESCRIPTION"] == "Flat washer M8"
    assert run["by_row"][61]["DESCRIPTION"] == "Masking tape 25mm"
    assert run["by_row"][2]["ITEM_NUMBER"] == "EL-RES-1001"
    for row in run["staging"]:
        assert row["ITEM_NUMBER"] == row["ITEM_NUMBER"].strip().upper()


@pytest.mark.parametrize("excel_row", [49, 50, 51, 52, 53])
def test_tc_t02_blank_description_stays_blank_and_row_is_kept(run, excel_row):
    assert src(run, excel_row)["DESCRIPTION"].strip() == ""
    assert run["by_row"][excel_row]["DESCRIPTION"] == ""  # validation (VAL-C-002) rejects it later


def test_tc_t02_blank_uom_and_class_are_blank_and_logged(run):
    assert run["by_row"][64]["PRIMARY_UOM_NAME"] == ""
    assert run["by_row"][69]["ITEM_CLASS_NAME"] == ""
    assert log_for(run, 64, rule_id="TR-004", action="UNMAPPED", field="PRIMARY_UOM_NAME")
    assert log_for(run, 69, rule_id="TR-005", action="UNMAPPED", field="ITEM_CLASS_NAME")
    assert run["cats"][[r["SOURCE_ROW_NUMBER"] for r in run["staging"]].index("68")]["CATEGORY_NAME"] == ""


def test_tc_t03_boundary_values(run):
    assert len(run["by_row"][83]["ITEM_NUMBER"]) == 1
    assert len(run["by_row"][84]["ITEM_NUMBER"]) == 40
    assert len(run["by_row"][85]["DESCRIPTION"]) == 240
    assert len(run["by_row"][86]["DESCRIPTION"]) == 241  # over the limit: not truncated, validation reports it
    assert (run["by_row"][87]["LIST_PRICE_PER_UNIT"], run["by_row"][87]["UNIT_WEIGHT"]) == ("0", "0")
    assert (run["by_row"][88]["LIST_PRICE_PER_UNIT"], run["by_row"][88]["UNIT_WEIGHT"]) == ("9999999.99", "99999.999")
    assert run["by_row"][89]["LIST_PRICE_PER_UNIT"].startswith("-")  # negative price passes through for validation
    assert len(src(run, 90)["LONG_DESCRIPTION"]) == 2000
    assert len(run["by_row"][90]["LONG_DESCRIPTION"]) == 2000


@pytest.mark.parametrize("excel_row,field,out_field", [
    (62, "PRIMARY_UOM_CODE", "PRIMARY_UOM_NAME"), (63, "PRIMARY_UOM_CODE", "PRIMARY_UOM_NAME"),
    (65, "PRIMARY_UOM_CODE", "PRIMARY_UOM_NAME"), (67, "ITEM_CLASS_CODE", "ITEM_CLASS_NAME"),
    (68, "ITEM_CLASS_CODE", "ITEM_CLASS_NAME"), (73, "INVENTORY_ITEM_STATUS_CODE", "INVENTORY_ITEM_STATUS_CODE"),
    (74, "ORGANIZATION_CODE", "ORGANIZATION_CODE"), (75, "ITEM_TYPE", "USER_ITEM_TYPE"),
])
def test_tc_t04_unknown_code_maps_to_blank_and_is_logged(run, excel_row, field, out_field):
    assert field in src(run, excel_row)
    assert run["by_row"][excel_row][out_field] == ""
    entries = [e for e in log_for(run, excel_row, action="UNMAPPED") if e["field"] == out_field]
    assert len(entries) >= 1
    assert entries[0]["after"] == "" and entries[0]["rule_id"].startswith("TR-")


@pytest.mark.parametrize("excel_row", [70, 71])
def test_tc_t05_retired_item_class_maps_to_blank(run, excel_row):
    assert src(run, excel_row)["ITEM_CLASS_CODE"] == "OBS-CLASS"
    assert run["by_row"][excel_row]["ITEM_CLASS_NAME"] == ""
    entry = log_for(run, excel_row, rule_id="TR-005", action="UNMAPPED")[0]
    assert entry["before"] == "OBS-CLASS" and "retired" in entry["message"]


def test_tc_t06_case_and_whitespace_variants_resolve(run):
    assert src(run, 66)["PRIMARY_UOM_CODE"] == " ea "
    assert run["by_row"][66]["PRIMARY_UOM_NAME"] == "Ea"
    assert src(run, 72)["ITEM_CLASS_CODE"] == " mro-sup "
    assert run["by_row"][72]["ITEM_CLASS_NAME"] == "MRO Supplies"
    assert not log_for(run, 66, field="PRIMARY_UOM_NAME", action="UNMAPPED")


def test_tc_t07_exact_duplicates_excluded_and_business_key_duplicates_kept(run):
    excluded = {int(e["EXCEL_ROW"]): e for e in run["excluded"] if e["EXCLUSION_RULE"] == "EX-001"}
    assert sorted(excluded) == [43, 44]
    assert excluded[43]["REASON"] == "identical to source row 3"  # Excel row 4
    assert excluded[44]["REASON"] == "identical to source row 18"  # Excel row 19
    assert 43 not in run["by_row"] and 44 not in run["by_row"]
    assert 4 in run["by_row"] and 19 in run["by_row"]  # first occurrences are kept
    keys = [(r["ORGANIZATION_CODE"], r["ITEM_NUMBER"]) for r in run["staging"]]
    for excel_row in (45, 46, 47, 48):
        key = (run["by_row"][excel_row]["ORGANIZATION_CODE"], run["by_row"][excel_row]["ITEM_NUMBER"])
        assert keys.count(key) == 2  # kept for VAL-U-001 to reject
    for excel_row in range(38, 43):  # multi-org rows are valid and kept
        assert excel_row in run["by_row"]


def test_tc_t08_parent_child_carried_to_staging(run):
    assert run["by_row"][94]["PARENT_ITEM_NUMBER"] == ""
    assert run["by_row"][95]["PARENT_ITEM_NUMBER"] == "FG-PUMP-8000"
    assert run["by_row"][96]["PARENT_ITEM_NUMBER"] == "FG-PUMP-8000"
    assert run["by_row"][97]["PARENT_ITEM_NUMBER"] == "FG-PUMP-9999"
    items = {(r["ORGANIZATION_CODE"], r["ITEM_NUMBER"]) for r in run["staging"]}
    assert ("MST", "FG-PUMP-8000") in items  # parent present in the load
    assert ("MST", "FG-PUMP-9999") not in items  # orphan: validation (VAL-B-010) rejects row 97
    assert all(r["PARENT_ITEM_NUMBER"] == r["PARENT_ITEM_NUMBER"].strip().upper() for r in run["staging"])
    assert "PARENT_ITEM_NUMBER" not in run["main"][0]  # not an FBDI column


def test_tc_t09_golden_records(run, sheets):
    assert len(sheets["GOLDEN_RECORDS"]) == 10
    for g in sheets["GOLDEN_RECORDS"]:
        row = run["by_row"][int(g["EXCEL_ROW"])]
        assert row["ITEM_NUMBER"] == g["SEGMENT1"]
        assert row["DESCRIPTION"] == g["EXPECTED_DESCRIPTION"]
        assert row["PRIMARY_UOM_NAME"] == g["EXPECTED_FUSION_UOM"]
        assert row["ITEM_CLASS_NAME"] == g["EXPECTED_FUSION_ITEM_CLASS"]
        assert row["INVENTORY_ITEM_STATUS_CODE"] == g["EXPECTED_FUSION_STATUS"]
        assert row["ORGANIZATION_CODE"] == g["EXPECTED_FUSION_ORG"]
        assert row["USER_ITEM_TYPE"] == g["EXPECTED_FUSION_ITEM_TYPE"]
        assert row["SOURCE_SYSTEM_REFERENCE"] == f"{g['ORGANIZATION_CODE']}-{g['INVENTORY_ITEM_ID']}"
        assert not [e for e in run["log"] if e["excel_row"] == int(g["EXCEL_ROW"]) and e["action"] in ("UNMAPPED", "INVALID")]


def test_tc_t10_special_characters_and_embedded_newline(run):
    # unicode survives unchanged through the UTF-8 round trip
    raw91 = src(run, 91)["DESCRIPTION"]
    assert any(ord(ch) > 127 for ch in raw91)
    assert run["by_row"][91]["DESCRIPTION"] == re.sub(r"\s+", " ", raw91.strip())
    # quotes, ampersand, comma and angle brackets survive CSV quoting
    assert run["by_row"][92]["DESCRIPTION"] == src(run, 92)["DESCRIPTION"] == 'Bracket "L" type, 3/4" & 1/2", <steel>'
    # embedded line break in the source is read as one record and collapsed by TR-003
    assert "\n" in src(run, 93)["DESCRIPTION"]
    assert run["by_row"][93]["DESCRIPTION"] == "Label holder second line of text"
    assert log_for(run, 93, rule_id="TR-003", field="DESCRIPTION")[0]["before"] == "Label holder\nsecond line of text"
    assert len(run["source"]) == 96
    for r in run["main"]:
        assert "\n" not in r["DESCRIPTION"] and "\r" not in r["DESCRIPTION"]


def test_tc_t11_dates_normalized_and_not_reordered(run):
    assert run["by_row"][2]["START_DATE_ACTIVE"] == "2015/01/05"
    assert run["by_row"][81]["START_DATE_ACTIVE"] == "2017/05/23"
    assert run["by_row"][81]["END_DATE_ACTIVE"] == "2022/01/31"  # active status with a past end date stays as is
    assert run["by_row"][82]["START_DATE_ACTIVE"] == "2017/06/03"
    assert run["by_row"][82]["END_DATE_ACTIVE"] == "2014/01/01"  # end before start is left for VAL-B-003
    assert run["by_row"][83]["END_DATE_ACTIVE"] == ""
    assert all(re.fullmatch(r"\d{4}/\d{2}/\d{2}", r["START_DATE_ACTIVE"]) for r in run["main"])


def test_tc_t12_flags_default_and_restrict(engine):
    pipeline = ["TR-001", "TR-002", "TR-010", "TR-009"]

    def flag(value):
        for rid in pipeline:
            value = engine.evaluate_example(rid, value)
        return value

    assert flag("") == "N"
    assert flag("   ") == "N"
    assert flag(" y ") == "Y"
    assert flag("n") == "N"
    assert flag("X") == ""


def test_tc_t12_flag_columns_populated_in_output(run):
    flags = ["INVENTORY_ITEM_FLAG", "STOCK_ENABLED_FLAG", "MTL_TRANSACTIONS_ENABLED_FLAG",
             "PURCHASING_ITEM_FLAG", "CUSTOMER_ORDER_FLAG", "SHIPPABLE_ITEM_FLAG"]
    assert all(r[f] in ("Y", "N") for r in run["main"] for f in flags)


def test_tc_t13_long_description_falls_back_to_description(run):
    for r in run["main"]:
        assert r["LONG_DESCRIPTION"] != "" or r["DESCRIPTION"] == ""
    blank_long = [i for i, r in enumerate(run["source"], start=2) if r["LONG_DESCRIPTION"].strip() == "" and i in run["by_row"]]
    for excel_row in blank_long:
        assert run["by_row"][excel_row]["LONG_DESCRIPTION"] == run["by_row"][excel_row]["DESCRIPTION"]
    assert run["by_row"][2]["LONG_DESCRIPTION"] == "Resistor, 100 ohm, 1/4W, 5% - standard catalog entry"


def test_tc_t14_source_system_reference(run):
    for r in run["staging"]:
        s = run["source"][int(r["SOURCE_ROW_NUMBER"]) - 1]
        assert r["SOURCE_SYSTEM_REFERENCE"] == f"{s['ORGANIZATION_CODE'].strip().upper()}-{re.sub(r'[^0-9]', '', s['INVENTORY_ITEM_ID'])}"
        assert r["SOURCE_SYSTEM_CODE"] == "EBS_R12"
    refs = [r["SOURCE_SYSTEM_REFERENCE"] for r in run["staging"]]
    assert len(refs) == len(set(refs))  # unique once exact duplicates are excluded


def test_tc_t15_inactive_and_obsolete_excluded(run):
    ex = [e for e in run["excluded"] if e["EXCLUSION_RULE"] == "EX-002"]
    assert [int(e["EXCEL_ROW"]) for e in ex] == [76, 77, 78, 79, 80]
    assert all(r not in run["by_row"] for r in range(76, 81))
    assert 81 in run["by_row"] and 82 in run["by_row"]  # active status, kept
    assert "Inactive" not in {r["INVENTORY_ITEM_STATUS_CODE"] for r in run["main"]}


def test_tc_t16_category_tab_one_row_per_item(run):
    assert len(run["cats"]) == len(run["main"])
    for m, c in zip(run["main"], run["cats"]):
        assert (c["ORGANIZATION_CODE"], c["ITEM_NUMBER"]) == (m["ORGANIZATION_CODE"], m["ITEM_NUMBER"])
        assert c["CATEGORY_NAME"] == m["ITEM_CLASS_NAME"]
        assert c["CATEGORY_SET_NAME"] == "Inventory Category"
        assert (c["TRANSACTION_TYPE"], c["BATCH_ID"]) == (m["TRANSACTION_TYPE"], m["BATCH_ID"])


# ---------------------------------------------------------------------------- exclusions straight from SKILL.md
def test_exclusion_expectations_in_skill_match_output(run, skill):
    for rule in skill.data("Transform")["transform"]["exclusions"]:
        expected = rule["expected"][0]
        got = sorted(int(e["EXCEL_ROW"]) for e in run["excluded"] if e["EXCLUSION_RULE"] == rule["id"])
        assert got == sorted(expected["excluded_excel_rows"])
        for kept in expected.get("kept_excel_rows", []):
            assert kept in run["by_row"]


def test_excluded_rows_are_not_in_any_output_and_all_rows_accounted(run):
    excluded_rows = {int(e["SOURCE_ROW_NUMBER"]) for e in run["excluded"]}
    kept_rows = {int(r["SOURCE_ROW_NUMBER"]) for r in run["staging"]}
    assert excluded_rows.isdisjoint(kept_rows)
    assert excluded_rows | kept_rows == set(range(1, 97))


def test_exclusion_priority_exact_duplicate_before_inactive(workbook_path, tmp_path):
    """A row matching both exclusions is counted once, under the first rule in SKILL order."""
    source_csv = tmp_path / "s.csv"
    loader.extract(workbook_path, source_csv)
    rows = read_csv(source_csv)
    inactive = rows[75 - 1]  # Excel row 76 (Inactive)
    with source_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows + [inactive])
    res = Transformer(SKILL_PATH, source_csv=source_csv, workbook=workbook_path, output_dir=tmp_path / "o").run()
    assert res.source_rows == 97
    last = [e for e in res.excluded if e["SOURCE_ROW_NUMBER"] == 97]
    assert len(last) == 1 and last[0]["EXCLUSION_RULE"] == "EX-001"
    assert len(res.excluded) == 8


# ---------------------------------------------------------------------------- execution log traceability
def test_log_records_are_complete(run):
    required = {"seq", "run_id", "rule_id", "rule_type", "action", "source_row_number", "excel_row", "record_key",
                "tab", "mapping_id", "field", "source_field", "before", "after", "message"}
    assert run["log"]
    assert all(required <= set(e) for e in run["log"])
    assert [e["seq"] for e in run["log"]] == list(range(1, len(run["log"]) + 1))
    assert all(e["excel_row"] == e["source_row_number"] + 1 for e in run["log"])
    assert all(e["record_key"] for e in run["log"])


def test_log_rule_ids_trace_to_skill(run, skill):
    t = skill.data("Transform")["transform"]
    skill_ids = {r["id"] for r in t["rules"]} | {r["id"] for r in t["exclusions"]}
    logged = {e["rule_id"] for e in run["log"]}
    assert logged <= skill_ids
    mapped = {rid for m in skill.data("Mapping")["mapping"] for rid in m.get("rules", [])}
    assert mapped | {r["id"] for r in t["exclusions"]} <= set(run["summary"]["rule_stats"])
    assert {"TR-001", "TR-003", "TR-004", "TR-005", "TR-007", "TR-011", "TR-014", "EX-001", "EX-002"} <= logged


def test_log_mapping_ids_trace_to_skill_mapping(run, skill):
    mapping = {m["id"]: m for m in skill.data("Mapping")["mapping"]}
    for e in run["log"]:
        if e["mapping_id"]:
            m = mapping[e["mapping_id"]]
            assert (m["tab"], m["target"]) == (e["tab"], e["field"])
            assert e["rule_id"] in m["rules"] or e["rule_id"] in str(
                skill.data("Transform")["transform"]["rules"])  # nested rules of concat parts


def test_log_before_and_after_reproduce_the_output(run):
    """The last logged `after` of each mapped field equals the value written to the tab."""
    last = {}
    for e in run["log"]:
        if e["tab"] == MAIN and e["mapping_id"]:
            last[(e["excel_row"], e["field"])] = e["after"]
    assert last
    for (excel_row, fld), after in last.items():
        assert run["by_row"][excel_row][fld] == after


def test_log_example_row_48_trace(run):
    entries = [e for e in log_for(run, 48, tab=MAIN, field="ITEM_NUMBER")]
    assert [(e["rule_id"], e["before"], e["after"]) for e in entries] == [
        ("TR-001", " mr-wpe-5003 ", "mr-wpe-5003"), ("TR-002", "mr-wpe-5003", "MR-WPE-5003")]
    assert all(e["mapping_id"] == "M-004" and e["record_key"] == "IO3|MR-WPE-5003" for e in entries)


def test_exclusion_log_entries(run):
    ex = [e for e in run["log"] if e["action"] == "EXCLUDED"]
    assert sorted(e["excel_row"] for e in ex) == [43, 44, 76, 77, 78, 79, 80]
    assert {e["rule_id"] for e in ex} == {"EX-001", "EX-002"}
    assert all((e["before"], e["after"]) == ("included", "excluded") for e in ex)
    assert run["summary"]["rule_stats"]["EX-001"]["excluded"] == 2


def test_unmapped_counts_match_sample_profile(run):
    unmapped = [e for e in run["log"] if e["action"] == "UNMAPPED"]
    by_rule = {}
    for e in unmapped:
        by_rule[e["rule_id"]] = by_rule.get(e["rule_id"], 0) + 1
    # main tab + category tab both resolve the class, so TR-005 is logged twice per bad row
    assert by_rule["TR-004"] == 4  # EACH, XX, blank, PCS
    assert by_rule["TR-005"] == 10  # 5 bad class rows x 2 tabs (ZZ-999, UNKNOWN, blank, OBS-CLASS x2)
    assert by_rule["TR-006"] == 1 and by_rule["TR-008"] == 1
    assert by_rule["TR-007"] == 2  # unknown org on both tabs


def test_run_is_deterministic(workbook_path, tmp_path, run):
    src_copy = tmp_path / "source_items.csv"
    shutil.copy(run["out"] / "source_items.csv", src_copy)
    Transformer(SKILL_PATH, source_csv=src_copy, workbook=workbook_path, output_dir=tmp_path / "again").run()
    for name in ("EgpSystemItemsInterface.csv", "EgpItemCategoriesInterface.csv", "staging_items.csv",
                 "excluded_items.csv", "execution_log.jsonl"):
        assert (tmp_path / "again" / name).read_bytes() == (run["out"] / name).read_bytes()


# ---------------------------------------------------------------------------- handler edge cases
def test_date_edge_cases(engine):
    assert engine.evaluate_example("TR-011", " 2015-01-05 ") == "2015/01/05"
    assert engine.evaluate_example("TR-011", "13/45/2020") == ""
    assert engine.evaluate_example("TR-011", "2024-02-30") == ""
    assert engine.evaluate_example("TR-011", "02/29/2024") == "2024/02/29"


def test_lookup_blank_input_and_retired_flags(engine):
    assert engine.evaluate_example("TR-005", "   ") == ""
    assert engine.evaluate_example("TR-005", "obs-class") == ""
    assert engine.evaluate_example("TR-007", " io2 ") == "DAL"


def test_digits_only_and_regex_edge_cases(engine):
    assert engine.evaluate_example("TR-013", "") == ""
    assert engine.evaluate_example("TR-013", "abc") == ""
    assert engine.evaluate_example("TR-003", "a\t\tb\r\nc") == "a b c"
    assert engine.evaluate_example("TR-003", "ünï  çödé") == "ünï çödé"


def test_parameters_are_substituted_into_constants(workbook_path, tmp_path):
    t = Transformer(SKILL_PATH, workbook=workbook_path, output_dir=tmp_path, params={"BATCH_ID": "42"})
    t.run()
    assert {r["BATCH_ID"] for r in read_csv(tmp_path / "EgpSystemItemsInterface.csv")} == {"42"}
    assert {r["BATCH_ID"] for r in read_csv(tmp_path / "EgpItemCategoriesInterface.csv")} == {"42"}
