"""Reconciler: prove that source rows = accepted + rejected + excluded.

Inputs (all in the output folder, written by the transformer and the validator):
    source_items.csv                  source rows (counted with the csv module, embedded line breaks are safe)
    transform_summary.json            source, excluded and transformed counts of the transformer
    excluded_items.csv                rows removed by the exclusion rules (EX-001, EX-002)
    rejected_rows.csv                 records rejected by validation (RECORD_TYPE ITEM)
    <tab>.csv, staging_items.csv      transformed tabs (before validation)
    validated/<tab>.csv, validated/staging_items.csv   the validated set (accepted records)
    validation_report.json            optional, cross-checked when present

The reconciliation rules come from the ``VAL-R-nnn`` entries (layer ``reconciliation``) of the SKILL.md
Validate section, read with ``skill_parser``:
    source_total        source rows = accepted + rejected + excluded
    tab_count           main tab rows = source rows - excluded rows
    tab_count_equals    category tab rows = main tab rows
Extra proof checks (set based, not only counts): every source row number 1..N appears in exactly one of
accepted, rejected, excluded; the transformer summary and the files agree; the validated set is the transformed
set minus the rejected records.

Output: ``reconciliation_report.json`` and ``reconciliation_report.md`` in the output folder.

Usage:
    python engine/reconciler.py [--skill PATH] [--output-dir DIR]
Exit code: 0 = balanced, 1 = not balanced (any ERROR check failed), 2 = missing input or SKILL problem.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from skill_parser import SkillDoc, load_skill

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
SUMMARY_FILE = "transform_summary.json"
EXCLUDED_FILE = "excluded_items.csv"
REJECTED_FILE = "rejected_rows.csv"
VALIDATION_REPORT = "validation_report.json"
VALIDATED_DIR = "validated"
REPORT_JSON = "reconciliation_report.json"
REPORT_MD = "reconciliation_report.md"
RECONCILE_KINDS = {"source_total", "tab_count", "tab_count_equals"}


class ReconcileError(Exception):
    """An input file or the SKILL.md cannot be used for reconciliation."""


@dataclass
class Check:
    id: str
    severity: str
    kind: str
    description: str
    expected: Any
    actual: Any
    passed: bool
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "severity": self.severity, "kind": self.kind, "description": self.description,
                "expected": self.expected, "actual": self.actual, "status": "PASS" if self.passed else "FAIL",
                "detail": self.detail}


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise ReconcileError(f"Input file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [{k: (v if v is not None else "") for k, v in r.items()} for r in csv.DictReader(fh, restval="")]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ReconcileError(f"Input file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _int_set(rows: list[dict[str, str]], col: str) -> list[int]:
    out = []
    for r in rows:
        try:
            out.append(int(r[col]))
        except (KeyError, ValueError) as exc:
            raise ReconcileError(f"Column {col} missing or not a number in a row: {r}") from exc
    return out


class Reconciler:
    def __init__(self, skill_path: Path | str = DEFAULT_SKILL, output_dir: Path | str = DEFAULT_OUTPUT_DIR):
        self.skill_path = Path(skill_path)
        if not self.skill_path.exists():
            raise ReconcileError(f"SKILL file not found: {self.skill_path}")
        self.doc: SkillDoc = load_skill(self.skill_path)
        self.obj = self.doc.data("Object").get("object") or {}
        self.target = self.doc.data("Target").get("target") or {}
        rules = (self.doc.data("Validate").get("validate") or {}).get("rules") or []
        self.rules = [r for r in rules if r.get("layer") == "reconciliation"]
        if not self.rules:
            raise ReconcileError("SKILL.md has no reconciliation rules (layer: reconciliation) in Validate")
        for r in self.rules:
            if r["check"].get("type") != "reconcile" or r["check"].get("kind") not in RECONCILE_KINDS:
                raise ReconcileError(f"Rule {r['id']}: unsupported reconcile kind {r['check'].get('kind')!r}")
        self.tabs = [t for t in self.target.get("tabs") or [] if t.get("in_scope", True)]
        self.main_tab = next((t for t in self.tabs if t.get("required")), self.tabs[0])["name"]
        self.tab_files = {t["name"]: t["file"] for t in self.tabs}
        self.staging_file = (self.target.get("staging") or {}).get("file", "staging_items.csv")
        self.output_dir = Path(output_dir)
        self.source_file = self.output_dir / Path(self.obj.get("source_file", "output/source_items.csv")).name

    # ------------------------------------------------------------------ data
    def collect(self) -> dict[str, Any]:
        out = self.output_dir
        source = read_csv_rows(self.source_file)
        summary = read_json(out / SUMMARY_FILE)
        excluded = read_csv_rows(out / EXCLUDED_FILE)
        rejected_all = read_csv_rows(out / REJECTED_FILE)
        rejected = [r for r in rejected_all if r.get("RECORD_TYPE") == "ITEM"]
        orphans = [r for r in rejected_all if r.get("RECORD_TYPE") != "ITEM"]
        transformed = {n: len(read_csv_rows(out / f)) for n, f in self.tab_files.items()}
        validated = {n: len(read_csv_rows(out / VALIDATED_DIR / f)) for n, f in self.tab_files.items()}
        staging = read_csv_rows(out / self.staging_file)
        staging_val = read_csv_rows(out / VALIDATED_DIR / self.staging_file)
        report_path = out / VALIDATION_REPORT
        return {"source": source, "summary": summary, "excluded": excluded, "rejected": rejected, "orphans": orphans,
                "transformed": transformed, "validated": validated, "staging": staging, "staging_val": staging_val,
                "validation_report": read_json(report_path) if report_path.exists() else None}

    # ------------------------------------------------------------------ checks
    def run(self) -> dict[str, Any]:
        d = self.collect()
        n_source = len(d["source"])
        n_excl, n_rej, n_acc = len(d["excluded"]), len(d["rejected"]), d["validated"][self.main_tab]
        n_main = d["transformed"][self.main_tab]
        checks: list[Check] = []

        def add(rid, sev, kind, desc, expected, actual, detail=""):
            checks.append(Check(rid, sev, kind, desc, expected, actual, expected == actual, detail))

        for rule in self.rules:
            kind, sev, rid = rule["check"]["kind"], rule["severity"], rule["id"]
            if kind == "source_total":
                add(rid, sev, kind, rule["logic"], n_source, n_acc + n_rej + n_excl,
                    f"source {n_source} = accepted {n_acc} + rejected {n_rej} + excluded {n_excl}")
            elif kind == "tab_count":
                add(rid, sev, kind, rule["logic"], n_source - n_excl, d["transformed"][rule["tab"]],
                    f"{rule['tab']} rows {d['transformed'][rule['tab']]} vs source {n_source} - excluded {n_excl}")
            elif kind == "tab_count_equals":
                other = rule["check"]["other_tab"]
                add(rid, sev, kind, rule["logic"], d["transformed"][other], d["transformed"][rule["tab"]],
                    f"{rule['tab']} rows vs {other} rows")

        # set based proof: every source row number 1..N is in exactly one bucket
        acc_ids = _int_set(d["staging_val"], "SOURCE_ROW_NUMBER")
        rej_ids = _int_set(d["rejected"], "SOURCE_ROW_NUMBER")
        exc_ids = _int_set(d["excluded"], "SOURCE_ROW_NUMBER")
        universe = set(range(1, n_source + 1))
        buckets = Counter(acc_ids) + Counter(rej_ids) + Counter(exc_ids)
        dupes = sorted(k for k, v in buckets.items() if v > 1)
        missing = sorted(universe - set(buckets))
        extra = sorted(set(buckets) - universe)
        add("REC-001", "ERROR", "partition", "Every source row number appears in exactly one of accepted, rejected, excluded.",
            0, len(dupes) + len(missing) + len(extra),
            f"in more than one bucket: {dupes[:10]}; missing: {missing[:10]}; not in source: {extra[:10]}")
        # transformer summary and files agree
        sm = d["summary"]
        add("REC-002", "ERROR", "summary_agrees", "transform_summary.json agrees with source_items.csv, excluded_items.csv and the tab files.",
            {"source_rows": n_source, "excluded_rows": n_excl, "transformed_rows": n_main, "staging_rows": len(d["staging"])},
            {"source_rows": sm.get("source_rows"), "excluded_rows": sm.get("excluded_rows"),
             "transformed_rows": sm.get("transformed_rows"), "staging_rows": sm.get("staging_rows")})
        # transformed set = validated set + rejected records
        add("REC-003", "ERROR", "validated_set", "Transformed rows = validated rows + rejected records (main tab).",
            n_main, n_acc + n_rej, f"transformed {n_main}; validated {n_acc}; rejected {n_rej}")
        for tab in self.tab_files:
            if tab == self.main_tab:
                continue
            dropped = d["transformed"][tab] - d["validated"][tab]
            add("REC-004", "ERROR", "validated_tab", f"{tab}: rows of rejected records are removed, one row per rejected record.",
                n_rej, dropped, f"{tab} transformed {d['transformed'][tab]}, validated {d['validated'][tab]}")
        # staging rows follow the main tab in both sets
        add("REC-005", "ERROR", "staging_follows_main", "Staging rows equal main tab rows (transformed and validated).",
            [n_main, n_acc], [len(d["staging"]), len(d["staging_val"])])
        # validation report agrees with the rejected rows file
        vr = d["validation_report"]
        if vr is not None:
            s = vr["summary"]
            add("REC-006", "ERROR", "validation_report_agrees", "validation_report.json agrees with rejected_rows.csv and the validated set.",
                {"records_total": n_main, "records_accepted": n_acc, "records_rejected": n_rej},
                {"records_total": s["records_total"], "records_accepted": s["records_accepted"], "records_rejected": s["records_rejected"]})
            add("REC-007", "ERROR", "no_unresolved_errors", "Validation reports no unresolved ERROR.", 0, vr.get("unresolved_errors"))
        else:
            checks.append(Check("REC-006", "WARNING", "validation_report_agrees",
                                "validation_report.json is present.", True, False, False, "Run engine/validator.py first."))

        failed = [c for c in checks if not c.passed]
        errors = [c for c in failed if c.severity == "ERROR"]
        exc_by_rule = Counter(r["EXCLUSION_RULE"] for r in d["excluded"])
        rej_by_rule: Counter = Counter()
        for r in d["rejected"]:
            for rid in filter(None, r.get("ERROR_RULES", "").split(";")):
                rej_by_rule[rid] += 1
        rej_by_reason = Counter(r["REJECT_REASON"] for r in d["rejected"])
        balanced = not errors
        report = {
            "report": "reconciliation_report", "skill_name": self.doc.front_matter.get("name"),
            "skill_version": self.doc.front_matter.get("version"), "skill_status": self.doc.front_matter.get("status"),
            "run_id": sm.get("run_id"), "status": "BALANCED" if balanced else "NOT_BALANCED", "balanced": balanced,
            "equation": {"source": n_source, "accepted": n_acc, "rejected": n_rej, "excluded": n_excl,
                         "sum": n_acc + n_rej + n_excl, "holds": n_source == n_acc + n_rej + n_excl},
            "pipeline": [
                {"stage": "source", "file": self.source_file.name, "rows": n_source},
                {"stage": "excluded", "file": EXCLUDED_FILE, "rows": n_excl, "by_rule": dict(sorted(exc_by_rule.items()))},
                {"stage": "transformed", "file": self.tab_files[self.main_tab], "rows": n_main},
                {"stage": "rejected", "file": REJECTED_FILE, "rows": n_rej, "by_reason": dict(sorted(rej_by_reason.items())),
                 "records_by_rule": dict(sorted(rej_by_rule.items()))},
                {"stage": "accepted", "file": f"{VALIDATED_DIR}/{self.tab_files[self.main_tab]}", "rows": n_acc},
            ],
            "tab_accounting": {n: {"transformed": d["transformed"][n], "validated": d["validated"][n],
                                   "dropped_with_rejected_records": d["transformed"][n] - d["validated"][n]} for n in self.tab_files},
            "orphan_rows_rejected_outside_equation": len(d["orphans"]),
            "excluded_rows_detail": [{"source_row": int(r["SOURCE_ROW_NUMBER"]), "excel_row": int(r["EXCEL_ROW"]),
                                      "key": r["RECORD_KEY"], "rule": r["EXCLUSION_RULE"]} for r in d["excluded"]],
            "rejected_rows_detail": [{"source_row": int(r["SOURCE_ROW_NUMBER"]), "excel_row": int(r["EXCEL_ROW"]),
                                      "key": r["RECORD_KEY"], "reason": r["REJECT_REASON"], "rules": r["ERROR_RULES"]} for r in d["rejected"]],
            "checks": [c.as_dict() for c in checks],
            "failed_checks": [c.id for c in failed],
            "signoff": {"required": True, "gate": "PKG-008", "status": "PENDING",
                        "note": "Business stakeholder sign-off on the validation and reconciliation reports is a manual gate before packaging."},
        }
        return report

    # ------------------------------------------------------------------ output
    def write(self, report: dict[str, Any]) -> dict[str, str]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / REPORT_JSON).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (self.output_dir / REPORT_MD).write_text(render_md(report), encoding="utf-8")
        return {"json": REPORT_JSON, "md": REPORT_MD}


def render_md(report: dict[str, Any]) -> str:
    e = report["equation"]
    L = [f"# Reconciliation Report: {report['skill_name']} v{report['skill_version']} ({report['skill_status']})", "",
         f"Status: **{report['status']}**. Run id: {report['run_id']}.", "",
         "## Row accounting", "",
         f"**source {e['source']} = accepted {e['accepted']} + rejected {e['rejected']} + excluded {e['excluded']}**"
         f" (sum {e['sum']}, {'holds' if e['holds'] else 'DOES NOT HOLD'}).", "",
         "| Stage | File | Rows | Detail |", "|---|---|---|---|"]
    for p in report["pipeline"]:
        detail = ", ".join(f"{k} {v}" for k, v in (p.get("by_rule") or p.get("by_reason") or {}).items())
        L.append(f"| {p['stage']} | `{p['file']}` | {p['rows']} | {detail} |")
    L += ["", "## Per tab", "", "| Tab | Transformed | Validated | Dropped with rejected records |", "|---|---|---|---|"]
    for n, t in report["tab_accounting"].items():
        L.append(f"| {n} | {t['transformed']} | {t['validated']} | {t['dropped_with_rejected_records']} |")
    L += ["", "## Checks", "", "| Check | Severity | Status | Description | Expected | Actual |", "|---|---|---|---|---|---|"]
    for c in report["checks"]:
        L.append(f"| {c['id']} | {c['severity']} | {c['status']} | {c['description']} | `{json.dumps(c['expected'])}` | `{json.dumps(c['actual'])}` |")
    L += ["", "## Excluded rows", ""]
    if report["excluded_rows_detail"]:
        L += ["| Excel row | Key | Rule |", "|---|---|---|"] + [f"| {r['excel_row']} | {r['key']} | {r['rule']} |" for r in report["excluded_rows_detail"]]
    else:
        L.append("None.")
    L += ["", "## Rejected rows", ""]
    if report["rejected_rows_detail"]:
        L += ["| Excel row | Key | Reason | Rules |", "|---|---|---|---|"]
        L += [f"| {r['excel_row']} | {r['key']} | {r['reason']} | {r['rules'] or '-'} |" for r in report["rejected_rows_detail"]]
    else:
        L.append("None.")
    L += ["", f"Category rows rejected without an item (outside the equation): {report['orphan_rows_rejected_outside_equation']}.",
          "", "## Sign-off gate", "",
          f"**{report['signoff']['gate']} status: {report['signoff']['status']}.** {report['signoff']['note']}", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Prove source rows = accepted + rejected + excluded.")
    ap.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="path to SKILL.md")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="folder with transformer and validator output")
    args = ap.parse_args(argv)
    try:
        rec = Reconciler(args.skill, args.output_dir)
        report = rec.run()
        rec.write(report)
    except (ReconcileError, OSError, ValueError, KeyError) as exc:
        print(f"Reconciliation failed: {exc}", file=sys.stderr)
        return 2
    e = report["equation"]
    print(f"source {e['source']} = accepted {e['accepted']} + rejected {e['rejected']} + excluded {e['excluded']} "
          f"(sum {e['sum']}) -> {'holds' if e['holds'] else 'DOES NOT HOLD'}")
    for c in report["checks"]:
        print(f"  {c['status']:<4} {c['id']} {c['kind']}: expected {json.dumps(c['expected'])}, actual {json.dumps(c['actual'])}")
    print(f"Reports: {args.output_dir / REPORT_JSON}, {args.output_dir / REPORT_MD}")
    print(f"Result: {report['status']}")
    return 0 if report["balanced"] else 1


if __name__ == "__main__":
    sys.exit(main())
