"""Reconciliation tests (Sub-Task 4): TC-V09 and TC-V13 of the SKILL.md traceability table."""
import json
import shutil

import pytest

import reconciler
from reconciler import ReconcileError, Reconciler
from vhelpers import CATS, MAIN, SKILL_PATH, read_csv, write_csv, header_of


def checks(report):
    return {c["id"]: c for c in report["checks"]}


@pytest.fixture()
def copy_out(pipeline, tmp_path):
    dst = tmp_path / "out"
    shutil.copytree(pipeline["out"], dst)
    return dst


def run_rec(out):
    return Reconciler(SKILL_PATH, out).run()


# ---------------------------------------------------------------------------- TC-V09
def test_tc_v09_source_equals_accepted_plus_rejected_plus_excluded(pipeline):
    e = pipeline["recon"]["equation"]
    assert e == {"source": 96, "accepted": 64, "rejected": 25, "excluded": 7, "sum": 96, "holds": True}
    assert pipeline["recon"]["status"] == "BALANCED" and pipeline["recon"]["balanced"] is True
    c = checks(pipeline["recon"])["VAL-R-001"]
    assert c["status"] == "PASS" and c["expected"] == c["actual"] == 96


def test_tc_v09_every_source_row_is_in_exactly_one_bucket(pipeline):
    r = pipeline["recon"]
    acc = {int(x["SOURCE_ROW_NUMBER"]) for x in pipeline["validated_staging"]}
    rej = {x["source_row"] for x in r["rejected_rows_detail"]}
    exc = {x["source_row"] for x in r["excluded_rows_detail"]}
    assert not (acc & rej) and not (acc & exc) and not (rej & exc)
    assert acc | rej | exc == set(range(1, 97))
    assert checks(r)["REC-001"]["status"] == "PASS"


def test_tc_v09_excluded_and_rejected_details(pipeline):
    r = pipeline["recon"]
    assert {x["excel_row"] for x in r["excluded_rows_detail"]} == {43, 44, 76, 77, 78, 79, 80}
    assert {x["rule"] for x in r["excluded_rows_detail"]} == {"EX-001", "EX-002"}
    stage = {p["stage"]: p for p in r["pipeline"]}
    assert stage["excluded"]["by_rule"] == {"EX-001": 2, "EX-002": 5}
    assert stage["source"]["rows"] == 96 and stage["transformed"]["rows"] == 89 and stage["accepted"]["rows"] == 64
    assert stage["rejected"]["by_reason"] == {"ERROR": 25}


def test_tc_v09_reads_transformer_summary(pipeline):
    summary = json.loads((pipeline["out"] / "transform_summary.json").read_text(encoding="utf-8"))
    assert summary["source_rows"] == pipeline["recon"]["equation"]["source"]
    assert summary["excluded_rows"] == pipeline["recon"]["equation"]["excluded"]
    assert checks(pipeline["recon"])["REC-002"]["status"] == "PASS"


# ---------------------------------------------------------------------------- TC-V13
def test_tc_v13_per_tab_count_reconciliation(pipeline):
    c = checks(pipeline["recon"])
    assert c["VAL-R-002"]["expected"] == 89 and c["VAL-R-002"]["actual"] == 89 and c["VAL-R-002"]["status"] == "PASS"
    assert c["VAL-R-003"]["expected"] == c["VAL-R-003"]["actual"] == 89 and c["VAL-R-003"]["status"] == "PASS"
    tabs = pipeline["recon"]["tab_accounting"]
    assert tabs[MAIN] == {"transformed": 89, "validated": 64, "dropped_with_rejected_records": 25}
    assert tabs[CATS] == {"transformed": 89, "validated": 64, "dropped_with_rejected_records": 25}


def test_tc_v13_completeness_ratio_in_validation_report(pipeline):
    c = pipeline["report"]["summary"]["completeness"]
    assert c["transformed"]["ratio"] < c["threshold"] <= c["validated_set"]["ratio"]


def test_all_checks_pass_on_sample(pipeline):
    assert pipeline["recon"]["failed_checks"] == []
    assert all(c["status"] == "PASS" for c in pipeline["recon"]["checks"])
    assert {"VAL-R-001", "VAL-R-002", "VAL-R-003", "REC-001", "REC-005", "REC-006", "REC-007"} <= set(checks(pipeline["recon"]))


# ---------------------------------------------------------------------------- negative cases
def test_negative_missing_rejected_row_unbalances(copy_out):
    rows = read_csv(copy_out / "rejected_rows.csv")
    write_csv(copy_out / "rejected_rows.csv", header_of(copy_out / "rejected_rows.csv"), rows[:-1])
    rep = run_rec(copy_out)
    c = checks(rep)
    assert rep["status"] == "NOT_BALANCED"
    assert c["VAL-R-001"]["status"] == "FAIL" and c["VAL-R-001"]["actual"] == 95
    assert c["REC-001"]["status"] == "FAIL" and c["REC-003"]["status"] == "FAIL"


