"""Validation engine: check the transformed FBDI tab CSVs against the Validate section of SKILL.md.

Everything the engine checks comes from ``skills/inventory-item/SKILL.md`` (read with ``skill_parser``):
the rules (``validate.rules``), the tab definitions and required columns (Target), the lookups (Transform)
and the CSV conventions (Package). No Oracle value is hardcoded here. The engine validates the output of
the transformer (``output/<tab>.csv`` and ``output/staging_items.csv``), never the raw source.

Layers: format, business, completeness, uniqueness (rules ``VAL-F/B/C/U-nnn``) with ERROR or WARNING
severity, including lookup (foreign key) checks, the category tab foreign key and the parent-child check.
Reconciliation rules (``VAL-R-nnn``) are evaluated by ``reconciler.py`` and only listed here.

Rejected-row policy (documented in every report)
------------------------------------------------
* The unit of rejection is the transformed item record: one main tab row plus its category tab row(s).
* A record with at least one failed ERROR rule is REJECTED: it is written to ``rejected_rows.csv`` and left out
  of the validated set. A WARNING never rejects a record; it is reported only.
* Cascade: a record whose parent item (VAL-B-010) was rejected is rejected too (reason CASCADE), so the
  validated set has no dangling parent reference. Category rows follow the item they belong to; a category row
  without an item in the main tab is rejected on its own (record type ORPHAN_CATEGORY).
* Duplicates keep the first occurrence (``validate.keep_policy_for_duplicates``); later rows are rejected.
* The clean records are written to ``output/validated/`` (same file names and columns as the transformer
  output). The validated set is validated again as proof; any ERROR left there is an UNRESOLVED error.
* Quarantined (rejected) ERRORs count as handled. Unresolved ERRORs are those still failing in the validated
  set after re-validation (record or dataset level); they block packaging (PKG-007). Stakeholder sign-off
  (PKG-008) is a manual gate recorded in the report.

Usage:
    python engine/validator.py [--skill PATH] [--output-dir DIR] [--workbook XLSX] [--as-of YYYY-MM-DD]
                               [--strict] [--quiet]
Exit code: 0 = validated set is clean (rejected rows may exist), 1 = unresolved ERRORs (or rejected rows with
``--strict``), 2 = input or SKILL problem (missing file, lint failed, bad header).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import linter
import loader
from skill_parser import SkillDoc, load_skill

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
REPORT_JSON = "validation_report.json"
REPORT_MD = "validation_report.md"
RESULTS_CSV = "validation_report_results.csv"
REJECTED_CSV = "rejected_rows.csv"
VALIDATED_DIR = "validated"
DEFERRED_LAYERS = {"reconciliation"}
REJECTED_META = ["RECORD_TYPE", "SOURCE_ROW_NUMBER", "EXCEL_ROW", "ROW_POSITION", "RECORD_KEY", "REJECT_REASON",
                 "ERROR_COUNT", "ERROR_RULES", "WARNING_RULES", "ERROR_MESSAGES"]
RESULT_COLUMNS = ["RULE_ID", "LAYER", "SEVERITY", "TAB", "ROW_POSITION", "SOURCE_ROW_NUMBER", "EXCEL_ROW",
                  "RECORD_KEY", "RESULT", "FIELDS", "VALUE", "MESSAGE"]
PARAM_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)$")
SIGNOFF = {
    "required": True,
    "gate": "PKG-008",
    "status": "PENDING",
    "note": "Business stakeholder sign-off on this validation report and the rejected rows is a MANUAL gate. "
            "It must be recorded before packaging (PKG-008). The packager also refuses to run while "
            "unresolved ERRORs exist (PKG-007).",
}
REJECTION_POLICY = [
    "A record is one main tab row plus its category tab rows. A record with at least one failed ERROR rule is REJECTED.",
    "Rejected records are written to rejected_rows.csv with the failing rule IDs and are NOT part of the validated set.",
    "A WARNING never rejects a record. Warnings are reported in the results and in the summary.",
    "Cascade: a child whose parent (VAL-B-010) was rejected is rejected too (reason CASCADE).",
    "Duplicates keep the first occurrence; later occurrences are rejected (validate.keep_policy_for_duplicates).",
    "Clean records are written to output/validated/ (same file names and columns as the transformer output).",
    "The validated set is validated again. Any ERROR left in it is UNRESOLVED and blocks packaging.",
]


class ValidationError(Exception):
    """The SKILL.md or an input file cannot be used for validation."""


class LintFailed(ValidationError):
    """The linter reported errors. Nothing is validated."""

    def __init__(self, result: linter.LintResult):
        super().__init__(f"SKILL lint failed with {len(result.errors)} error(s)")
        self.result = result


# ---------------------------------------------------------------------------- small helpers
def blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def norm(value: Any) -> str:
    return "" if value is None else str(value).strip().upper()


def to_decimal(value: Any) -> Decimal | None:
    text = "" if value is None else str(value).strip()
    if not NUMBER_RE.match(text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _date_spec(fmt: str) -> tuple[re.Pattern, str]:
    tokens = re.split(r"(YYYY|MM|DD)", fmt)
    rx = "^" + "".join({"YYYY": r"\d{4}", "MM": r"\d{2}", "DD": r"\d{2}"}.get(t, re.escape(t)) for t in tokens) + "$"
    py = "".join({"YYYY": "%Y", "MM": "%m", "DD": "%d"}.get(t, t) for t in tokens)
    return re.compile(rx), py


def parse_date(value: Any, fmt: str) -> dt.date | None:
    """Strict date parse: the text must match the format exactly (no unpadded parts)."""
    text = "" if value is None else str(value).strip()
    rx, py = _date_spec(fmt)
    if not rx.match(text):
        return None
    try:
        return dt.datetime.strptime(text, py).date()
    except ValueError:
        return None


def subst(obj: Any, params: dict[str, str]) -> Any:
    """Replace ${PARAM} in every string of a nested structure."""
    if isinstance(obj, str):
        return PARAM_RE.sub(lambda m: params.get(m.group(1), m.group(0)), obj)
    if isinstance(obj, dict):
        return {k: subst(v, params) for k, v in obj.items()}
    if isinstance(obj, list):
        return [subst(v, params) for v in obj]
    return obj


def fields_of(check: dict) -> list[str]:
    return list(check["fields"]) if "fields" in check else [check["field"]]


# ---------------------------------------------------------------------------- data classes
@dataclass
class Outcome:
    """Result of one check on one row. ``pos`` is the 0-based row index in the tab, None = dataset level."""
    pos: int | None
    ok: bool
    fields: list[str] = field(default_factory=list)
    value: str = ""
    message: str = ""


@dataclass
class Result:
    rule_id: str
    layer: str
    severity: str
    tab: str
    pos: int | None
    ok: bool
    fields: list[str]
    value: str
    message: str


@dataclass
class Dataset:
    """Transformed data: rows per tab (dicts keyed by column name) and the staging carry fields per main row."""
    tabs: dict[str, list[dict[str, str]]]
    carry: list[dict[str, str]] = field(default_factory=list)

    def copy_rows(self, keep: dict[str, list[int]], main_tab: str) -> "Dataset":
        tabs = {name: [rows[i] for i in keep.get(name, [])] for name, rows in self.tabs.items()}
        carry = [self.carry[i] for i in keep.get(main_tab, [])] if self.carry else []
        return Dataset(tabs=tabs, carry=carry)


@dataclass
class Ctx:
    views: dict[str, list[dict[str, str]]]
    params: dict[str, str]
    metrics: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class Evaluation:
    """Rule results of one dataset plus the rejection decision."""
    dataset: Dataset
    results: list[Result]
    owner: dict[tuple[str, int], int | None]
    errors: dict[int, list[Result]]
    warnings: dict[int, list[Result]]
    rejected: dict[int, dict[str, str]]          # main row index -> {"reason": ERROR|CASCADE, "detail": ...}
    orphans: dict[tuple[str, int], list[Result]]  # unpaired rows of other tabs (rejected on their own)
    dataset_errors: list[Result]                 # ERROR results that belong to no record (unresolved)
    metrics: dict[str, dict[str, Any]]
    main_tab: str

    @property
    def main_rows(self) -> int:
        return len(self.dataset.tabs.get(self.main_tab, []))

    @property
    def accepted_index(self) -> list[int]:
        return [i for i in range(self.main_rows) if i not in self.rejected]

    @property
    def unresolved_count(self) -> int:
        return len(self.dataset_errors)


@dataclass
class ValidationRun:
    report: dict[str, Any]
    evaluation: Evaluation
    revalidation: Evaluation
    unresolved_errors: int
    files: dict[str, str]


# ---------------------------------------------------------------------------- validator
class Validator:
    def __init__(self, skill_path: Path | str = DEFAULT_SKILL, output_dir: Path | str = DEFAULT_OUTPUT_DIR,
                 workbook: Path | str | None = None, params: dict[str, str] | None = None):
        self.skill_path = Path(skill_path)
        if not self.skill_path.exists():
            raise ValidationError(f"SKILL file not found: {self.skill_path}")
        self.doc: SkillDoc = load_skill(self.skill_path)
        self.obj = self.doc.data("Object").get("object") or {}
        self.target = self.doc.data("Target").get("target") or {}
        self.validate_cfg = self.doc.data("Validate").get("validate") or {}
        self.rules: list[dict] = self.validate_cfg.get("rules") or []
        self.lookup_defs: list[dict] = (self.doc.data("Transform").get("transform") or {}).get("lookups") or []
        self.package_csv: dict = (self.doc.data("Package").get("package") or {}).get("csv") or {}
        if not (self.obj and self.target and self.rules):
            raise ValidationError("SKILL.md is missing Object, Target or Validate data")
        self.tabs = [t for t in self.target.get("tabs") or [] if t.get("in_scope", True)]
        self.tab_defs = {t["name"]: t for t in self.tabs}
        self.main_tab_def = next((t for t in self.tabs if t.get("required")), self.tabs[0])
        self.main_tab: str = self.main_tab_def["name"]
        self.staging_def = self.target.get("staging") or {}
        self.carry_names = [c["name"] for c in self.staging_def.get("carry_fields") or []]
        self.output_dir = Path(output_dir)
        wb = Path(workbook or self.obj.get("source_workbook", "samples/ebs_inventory_items.xlsx"))
        self.workbook = wb if wb.is_absolute() else PROJECT_ROOT / wb
        self.params = {n: str(spec.get("default", "")) for n, spec in (self.target.get("parameters") or {}).items()}
        for name, value in (params or {}).items():
            if name not in self.params:
                raise ValidationError(f"Unknown parameter {name!r}; SKILL defines {sorted(self.params)}")
            self.params[name] = str(value)
        self.allowed: dict[str, set[str]] | None = None  # lookup id -> allowed Fusion values (lazy)
        self.date_format = next((r["check"]["format"] for r in self.rules
                                 if r.get("check", {}).get("type") == "date_format"), "YYYY/MM/DD")
        self._check_rules()

    # ------------------------------------------------------------------ setup
    @classmethod
    def check_types(cls) -> set[str]:
        return {n[3:] for n in dir(cls) if n.startswith("_c_")}

    def _check_rules(self) -> None:
        supported = self.check_types()
        for rule in self.rules:
            ctype = (rule.get("check") or {}).get("type")
            if rule.get("layer") in DEFERRED_LAYERS:
                continue
            if ctype not in supported:
                raise ValidationError(f"Rule {rule.get('id')}: unsupported check type {ctype!r}")
            if rule.get("tab") not in self.tab_defs:
                raise ValidationError(f"Rule {rule.get('id')}: unknown tab {rule.get('tab')!r}")

    def ensure_lookups(self) -> dict[str, set[str]]:
        if self.allowed is None:
            allowed: dict[str, set[str]] = {}
            for d in self.lookup_defs:
                try:
                    header, rows = loader.read_sheet(self.workbook, d["sheet"])
                except (OSError, ValueError) as exc:
                    raise ValidationError(f"Lookup {d['id']}: {exc}") from exc
                if d["value_column"] not in header:
                    raise ValidationError(f"Lookup {d['id']}: column {d['value_column']!r} not in sheet {d['sheet']}")
                allowed[d["id"]] = {(r.get(d["value_column"]) or "").strip() for r in rows} - {""}
            self.allowed = allowed
        return self.allowed

    # ------------------------------------------------------------------ input
    def _read_csv(self, path: Path) -> tuple[list[str], list[dict[str, str]]]:
        if not path.exists():
            raise ValidationError(f"Input file not found: {path} (run engine/transformer.py first)")
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, restval="")
            rows = [{k: (v if v is not None else "") for k, v in r.items()} for r in reader]
            return reader.fieldnames or [], rows

    def load_dataset(self) -> Dataset:
        tabs: dict[str, list[dict[str, str]]] = {}
        for tab in self.tabs:
            path = self.output_dir / tab["file"]
            if not path.exists() and not tab.get("required"):
                tabs[tab["name"]] = []
                continue
            header, rows = self._read_csv(path)
            missing = [c["name"] for c in tab["columns"] if c["name"] not in header]
            if missing:
                raise ValidationError(f"{path.name}: missing columns {missing}")
            tabs[tab["name"]] = rows
        header, staging = self._read_csv(self.output_dir / self.staging_def.get("file", "staging_items.csv"))
        missing = [n for n in self.carry_names if n not in header]
        if missing:
            raise ValidationError(f"staging file: missing carry columns {missing}")
        if len(staging) != len(tabs[self.main_tab]):
            raise ValidationError(f"staging file has {len(staging)} rows but {self.main_tab} has {len(tabs[self.main_tab])}")
        carry = [{n: r.get(n, "") for n in self.carry_names} for r in staging]
        return Dataset(tabs=tabs, carry=carry)

    # ------------------------------------------------------------------ evaluation
    def _views(self, data: Dataset) -> dict[str, list[dict[str, str]]]:
        views: dict[str, list[dict[str, str]]] = {}
        for name, rows in data.tabs.items():
            if name == self.main_tab and data.carry:
                views[name] = [{**r, **data.carry[i]} for i, r in enumerate(rows)]
            else:
                views[name] = rows
        return views

    def _key(self, row: dict[str, str], fields: list[str]) -> tuple[str, ...]:
        return tuple(norm(row.get(f)) for f in fields)

    def _pair_tabs(self, views: dict[str, list[dict[str, str]]]) -> dict[tuple[str, int], int | None]:
        """Map every row of every tab to the main tab row (record) it belongs to, or None when it has none."""
        main_rows = views[self.main_tab]
        key_cols = self.main_tab_def["key_columns"]
        owner: dict[tuple[str, int], int | None] = {(self.main_tab, i): i for i in range(len(main_rows))}
        by_key: dict[tuple[str, ...], list[int]] = defaultdict(list)
        for i, r in enumerate(main_rows):
            by_key[self._key(r, key_cols)].append(i)
        for name, rows in views.items():
            if name == self.main_tab:
                continue
            claimed: set[int] = set()
            for j, r in enumerate(rows):
                cands = by_key.get(self._key(r, key_cols), [])
                free = [i for i in cands if i not in claimed]
                if free:
                    claimed.add(free[0])
                    owner[(name, j)] = free[0]
                else:
                    owner[(name, j)] = cands[0] if cands else None
        return owner

    def evaluate(self, data: Dataset) -> Evaluation:
        allowed = self.ensure_lookups()
        views = self._views(data)
        ctx = Ctx(views=views, params=self.params)
        self._allowed = allowed
        results: list[Result] = []
        for rule in self.rules:
            if rule.get("layer") in DEFERRED_LAYERS:
                continue
            check = subst(rule["check"], self.params)
            handler = getattr(self, f"_c_{check['type']}")
            for oc in handler(rule, check, views.get(rule["tab"], []), ctx):
                results.append(Result(rule["id"], rule["layer"], rule["severity"], rule["tab"], oc.pos, oc.ok,
                                      oc.fields, oc.value, oc.message))
        owner = self._pair_tabs(views)
        return self._decide(data, views, results, owner, ctx.metrics)

    def _decide(self, data: Dataset, views: dict, results: list[Result], owner: dict, metrics: dict) -> Evaluation:
        errors: dict[int, list[Result]] = defaultdict(list)
        warnings: dict[int, list[Result]] = defaultdict(list)
        orphans: dict[tuple[str, int], list[Result]] = defaultdict(list)
        dataset_errors: list[Result] = []
        for res in results:
            if res.ok:
                continue
            if res.pos is None:
                if res.severity == "ERROR":
                    dataset_errors.append(res)
                continue
            own = owner.get((res.tab, res.pos))
            if own is None:
                orphans[(res.tab, res.pos)].append(res)
            elif res.severity == "ERROR":
                errors[own].append(res)
            else:
                warnings[own].append(res)
        for name, rows in views.items():  # unpaired rows are rejected even without a failed rule
            for j in range(len(rows)):
                if owner.get((name, j)) is None:
                    orphans.setdefault((name, j), [])
        rejected: dict[int, dict[str, str]] = {i: {"reason": "ERROR", "detail": ""} for i in errors}

        main_rows = views[self.main_tab]
        for name, rows in views.items():  # a record whose category row cannot be paired is incomplete
            if name == self.main_tab or not rows:
                continue
            paired = {o for (t, _), o in owner.items() if t == name and o is not None}
            for i in range(len(main_rows)):
                if i not in paired and i not in rejected:
                    rejected[i] = {"reason": "ERROR", "detail": f"no {name} row pairs with this item"}
        by_key: dict[tuple[str, ...], list[int]] = defaultdict(list)
        key_cols = self.main_tab_def["key_columns"]
        for i, r in enumerate(main_rows):
            by_key[self._key(r, key_cols)].append(i)
        parent_rules = [subst(r["check"], self.params) for r in self.rules
                        if r.get("check", {}).get("type") == "parent_exists" and r.get("tab") == self.main_tab]
        changed = bool(parent_rules)
        while changed:
            changed = False
            for i, row in enumerate(main_rows):
                if i in rejected:
                    continue
                for chk in parent_rules:
                    parent = row.get(chk["field"], "")
                    if blank(parent):
                        continue
                    pkey = self._key(row, chk["key_fields"][:-1]) + (norm(parent),)
                    holders = by_key.get(pkey, [])
                    if holders and all(h in rejected for h in holders):
                        rejected[i] = {"reason": "CASCADE", "detail": f"parent {'|'.join(pkey)} was rejected"}
                        changed = True
                        break
        return Evaluation(dataset=data, results=results, owner=owner, errors=dict(errors), warnings=dict(warnings),
                          rejected=rejected, orphans=dict(orphans), dataset_errors=dataset_errors, metrics=metrics,
                          main_tab=self.main_tab)

    def build_validated(self, ev: Evaluation) -> Dataset:
        keep: dict[str, list[int]] = {}
        for name, rows in ev.dataset.tabs.items():
            keep[name] = [j for j in range(len(rows))
                          if ev.owner.get((name, j)) is not None and ev.owner[(name, j)] not in ev.rejected]
        return ev.dataset.copy_rows(keep, self.main_tab)

    # ------------------------------------------------------------------ check handlers
    def _c_required(self, rule, check, rows, ctx):
        flds = fields_of(check)
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if blank(r.get(f))]
            out.append(Outcome(i, not bad, bad, "", f"Blank: {', '.join(bad)}" if bad else ""))
        return out

    def _c_required_if(self, rule, check, rows, ctx):
        f, dep = check["field"], check["if_not_blank"]
        out = []
        for i, r in enumerate(rows):
            ok = blank(r.get(dep)) or not blank(r.get(f))
            out.append(Outcome(i, ok, [] if ok else [f], str(r.get(dep, "")), "" if ok else f"{f} is blank but {dep} is populated"))
        return out

    def _c_max_length(self, rule, check, rows, ctx):
        flds, mx = fields_of(check), int(check["max"])
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if len(r.get(f, "") or "") > mx]
            n = max((len(r.get(f, "") or "") for f in flds), default=0)
            out.append(Outcome(i, not bad, bad, f"length {n}" if bad else "", f"{', '.join(bad)} longer than {mx}" if bad else ""))
        return out

    def _c_regex(self, rule, check, rows, ctx):
        rx, flds = re.compile(check["pattern"]), fields_of(check)
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if not blank(r.get(f)) and not rx.search(r.get(f, ""))]
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "", f"{', '.join(bad)} does not match {check['pattern']}" if bad else ""))
        return out

    def _c_numeric(self, rule, check, rows, ctx):
        flds = fields_of(check)
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if not blank(r.get(f)) and to_decimal(r.get(f)) is None]
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "", f"{', '.join(bad)} is not a number" if bad else ""))
        return out

    def _c_range(self, rule, check, rows, ctx):
        flds = fields_of(check)
        lo = Decimal(str(check["min"])) if "min" in check else None
        hi = Decimal(str(check["max"])) if "max" in check else None
        out = []
        for i, r in enumerate(rows):
            bad = []
            for f in flds:
                d = to_decimal(r.get(f))
                if d is not None and ((lo is not None and d < lo) or (hi is not None and d > hi)):
                    bad.append(f)
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "",
                               f"{', '.join(bad)} outside {check.get('min', '')}..{check.get('max', '')}" if bad else ""))
        return out

    def _c_date_format(self, rule, check, rows, ctx):
        flds, fmt = fields_of(check), check.get("format", self.date_format)
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if not blank(r.get(f)) and parse_date(r.get(f), fmt) is None]
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "", f"{', '.join(bad)} is not a valid {fmt} date" if bad else ""))
        return out

    def _c_date_order(self, rule, check, rows, ctx):
        s, e = check["start"], check["end"]
        out = []
        for i, r in enumerate(rows):
            ds, de = parse_date(r.get(s), self.date_format), parse_date(r.get(e), self.date_format)
            ok = ds is None or de is None or de >= ds
            out.append(Outcome(i, ok, [] if ok else [s, e], "" if ok else f"{r.get(s)} > {r.get(e)}", "" if ok else f"{e} is earlier than {s}"))
        return out

    def _c_allowed_values(self, rule, check, rows, ctx):
        flds, values = fields_of(check), {str(v) for v in check["values"]}
        out = []
        for i, r in enumerate(rows):
            bad = [f for f in flds if r.get(f, "") not in values]
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "", f"{', '.join(bad)} not one of {sorted(values)}" if bad else ""))
        return out

    def _c_allowed_from_lookup(self, rule, check, rows, ctx):
        flds, lk = fields_of(check), check["lookup"]
        if lk not in self._allowed:
            raise ValidationError(f"Rule {rule['id']}: lookup {lk} is not defined in Transform")
        allowed, allow_blank = self._allowed[lk], bool(check.get("allow_blank", False))
        out = []
        for i, r in enumerate(rows):
            bad = []
            for f in flds:
                v = r.get(f, "") or ""
                if blank(v):
                    if not allow_blank:
                        bad.append(f)
                elif v not in allowed:
                    bad.append(f)
            out.append(Outcome(i, not bad, bad, str(r.get(bad[0], "")) if bad else "", f"{', '.join(bad)} not in {lk}" if bad else ""))
        return out

    def _c_casing(self, rule, check, rows, ctx):
        if check.get("flag") != "all_upper_or_all_lower":
            raise ValidationError(f"Rule {rule['id']}: unsupported casing flag {check.get('flag')!r}")
        f, min_letters = check["field"], int(check.get("min_letters", 4))
        out = []
        for i, r in enumerate(rows):
            letters = [c for c in (r.get(f, "") or "") if c.isalpha()]
            flagged = len(letters) >= min_letters and (all(c.isupper() for c in letters) or all(c.islower() for c in letters))
            out.append(Outcome(i, not flagged, [f] if flagged else [], (r.get(f, "") or "")[:60] if flagged else "",
                               f"{f} is entirely upper or lower case" if flagged else ""))
        return out

    def _c_unique(self, rule, check, rows, ctx):
        flds = fields_of(check)
        first: dict[tuple[str, ...], int] = {}
        out = []
        for i, r in enumerate(rows):
            key = self._key(r, flds)
            if any(k == "" for k in key):  # blank key parts are reported by the completeness rules
                out.append(Outcome(i, True))
                continue
            if key in first:
                out.append(Outcome(i, False, flds, "|".join(key), f"duplicate of row position {first[key] + 1}"))
            else:
                first[key] = i
                out.append(Outcome(i, True))
        return out

    def _c_exists_in(self, rule, check, rows, ctx):
        flds, ref_flds = check["fields"], check["ref_fields"]
        ref = {self._key(r, ref_flds) for r in ctx.views.get(check["ref_tab"], [])}
        out = []
        for i, r in enumerate(rows):
            key = self._key(r, flds)
            ok = key in ref
            out.append(Outcome(i, ok, [] if ok else flds, "" if ok else "|".join(key), "" if ok else f"no row in {check['ref_tab']} for {'|'.join(key)}"))
        return out

    def _c_parent_exists(self, rule, check, rows, ctx):
        f, key_fields = check["field"], check["key_fields"]
        keys = {self._key(r, key_fields) for r in rows}
        out = []
        for i, r in enumerate(rows):
            parent = r.get(f, "")
            if blank(parent):
                out.append(Outcome(i, True))
                continue
            pkey = self._key(r, key_fields[:-1]) + (norm(parent),)
            ok = pkey in keys
            out.append(Outcome(i, ok, [] if ok else [f], "" if ok else str(parent), "" if ok else f"parent {'|'.join(pkey)} is not in the load"))
        return out

    def _c_active_end_date(self, rule, check, rows, ctx):
        try:
            as_of = dt.date.fromisoformat(str(check["as_of"]))
        except ValueError as exc:
            raise ValidationError(f"Rule {rule['id']}: bad as_of {check['as_of']!r}") from exc
        active = {str(v) for v in check["active_values"]}
        sf, ef = check["status_field"], check["end_field"]
        out = []
        for i, r in enumerate(rows):
            end = parse_date(r.get(ef), self.date_format)
            flagged = r.get(sf, "") in active and end is not None and end < as_of
            out.append(Outcome(i, not flagged, [sf, ef] if flagged else [], str(r.get(ef, "")) if flagged else "",
                               f"{sf} {r.get(sf)} but {ef} {r.get(ef)} is before {as_of.isoformat()}" if flagged else ""))
        return out

    def _c_completeness_ratio(self, rule, check, rows, ctx):
        ratio = completeness(self.tab_defs[rule["tab"]], rows)
        mn = float(check["min"])
        ctx.metrics[rule["id"]] = {**ratio, "min": mn}
        ok = ratio["ratio"] >= mn
        return [Outcome(None, ok, [], f"{ratio['ratio']:.4f}", "" if ok else f"completeness {ratio['ratio']:.2%} is below {mn:.0%}")]

    # ------------------------------------------------------------------ run
    def _lint(self) -> None:
        res = linter.lint_file(self.skill_path)
        if not res.passed():
            raise LintFailed(res)

    def run(self) -> ValidationRun:
        self._lint()
        data = self.load_dataset()
        ev = self.evaluate(data)
        validated = self.build_validated(ev)
        ev2 = self.evaluate(validated)
        # Quarantined records are handled. Only what is still wrong in the validated set is unresolved.
        unresolved = len(ev2.rejected) + len(ev2.orphans) + ev2.unresolved_count
        report = self.build_report(ev, ev2, validated, unresolved)
        files = self.write_outputs(ev, validated, report)
        report["outputs"] = files
        (self.output_dir / REPORT_JSON).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return ValidationRun(report=report, evaluation=ev, revalidation=ev2, unresolved_errors=unresolved, files=files)

    # ------------------------------------------------------------------ records and rows
    def _row_info(self, ev: Evaluation, idx: int | None) -> tuple[str, str, str]:
        """(SOURCE_ROW_NUMBER, EXCEL_ROW, RECORD_KEY) of a main row index."""
        if idx is None:
            return "", "", ""
        row = ev.dataset.tabs[self.main_tab][idx]
        src = ev.dataset.carry[idx].get("SOURCE_ROW_NUMBER", "") if ev.dataset.carry else ""
        excel = str(int(src) + 1) if src.isdigit() else ""
        key = "|".join(str(row.get(c, "")).strip() for c in self.main_tab_def["key_columns"])
        return src, excel, key

    def _tab_key(self, ev: Evaluation, tab: str, pos: int) -> str:
        row = ev.dataset.tabs[tab][pos]
        return "|".join(str(row.get(c, "")).strip() for c in self.tab_defs[tab]["key_columns"])

    def result_rows(self, ev: Evaluation) -> list[list[str]]:
        out = []
        for res in ev.results:
            if res.pos is None:
                src = excel = ""
                key, pos_txt = "(dataset)", ""
            else:
                own = ev.owner.get((res.tab, res.pos))
                src, excel, _ = self._row_info(ev, own)
                key, pos_txt = self._tab_key(ev, res.tab, res.pos), str(res.pos + 1)
            out.append([res.rule_id, res.layer, res.severity, res.tab, pos_txt, src, excel, key,
                        "PASS" if res.ok else "FAIL", ",".join(res.fields), res.value if not res.ok else "",
                        res.message if not res.ok else ""])
        return out

    def rejected_rows(self, ev: Evaluation) -> list[dict[str, str]]:
        extra = [n for n in self.carry_names if n not in REJECTED_META]
        cols = [c["name"] for c in self.main_tab_def["columns"]]
        rows = []
        for i in sorted(ev.rejected):
            src, excel, key = self._row_info(ev, i)
            fails = list(ev.errors.get(i, []))
            rule_ids = sorted({r.rule_id for r in fails})
            msgs = " | ".join(f"{r.rule_id}: {r.message}" for r in fails)
            info = ev.rejected[i]
            if info["detail"]:
                msgs = (msgs + " | " if msgs else "") + f"{info['reason']}: {info['detail']}"
            row = {"RECORD_TYPE": "ITEM", "SOURCE_ROW_NUMBER": src, "EXCEL_ROW": excel, "ROW_POSITION": str(i + 1),
                   "RECORD_KEY": key, "REJECT_REASON": info["reason"], "ERROR_COUNT": str(len(fails)),
                   "ERROR_RULES": ";".join(rule_ids),
                   "WARNING_RULES": ";".join(sorted({r.rule_id for r in ev.warnings.get(i, [])})),
                   "ERROR_MESSAGES": msgs}
            row.update({c: ev.dataset.tabs[self.main_tab][i].get(c, "") for c in cols})
            row.update({n: ev.dataset.carry[i].get(n, "") for n in extra} if ev.dataset.carry else {})
            rows.append(row)
        for (tab, pos) in sorted(ev.orphans):
            fails = [r for r in ev.orphans[(tab, pos)] if r.severity == "ERROR"]
            row = {"RECORD_TYPE": "ORPHAN_CATEGORY", "SOURCE_ROW_NUMBER": "", "EXCEL_ROW": "", "ROW_POSITION": str(pos + 1),
                   "RECORD_KEY": self._tab_key(ev, tab, pos), "REJECT_REASON": "ERROR", "ERROR_COUNT": str(len(fails)),
                   "ERROR_RULES": ";".join(sorted({r.rule_id for r in fails})), "WARNING_RULES": "",
                   "ERROR_MESSAGES": " | ".join(f"{r.rule_id}: {r.message}" for r in fails) or f"row of {tab} without an item in {self.main_tab}"}
            rows.append(row)
        return rows

    # ------------------------------------------------------------------ report
    def build_report(self, ev: Evaluation, ev2: Evaluation, validated: Dataset, unresolved: int) -> dict[str, Any]:
        total = ev.main_rows
        rejected = len(ev.rejected)
        record_results = [r for r in ev.results if r.pos is not None]
        passed = sum(1 for r in record_results if r.ok)
        failed_err = [r for r in record_results if not r.ok and r.severity == "ERROR"]
        failed_warn = [r for r in record_results if not r.ok and r.severity == "WARNING"]
        warn_records = {i for i in ev.warnings if i not in ev.rejected}
        cmain = completeness(self.main_tab_def, ev.dataset.tabs[self.main_tab])
        cval = completeness(self.main_tab_def, validated.tabs[self.main_tab])
        threshold = next((m["min"] for m in ev.metrics.values()), 0.99)

        layers: dict[str, dict[str, int]] = {}
        rules_out = []
        for rule in self.rules:
            deferred = rule.get("layer") in DEFERRED_LAYERS
            rs = [r for r in ev.results if r.rule_id == rule["id"]]
            evaluated = len(rs)
            n_pass = sum(1 for r in rs if r.ok)
            fails = [r for r in rs if not r.ok]
            failing_rows = []
            for r in fails:
                if r.pos is None:
                    continue
                _, excel, _ = self._row_info(ev, ev.owner.get((r.tab, r.pos)))
                failing_rows.append(int(excel) if excel else f"{r.tab}#{r.pos + 1}")
            rules_out.append({"id": rule["id"], "layer": rule["layer"], "severity": rule["severity"], "tab": rule["tab"],
                              "check_type": rule["check"]["type"], "logic": rule.get("logic", ""),
                              "status": "DEFERRED_TO_RECONCILER" if deferred else ("PASS" if not fails else "FAIL"),
                              "evaluated": evaluated, "passed": n_pass, "failed": len(fails),
                              "pass_rate": round(n_pass / evaluated, 4) if evaluated else None,
                              "failing_excel_rows": failing_rows[:200]})
            if not deferred:
                L = layers.setdefault(rule["layer"], {"rules": 0, "evaluated": 0, "passed": 0, "failed": 0, "error_failures": 0, "warning_failures": 0})
                L["rules"] += 1
                L["evaluated"] += evaluated
                L["passed"] += n_pass
                L["failed"] += len(fails)
                L["error_failures"] += sum(1 for r in fails if r.severity == "ERROR")
                L["warning_failures"] += sum(1 for r in fails if r.severity == "WARNING")
        for L in layers.values():
            L["pass_rate"] = round(L["passed"] / L["evaluated"], 4) if L["evaluated"] else None

        by_rule_rejects: dict[str, int] = defaultdict(int)
        for i in ev.rejected:
            for rid in {r.rule_id for r in ev.errors.get(i, [])}:
                by_rule_rejects[rid] += 1
        summary = {
            "records_total": total,
            "records_accepted": total - rejected,
            "records_rejected": rejected,
            "records_rejected_by_error": sum(1 for v in ev.rejected.values() if v["reason"] == "ERROR"),
            "records_rejected_by_cascade": sum(1 for v in ev.rejected.values() if v["reason"] == "CASCADE"),
            "orphan_category_rows_rejected": len(ev.orphans),
            "records_with_warnings_accepted": len(warn_records),
            "record_pass_rate": round((total - rejected) / total, 4) if total else None,
            "rule_evaluations": len(record_results),
            "rule_evaluations_passed": passed,
            "rule_evaluations_failed": len(record_results) - passed,
            "rule_pass_rate": round(passed / len(record_results), 4) if record_results else None,
            "error_failures": len(failed_err),
            "warning_failures": len(failed_warn),
            "rejected_records_by_rule": dict(sorted(by_rule_rejects.items())),
            "completeness": {
                "threshold": threshold,
                "transformed": {**cmain, "meets_threshold": cmain["ratio"] >= threshold},
                "validated_set": {**cval, "meets_threshold": cval["ratio"] >= threshold},
            },
        }
        status = "FAIL" if unresolved else ("PASS_WITH_REJECTIONS" if rejected or ev.orphans else "PASS")
        return {
            "report": "validation_report", "skill_name": self.doc.front_matter.get("name"),
            "skill_version": self.doc.front_matter.get("version"), "skill_status": self.doc.front_matter.get("status"),
            "parameters": self.params, "main_tab": self.main_tab,
            "inputs": {"tabs": {n: len(r) for n, r in ev.dataset.tabs.items()}, "staging": len(ev.dataset.carry)},
            "status": status,
            "unresolved_errors": unresolved,
            "summary": summary,
            "layers": layers,
            "rules": rules_out,
            "rejection_policy": REJECTION_POLICY,
            "validated_set": {"tabs": {n: len(r) for n, r in validated.tabs.items()}, "staging": len(validated.carry),
                              "revalidation": {"rejected_records": len(ev2.rejected), "orphan_rows": len(ev2.orphans),
                                               "dataset_errors": ev2.unresolved_count,
                                               "error_failures": sum(1 for r in ev2.results if not r.ok and r.severity == "ERROR" and r.pos is not None)}},
            "signoff": SIGNOFF,
        }

    # ------------------------------------------------------------------ output
    def _dialect(self) -> dict[str, Any]:
        endings = {"CRLF": "\r\n", "LF": "\n"}
        return {"delimiter": self.package_csv.get("delimiter", ","), "quotechar": self.package_csv.get("quote_char", '"'),
                "lineterminator": endings.get(str(self.package_csv.get("line_ending", "CRLF")).upper(), "\r\n"),
                "quoting": csv.QUOTE_MINIMAL}

    def _write_csv(self, path: Path, header: list[str], rows: list[list[str]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding=self.package_csv.get("encoding", "utf-8"), newline="") as fh:
            w = csv.writer(fh, **self._dialect())
            w.writerow(header)
            w.writerows(rows)

    def write_outputs(self, ev: Evaluation, validated: Dataset, report: dict[str, Any]) -> dict[str, str]:
        out = self.output_dir
        out.mkdir(parents=True, exist_ok=True)
        files: dict[str, str] = {}
        self._write_csv(out / RESULTS_CSV, RESULT_COLUMNS, self.result_rows(ev))
        files["results_csv"] = RESULTS_CSV
        rej = self.rejected_rows(ev)
        cols = REJECTED_META + [c["name"] for c in self.main_tab_def["columns"]] + [n for n in self.carry_names if n not in REJECTED_META]
        self._write_csv(out / REJECTED_CSV, cols, [[r.get(c, "") for c in cols] for r in rej])
        files["rejected_rows"] = REJECTED_CSV
        vdir = out / VALIDATED_DIR
        for tab in self.tabs:
            names = [c["name"] for c in tab["columns"]]
            self._write_csv(vdir / tab["file"], names, [[r.get(n, "") for n in names] for r in validated.tabs.get(tab["name"], [])])
            files[f"validated_{tab['name']}"] = f"{VALIDATED_DIR}/{tab['file']}"
        sname = self.staging_def.get("file", "staging_items.csv")
        snames = [c["name"] for c in self.main_tab_def["columns"]] + self.carry_names
        srows = [[{**r, **validated.carry[i]}.get(n, "") for n in snames] for i, r in enumerate(validated.tabs[self.main_tab])]
        self._write_csv(vdir / sname, snames, srows)
        files["validated_staging"] = f"{VALIDATED_DIR}/{sname}"
        files["report_json"] = REPORT_JSON
        files["report_md"] = REPORT_MD
        (out / REPORT_MD).write_text(render_md(report, rej), encoding="utf-8")
        return files


# ---------------------------------------------------------------------------- shared helpers
def completeness(tab_def: dict, rows: list[dict[str, str]]) -> dict[str, Any]:
    """Share of populated cells in the required columns of a tab."""
    required = [c["name"] for c in tab_def["columns"] if c.get("required")]
    total = len(required) * len(rows)
    missing = sum(1 for r in rows for c in required if blank(r.get(c)))
    return {"required_columns": len(required), "required_cells": total, "missing_cells": missing,
            "populated_cells": total - missing, "ratio": round((total - missing) / total, 6) if total else 1.0}


def render_md(report: dict[str, Any], rejected: list[dict[str, str]]) -> str:
    s = report["summary"]
    c = s["completeness"]
    L = [f"# Validation Report: {report['skill_name']} v{report['skill_version']} ({report['skill_status']})", "",
         f"Status: **{report['status']}**. Unresolved ERRORs: **{report['unresolved_errors']}**.", "",
         "## Summary", "",
         "| Measure | Value |", "|---|---|",
         f"| Records validated (main tab rows) | {s['records_total']} |",
         f"| Accepted (validated set) | {s['records_accepted']} |",
         f"| Rejected | {s['records_rejected']} (ERROR {s['records_rejected_by_error']}, CASCADE {s['records_rejected_by_cascade']}) |",
         f"| Rejected category rows without an item | {s['orphan_category_rows_rejected']} |",
         f"| Record pass rate | {s['record_pass_rate']:.2%} |" if s["record_pass_rate"] is not None else "| Record pass rate | n/a |",
         f"| Accepted records with warnings | {s['records_with_warnings_accepted']} |",
         f"| Rule evaluations (record level) | {s['rule_evaluations']} (passed {s['rule_evaluations_passed']}, failed {s['rule_evaluations_failed']}) |",
         f"| Rule pass rate | {s['rule_pass_rate']:.2%} |" if s["rule_pass_rate"] is not None else "| Rule pass rate | n/a |",
         f"| Failed ERROR results / WARNING results | {s['error_failures']} / {s['warning_failures']} |",
         f"| Completeness of required cells, transformed tab | {c['transformed']['ratio']:.2%} ({c['transformed']['missing_cells']} of {c['transformed']['required_cells']} missing), target {c['threshold']:.0%}: {'met' if c['transformed']['meets_threshold'] else 'NOT met (WARNING VAL-C-009)'} |",
         f"| Completeness of required cells, validated set | {c['validated_set']['ratio']:.2%}, target {c['threshold']:.0%}: {'met' if c['validated_set']['meets_threshold'] else 'NOT met'} |",
         "", "## Rejected row handling", ""]
    L += [f"- {line}" for line in report["rejection_policy"]]
    L += ["", "## Layers", "", "| Layer | Rules | Evaluated | Passed | Failed | ERROR fails | WARNING fails | Pass rate |", "|---|---|---|---|---|---|---|---|"]
    for name, v in report["layers"].items():
        pr = f"{v['pass_rate']:.2%}" if v["pass_rate"] is not None else "n/a"
        L.append(f"| {name} | {v['rules']} | {v['evaluated']} | {v['passed']} | {v['failed']} | {v['error_failures']} | {v['warning_failures']} | {pr} |")
    L += ["", "## Rules", "", "| Rule | Layer | Severity | Tab | Evaluated | Passed | Failed | Status | Failing Excel rows |", "|---|---|---|---|---|---|---|---|---|"]
    for r in report["rules"]:
        rows = ", ".join(str(x) for x in r["failing_excel_rows"][:12]) + (" ..." if len(r["failing_excel_rows"]) > 12 else "")
        L.append(f"| {r['id']} | {r['layer']} | {r['severity']} | {r['tab']} | {r['evaluated']} | {r['passed']} | {r['failed']} | {r['status']} | {rows} |")
    L += ["", "## Rejected rows", ""]
    if rejected:
        L += ["| Excel row | Record key | Reason | Rules |", "|---|---|---|---|"]
        for r in rejected:
            L.append(f"| {r['EXCEL_ROW'] or r['RECORD_TYPE']} | {r['RECORD_KEY']} | {r['REJECT_REASON']} | {r['ERROR_RULES'] or '-'} |")
    else:
        L.append("None.")
    rv = report["validated_set"]["revalidation"]
    L += ["", "## Validated set", "",
          f"Rows per file in `output/validated/`: {', '.join(f'{k} {v}' for k, v in report['validated_set']['tabs'].items())}; staging {report['validated_set']['staging']}.",
          f"Re-validation of the validated set: {rv['rejected_records']} rejected records, {rv['orphan_rows']} orphan rows, "
          f"{rv['dataset_errors']} dataset errors, {rv['error_failures']} ERROR failures (all must be 0).",
          "", "## Sign-off gate", "",
          f"**{report['signoff']['gate']} status: {report['signoff']['status']}.** {report['signoff']['note']}",
          "", "## Output files", ""]
    L += [f"- `{name}`: `{path}`" for name, path in report.get("outputs", {}).items()]
    L += ["", "Rules marked DEFERRED_TO_RECONCILER (VAL-R-nnn) are evaluated in `reconciliation_report.json`.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate the transformed FBDI tab CSVs with the SKILL.md Validate rules.")
    ap.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="path to SKILL.md")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="folder with the transformer output")
    ap.add_argument("--workbook", type=Path, help="workbook with the lookup sheets (default: object.source_workbook)")
    ap.add_argument("--as-of", help="override parameter AS_OF (YYYY-MM-DD)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any record was rejected")
    ap.add_argument("--quiet", action="store_true", help="print only the result line")
    args = ap.parse_args(argv)
    try:
        v = Validator(args.skill, args.output_dir, args.workbook, {"AS_OF": args.as_of} if args.as_of else None)
        run = v.run()
    except LintFailed as exc:
        print(linter.render_text(exc.result), file=sys.stderr)
        print("Validation refused: SKILL.md failed the linter.", file=sys.stderr)
        return 2
    except (ValidationError, OSError, ValueError) as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        return 2
    rep, s = run.report, run.report["summary"]
    if not args.quiet:
        print(f"Validated {s['records_total']} records: accepted {s['records_accepted']}, rejected {s['records_rejected']} "
              f"(pass rate {s['record_pass_rate']:.2%}); {s['error_failures']} ERROR and {s['warning_failures']} WARNING result(s).")
        c = s["completeness"]
        print(f"Completeness: transformed {c['transformed']['ratio']:.2%}, validated set {c['validated_set']['ratio']:.2%} (target {c['threshold']:.0%}).")
        for name, path in rep["outputs"].items():
            print(f"  {name}: {args.output_dir / path}")
        print(f"Sign-off {rep['signoff']['gate']}: {rep['signoff']['status']} (manual gate before packaging).")
    print(f"Result: {rep['status']} - unresolved ERRORs: {run.unresolved_errors}")
    if run.unresolved_errors:
        return 1
    if args.strict and (s["records_rejected"] or s["orphan_category_rows_rejected"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