def test_negative_row_counted_in_two_buckets(copy_out):
    rows = read_csv(copy_out / "rejected_rows.csv")
    rows[0]["SOURCE_ROW_NUMBER"] = read_csv(copy_out / "excluded_items.csv")[0]["SOURCE_ROW_NUMBER"]
    write_csv(copy_out / "rejected_rows.csv", header_of(copy_out / "rejected_rows.csv"), rows)
    c = checks(run_rec(copy_out))
    assert c["VAL-R-001"]["status"] == "PASS"       # counts still add up ...
    assert c["REC-001"]["status"] == "FAIL"         # ... but the row-level partition catches the overlap


def test_negative_excluded_row_dropped(copy_out):
    rows = read_csv(copy_out / "excluded_items.csv")
    write_csv(copy_out / "excluded_items.csv", header_of(copy_out / "excluded_items.csv"), rows[:-1])
    rep = run_rec(copy_out)
    c = checks(rep)
    assert rep["balanced"] is False
    assert c["VAL-R-001"]["status"] == "FAIL" and c["VAL-R-002"]["status"] == "FAIL" and c["REC-002"]["status"] == "FAIL"


def test_negative_category_tab_count_differs(copy_out):
    rows = read_csv(copy_out / "EgpItemCategoriesInterface.csv")
    write_csv(copy_out / "EgpItemCategoriesInterface.csv", header_of(copy_out / "EgpItemCategoriesInterface.csv"), rows[:-1])
    c = checks(run_rec(copy_out))
    assert c["VAL-R-003"]["status"] == "FAIL" and c["REC-004"]["status"] == "FAIL"


def test_negative_validated_set_row_removed(copy_out):
    f = copy_out / "validated" / "EgpSystemItemsInterface.csv"
    write_csv(f, header_of(f), read_csv(f)[:-1])
    c = checks(run_rec(copy_out))
    assert c["VAL-R-001"]["status"] == "FAIL" and c["REC-003"]["status"] == "FAIL" and c["REC-005"]["status"] == "FAIL"


def test_negative_unresolved_errors_in_validation_report(copy_out):
    p = copy_out / "validation_report.json"
    rep = json.loads(p.read_text(encoding="utf-8"))
    rep["unresolved_errors"] = 3
    p.write_text(json.dumps(rep), encoding="utf-8")
    r = run_rec(copy_out)
    assert checks(r)["REC-007"]["status"] == "FAIL" and r["status"] == "NOT_BALANCED"


def test_missing_validation_report_is_a_warning_only(copy_out):
    (copy_out / "validation_report.json").unlink()
    rep = run_rec(copy_out)
    assert checks(rep)["REC-006"]["severity"] == "WARNING" and rep["balanced"] is True


# ---------------------------------------------------------------------------- inputs, SKILL contract, CLI
def test_rules_come_from_skill_validate_section(pipeline):
    ids = {r["id"] for r in pipeline["reconciler"].rules}
    assert ids == {"VAL-R-001", "VAL-R-002", "VAL-R-003"}


def test_unsupported_reconcile_kind_refused(tmp_path):
    text = SKILL_PATH.read_text(encoding="utf-8").replace("kind: source_total", "kind: nonsense")
    alt = tmp_path / "SKILL.md"
    alt.write_text(text, encoding="utf-8")
    with pytest.raises(ReconcileError, match="nonsense"):
        Reconciler(alt, tmp_path)


def test_missing_input_raises(tmp_path):
    with pytest.raises(ReconcileError, match="not found"):
        Reconciler(SKILL_PATH, tmp_path).run()


def test_report_files_written(pipeline):
    out = pipeline["out"]
    rep = json.loads((out / "reconciliation_report.json").read_text(encoding="utf-8"))
    assert rep["equation"]["holds"] is True and rep["signoff"]["gate"] == "PKG-008"
    md = (out / "reconciliation_report.md").read_text(encoding="utf-8")
    for needle in ("# Reconciliation Report", "source 96 = accepted 64 + rejected 25 + excluded 7", "## Checks", "## Sign-off gate"):
        assert needle in md


def test_cli_exit_codes(pipeline, copy_out, tmp_path, capsys):
    assert reconciler.main(["--skill", str(SKILL_PATH), "--output-dir", str(copy_out)]) == 0
    assert "BALANCED" in capsys.readouterr().out
    rows = read_csv(copy_out / "rejected_rows.csv")
    write_csv(copy_out / "rejected_rows.csv", header_of(copy_out / "rejected_rows.csv"), rows[:-1])
    assert reconciler.main(["--skill", str(SKILL_PATH), "--output-dir", str(copy_out)]) == 1
    assert reconciler.main(["--skill", str(SKILL_PATH), "--output-dir", str(tmp_path / "nothing")]) == 2
