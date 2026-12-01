"""SKILL.md linter: practitioner checklist gates for a migration contract.

Gates (deck slide 15):
  A  Syntax / schema          SKILL parses; required sections and keys exist (also covers gate B, object definition)
  C  Target structure         all required tabs / files represented
  D  Mapping completeness     every required target field has a source / constant / derived rule
  E  Transformation           every rule has ID, type, params, logic and expected result
  F  Validation completeness  format, business, completeness, uniqueness (+ reconciliation) covered
  G  Traceability             requirement -> rule -> test case
  H  Packaging                output file conventions are explicit
  T  TBD hygiene (extra)      every unconfirmed Oracle detail is flagged and listed in the TBD register

CLI (exit code 0 = pass, 1 = lint errors, 2 = file not found or bad arguments):
    python engine/linter.py [skills/inventory-item/SKILL.md] [--gates A,C,D] [--json] [--strict]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_parser import SkillDoc, load_skill  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"

REQUIRED_SECTIONS = ["Object", "Target", "Mapping", "Transform", "Validate", "Package", "Traceability"]
RULE_TYPES = {"trim", "uppercase", "lowercase", "map", "date", "digits_only", "concat",
              "default", "conditional", "lookup", "regex_replace"}
EXCLUSION_TYPES = {"exact_duplicate", "inactive_status"}
SEVERITIES = {"ERROR", "WARNING"}
LAYERS = {"format", "business", "completeness", "uniqueness", "reconciliation"}
LAYER_LETTER = {"format": "F", "business": "B", "completeness": "C", "uniqueness": "U", "reconciliation": "R"}
CORE_LAYERS = ["format", "business", "completeness", "uniqueness"]
COLUMN_TYPES = {"string", "number", "date", "flag", "integer"}
TEST_CATEGORIES = ["normal", "blank", "boundary", "unknown_code", "duplicate", "parent_child", "golden",
                   "reconciliation"]
TEST_STAGES = {"transformation", "validation", "packaging", "skill"}

# Issue types of the Sub-Task 1 sample (INJECTED_ISSUES sheet).
KNOWN_ISSUE_TYPES = {
    "GOLDEN", "MULTI_ORG_VALID", "DUP_EXACT", "DUP_BUSINESS_KEY", "BLANK_DESCRIPTION", "DESC_CASING",
    "DESC_WHITESPACE", "INVALID_UOM", "UOM_CASE_VARIANT", "INVALID_ITEM_CLASS", "BLANK_ITEM_CLASS",
    "RETIRED_ITEM_CLASS", "ITEM_CLASS_CASE_VARIANT", "UNKNOWN_STATUS", "UNKNOWN_ORG", "INVALID_ITEM_TYPE",
    "INACTIVE_END_DATE", "INACTIVE_STATUS", "BAD_DATE_RANGE", "BOUNDARY_ITEM_NUMBER_MIN",
    "BOUNDARY_ITEM_NUMBER_MAX", "BOUNDARY_DESC_240", "BOUNDARY_DESC_OVER", "BOUNDARY_ZERO_VALUES",
    "BOUNDARY_MAX_VALUES", "NEGATIVE_PRICE", "BOUNDARY_LONG_DESC_2000", "SPECIAL_CHARS", "PARENT_ITEM",
    "CHILD_ITEM_VALID", "ORPHAN_CHILD",
}
# Injected issues that some validation rule must declare it detects (warning when missing).
MUST_DETECT = {
    "DUP_BUSINESS_KEY", "BLANK_DESCRIPTION", "INVALID_UOM", "INVALID_ITEM_CLASS", "BLANK_ITEM_CLASS",
    "RETIRED_ITEM_CLASS", "UNKNOWN_STATUS", "UNKNOWN_ORG", "INVALID_ITEM_TYPE", "BAD_DATE_RANGE",
    "BOUNDARY_DESC_OVER", "NEGATIVE_PRICE", "ORPHAN_CHILD",
}

CHECK_PARAMS: dict[str, list[str]] = {
    "required": ["fields"], "required_if": ["field", "if_not_blank"],
    "max_length": ["field", "max"], "regex": ["field", "pattern"], "numeric": ["field"],
    "range": ["field"], "date_format": ["field", "format"], "date_order": ["start", "end"],
    "allowed_values": ["fields", "values"], "allowed_from_lookup": ["fields", "lookup"],
    "casing": ["field"], "unique": ["fields"], "exists_in": ["fields", "ref_tab", "ref_fields"],
    "parent_exists": ["field", "key_fields"], "active_end_date": ["status_field", "end_field"],
    "completeness_ratio": ["min"], "reconcile": ["kind"],
}
RECONCILE_KINDS = {"source_total", "tab_count", "tab_count_equals"}

RULE_ID_RE = re.compile(r"^TR-\d{3}$")
EXCL_ID_RE = re.compile(r"^EX-\d{3}$")
VAL_ID_RE = re.compile(r"^VAL-([FBCUR])-\d{3}$")
PKG_ID_RE = re.compile(r"^PKG-\d{3}$")
REQ_ID_RE = re.compile(r"^REQ-\d{3}$")
TC_ID_RE = re.compile(r"^TC-[A-Z]\d{2}$")
TBD_ID_RE = re.compile(r"^TBD-\d{3}$")
PARAM_RE = re.compile(r"^\$\{([A-Z_][A-Z0-9_]*)\}$")


@dataclass
class Finding:
    gate: str
    severity: str  # ERROR | WARNING
    code: str
    message: str
    location: str = ""


# ---------------------------------------------------------------------------- helpers
def as_list(x: Any) -> list:
    return x if isinstance(x, list) else []


def as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def blank(x: Any) -> bool:
    return x is None or (isinstance(x, str) and not x.strip()) or x == [] or x == {}


def items(x: Any) -> list[dict]:
    """Dict entries of a list (non-dict entries are reported by gate A and ignored elsewhere)."""
    return [i for i in as_list(x) if isinstance(i, dict)]


class Ctx:
    """Pre-extracted views of the SKILL so the gates stay short and never crash on malformed input."""

    def __init__(self, doc: SkillDoc):
        self.doc = doc
        self.obj = as_dict(doc.data("Object").get("object"))
        self.target = as_dict(doc.data("Target").get("target"))
        self.mapping = items(doc.data("Mapping").get("mapping"))
        self.transform = as_dict(doc.data("Transform").get("transform"))
        self.validate = as_dict(doc.data("Validate").get("validate"))
        self.package = as_dict(doc.data("Package").get("package"))
        self.register = items(doc.data("TBD Register").get("tbd_register"))
        self.tabs = items(self.target.get("tabs"))
        self.lookups = items(self.transform.get("lookups"))
        self.rules = items(self.transform.get("rules"))
        self.exclusions = items(self.transform.get("exclusions"))
        self.val_rules = items(self.validate.get("rules"))
        self.requirements = items(self.obj.get("requirements"))
        self.source_columns = [c for c in as_list(self.obj.get("source_columns")) if isinstance(c, str)]
        self.parameters = as_dict(self.target.get("parameters"))
        self.pkg_checks = items(self.package.get("checks"))
        self.pkg_pre = items(self.package.get("preconditions"))

    def tab(self, name: Any) -> dict | None:
        return next((t for t in self.tabs if t.get("name") == name), None)

    def tab_columns(self, name: Any) -> list[str]:
        """Column names of a tab. The main (first) tab also exposes the staging carry fields."""
        t = self.tab(name) or {}
        cols = [c.get("name") for c in items(t.get("columns")) if isinstance(c.get("name"), str)]
        if self.tabs and t is self.tabs[0]:
            carry = items(as_dict(self.target.get("staging")).get("carry_fields"))
            cols += [c.get("name") for c in carry if isinstance(c.get("name"), str)]
        return cols

    def lookup_ids(self) -> set[str]:
        return {l.get("id") for l in self.lookups if isinstance(l.get("id"), str)}

    def rule_ids(self) -> set[str]:
        return {r.get("id") for r in self.rules if isinstance(r.get("id"), str)}


def dup_ids(entries: Iterable[dict], key: str = "id") -> list[str]:
    seen: set[str] = set()
    dups: list[str] = []
    for e in entries:
        v = e.get(key)
        if isinstance(v, str):
            if v in seen and v not in dups:
                dups.append(v)
            seen.add(v)
    return dups


def _emitters(gate: str, out: list[Finding]):
    def err(code: str, msg: str, loc: str = "") -> None:
        out.append(Finding(gate, "ERROR", code, msg, loc))

    def warn(code: str, msg: str, loc: str = "") -> None:
        out.append(Finding(gate, "WARNING", code, msg, loc))

    return err, warn


# ---------------------------------------------------------------------------- gate A
def gate_a(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, _ = _emitters("A", f)
    doc = ctx.doc

    for issue in doc.issues:
        err("A-PARSE", issue.message, f"line {issue.line}")

    if not doc.has_front_matter:
        err("A-FRONT", "YAML front matter (--- ... ---) is missing", "front matter")
    else:
        for key in ("name", "description"):
            if blank(doc.front_matter.get(key)):
                err("A-FRONT", f"Front matter key '{key}' is missing or empty", "front matter")

    for name in REQUIRED_SECTIONS:
        sec = doc.section(name)
        if sec is None:
            err("A-SECTION", f"Required section '## {name}' is missing", name)
        elif name == "Traceability":
            if not sec.tables:
                err("A-SECTION", "Section 'Traceability' has no table", name)
        elif sec.block_count == 0:
            err("A-SECTION", f"Section '{name}' has no yaml block", name)

    expect = [("Object", "object", dict), ("Target", "target", dict), ("Mapping", "mapping", list),
              ("Transform", "transform", dict), ("Validate", "validate", dict), ("Package", "package", dict)]
    for sec_name, key, typ in expect:
        sec = doc.section(sec_name)
        if sec is None or sec.block_count == 0:
            continue
        val = sec.data.get(key)
        if val is None:
            err("A-SCHEMA", f"Section '{sec_name}' must define top-level key '{key}'", sec_name)
        elif not isinstance(val, typ):
            err("A-SCHEMA", f"'{key}' in section '{sec_name}' must be a {typ.__name__}", sec_name)
        elif not val:
            err("A-SCHEMA", f"'{key}' in section '{sec_name}' is empty", sec_name)

    # Object definition (gate B minimum: name, profile, scope)
    if ctx.obj:
        for key in ("name", "profile", "scope"):
            if blank(ctx.obj.get(key)):
                err("A-OBJECT", f"object.{key} is missing or empty", "Object")
        for key in ("source_columns", "business_key", "requirements"):
            if not isinstance(ctx.obj.get(key), list) or not ctx.obj.get(key):
                err("A-OBJECT", f"object.{key} must be a non-empty list", "Object")
        for req in as_list(ctx.obj.get("requirements")):
            if not isinstance(req, dict) or blank(req.get("id")) or blank(req.get("text")):
                err("A-OBJECT", "Each requirement needs 'id' and 'text'", "Object")
            elif not REQ_ID_RE.match(str(req["id"])):
                err("A-OBJECT", f"Requirement id '{req['id']}' must look like REQ-001", "Object")
        for d in dup_ids(ctx.requirements):
            err("A-DUP", f"Duplicate requirement id {d}", "Object")
        for bk in as_list(ctx.obj.get("business_key")):
            if bk not in ctx.source_columns:
                err("A-OBJECT", f"business_key column '{bk}' is not in source_columns", "Object")
        for col in dup_ids([{"id": c} for c in ctx.source_columns]):
            err("A-DUP", f"Duplicate source column {col}", "Object")

    for name, entries in (("target.tabs", ctx.target.get("tabs")),
                          ("mapping", doc.data("Mapping").get("mapping")),
                          ("transform.rules", ctx.transform.get("rules")),
                          ("validate.rules", ctx.validate.get("rules"))):
        for i, e in enumerate(as_list(entries)):
            if not isinstance(e, dict):
                err("A-SCHEMA", f"Entry {i + 1} of {name} is not a mapping", name)
    return f


# ---------------------------------------------------------------------------- gate C
def gate_c(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, _ = _emitters("C", f)
    if not ctx.tabs:
        err("C-TABS", "No target tabs are defined", "Target")
        return f
    if not any(t.get("required") is True for t in ctx.tabs):
        err("C-TABS", "At least one target tab must be marked required: true", "Target")
    for d in dup_ids(ctx.tabs):
        err("C-DUP", f"Duplicate tab id {d}", "Target")
    for d in dup_ids(ctx.tabs, "name"):
        err("C-DUP", f"Duplicate tab name {d}", "Target")

    mapped_tabs = {m.get("tab") for m in ctx.mapping}
    pkg_files = {p.get("tab"): p for p in items(ctx.package.get("files"))}
    for t in ctx.tabs:
        name = t.get("name") or t.get("id") or "?"
        loc = f"tab {name}"
        for key in ("id", "name", "file"):
            if blank(t.get(key)):
                err("C-TAB-KEY", f"Tab is missing '{key}'", loc)
        if not isinstance(t.get("required"), bool):
            err("C-TAB-KEY", "Tab needs 'required: true|false'", loc)
        if "in_scope" in t and not isinstance(t["in_scope"], bool):
            err("C-TAB-KEY", "in_scope must be true or false", loc)
        cols = items(t.get("columns"))
        if not cols:
            err("C-COLUMNS", "Tab has no columns", loc)
            continue
        for c in cols:
            if blank(c.get("name")):
                err("C-COLUMNS", "Column without a name", loc)
            if not isinstance(c.get("required"), bool):
                err("C-COLUMNS", f"Column {c.get('name')} needs 'required: true|false'", loc)
            if c.get("type") not in COLUMN_TYPES:
                err("C-COLUMNS", f"Column {c.get('name')} has unknown type {c.get('type')!r}", loc)
        for d in dup_ids(cols, "name"):
            err("C-DUP", f"Duplicate column {d}", loc)
        colnames = {c.get("name") for c in cols}
        for k in as_list(t.get("key_columns")):
            if k not in colnames:
                err("C-KEY", f"key column {k} is not a column of the tab", loc)
        if t.get("in_scope", True):
            if t.get("name") not in mapped_tabs:
                err("C-REPRESENTED", "In-scope tab has no mapping rows", loc)
            if t.get("name") not in pkg_files:
                kind = "Required" if t.get("required") is True else "In-scope"
                err("C-REPRESENTED", f"{kind} tab is not listed in package.files", loc)
    for tab_name in mapped_tabs:
        if ctx.tab(tab_name) is None:
            err("C-REPRESENTED", f"Mapping refers to unknown tab '{tab_name}'", "Mapping")
    for tab_name, p in pkg_files.items():
        t = ctx.tab(tab_name)
        if t is None:
            err("C-REPRESENTED", f"package.files refers to unknown tab '{tab_name}'", "Package")
        elif p.get("file") != t.get("file"):
            err("C-FILE", f"package file '{p.get('file')}' differs from tab file '{t.get('file')}'", "Package")
    return f


# ---------------------------------------------------------------------------- gate D
def gate_d(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("D", f)
    rule_ids = ctx.rule_ids()
    for d in dup_ids(ctx.mapping):
        err("D-DUP", f"Duplicate mapping id {d}", "Mapping")
    seen_targets: dict[tuple, str] = {}
    mapped_sources: set[str] = set()
    order: dict[tuple, int] = {}

    for idx, m in enumerate(ctx.mapping):
        mid = m.get("id") or f"#{idx + 1}"
        for key in ("id", "tab", "target"):
            if blank(m.get(key)):
                err("D-KEY", f"Mapping {mid} is missing '{key}'", str(mid))
        has_src = not blank(m.get("source"))
        has_const = "constant" in m and m.get("constant") is not None
        if has_src == has_const:
            err("D-SOURCE", f"Mapping {mid} must have exactly one of 'source' or 'constant'", str(mid))
        if blank(m.get("notes")):
            warn("D-NOTES", f"Mapping {mid} has no notes", str(mid))
        tab = ctx.tab(m.get("tab"))
        if tab is not None:
            cols = [c.get("name") for c in items(tab.get("columns"))]
            if m.get("target") not in cols:
                err("D-TARGET", f"Mapping {mid}: target '{m.get('target')}' is not a column of tab {m.get('tab')}", str(mid))
        key = (m.get("tab"), m.get("target"))
        if key in seen_targets:
            err("D-DUP-TARGET", f"Target {key[1]} of tab {key[0]} is mapped twice ({seen_targets[key]}, {mid})", str(mid))
        seen_targets[key] = str(mid)
        order.setdefault(key, idx)

        raw = m.get("source")
        sources = raw if isinstance(raw, list) else ([raw] if has_src else [])
        for s in sources:
            if s not in ctx.source_columns:
                err("D-SOURCE-COL", f"Mapping {mid}: source '{s}' is not a source column", str(mid))
            else:
                mapped_sources.add(s)
        const = m.get("constant")
        if isinstance(const, str):
            pm = PARAM_RE.match(const)
            if pm and pm.group(1) not in ctx.parameters:
                err("D-PARAM", f"Mapping {mid}: parameter ${{{pm.group(1)}}} is not defined in target.parameters", str(mid))
        if m.get("rules") is not None and not isinstance(m.get("rules"), list):
            err("D-RULE-REF", f"Mapping {mid}: 'rules' must be a list", str(mid))
        for r in as_list(m.get("rules")):
            if r not in rule_ids:
                err("D-RULE-REF", f"Mapping {mid}: rule '{r}' does not exist in Transform", str(mid))
        if len(sources) > 1 and not as_list(m.get("rules")):
            err("D-DERIVED", f"Mapping {mid}: several sources need a concat rule in 'rules'", str(mid))

    for t in ctx.tabs:
        if not t.get("in_scope", True):
            continue
        for c in items(t.get("columns")):
            key = (t.get("name"), c.get("name"))
            if key not in seen_targets:
                if c.get("required") is True:
                    err("D-REQUIRED-UNMAPPED",
                        f"Required column {key[1]} of tab {key[0]} has no source, default or derived rule",
                        f"{key[0]}.{key[1]}")
                else:
                    warn("D-OPTIONAL-UNMAPPED", f"Optional column {key[1]} of tab {key[0]} is not mapped",
                         f"{key[0]}.{key[1]}")

    # a conditional rule that reads an earlier target column needs the right mapping order
    by_id = {r.get("id"): r for r in ctx.rules}
    for idx, m in enumerate(ctx.mapping):
        for rid in as_list(m.get("rules")):
            rule = by_id.get(rid)
            if not rule or rule.get("type") != "conditional":
                continue
            for branch in ("then", "else"):
                b = as_dict(as_dict(rule.get("params")).get(branch))
                if b.get("scope") == "target":
                    ref = (m.get("tab"), b.get("field"))
                    if ref not in order:
                        err("D-ORDER", f"Mapping {m.get('id')}: rule {rid} reads target {b.get('field')} which is not mapped", str(m.get("id")))
                    elif order[ref] >= idx:
                        err("D-ORDER", f"Mapping {m.get('id')}: rule {rid} reads target {b.get('field')} which is mapped later", str(m.get("id")))

    skipped = {e.get("field") for e in items(ctx.obj.get("source_fields_not_migrated"))}
    for s in ctx.source_columns:
        if s not in mapped_sources and s not in skipped:
            warn("D-SOURCE-UNUSED", f"Source column {s} is neither mapped nor listed in source_fields_not_migrated", "Object")
    for e in items(ctx.obj.get("source_fields_not_migrated")):
        if e.get("field") not in ctx.source_columns:
            err("D-SOURCE-COL", f"source_fields_not_migrated lists unknown column {e.get('field')}", "Object")
        if blank(e.get("reason")):
            err("D-SOURCE-COL", f"source_fields_not_migrated entry {e.get('field')} needs a reason", "Object")
    return f


# ---------------------------------------------------------------------------- gate E
def _check_expected(f: list[Finding], rid: str, entries: Any, kind: str) -> None:
    ex = as_list(entries)
    if not ex:
        f.append(Finding("E", "ERROR", "E-EXPECTED", f"Rule {rid} has no expected result", rid))
        return
    for i, e in enumerate(ex):
        if not isinstance(e, dict):
            f.append(Finding("E", "ERROR", "E-EXPECTED", f"Rule {rid}: expected entry {i + 1} is not a mapping", rid))
        elif kind == "rule" and ("input" not in e or "output" not in e):
            f.append(Finding("E", "ERROR", "E-EXPECTED", f"Rule {rid}: expected entry {i + 1} needs 'input' and 'output'", rid))
        elif kind == "exclusion" and "excluded_excel_rows" not in e:
            f.append(Finding("E", "ERROR", "E-EXPECTED", f"Rule {rid}: expected entry needs 'excluded_excel_rows'", rid))


def gate_e(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("E", f)
    if not ctx.rules:
        err("E-RULES", "No transformation rules are defined", "Transform")
    all_ids = [e.get("id") for e in ctx.rules + ctx.exclusions + ctx.lookups if isinstance(e.get("id"), str)]
    for d in sorted({i for i in all_ids if all_ids.count(i) > 1}):
        err("E-DUP", f"Duplicate transform id {d}", "Transform")

    lk_ids = ctx.lookup_ids()
    for lk in ctx.lookups:
        for key in ("id", "sheet", "key_column", "value_column"):
            if blank(lk.get(key)):
                err("E-LOOKUP", f"Lookup {lk.get('id')} is missing '{key}'", str(lk.get("id")))

    used: set[str] = {r for m in ctx.mapping for r in as_list(m.get("rules"))}
    for r in ctx.rules:
        for part in items(as_dict(r.get("params")).get("parts")):
            used.update(as_list(part.get("rules")))

    for r in ctx.rules:
        rid = r.get("id")
        if not isinstance(rid, str) or not rid.strip():
            err("E-ID", "Transformation rule without an ID", "Transform")
            rid = f"<no id: {r.get('type')}>"
        elif not RULE_ID_RE.match(rid):
            err("E-ID", f"Rule id '{rid}' must look like TR-001", rid)
        typ = r.get("type")
        if typ not in RULE_TYPES:
            err("E-TYPE", f"Rule {rid}: type {typ!r} is not in the catalog {sorted(RULE_TYPES)}", rid)
        if blank(r.get("logic")):
            err("E-LOGIC", f"Rule {rid} has no logic", rid)
        if not isinstance(r.get("params"), dict):
            err("E-PARAMS", f"Rule {rid} needs 'params' (use {{}} when none)", rid)
        _check_expected(f, rid, r.get("expected"), "rule")
        p = as_dict(r.get("params"))
        if typ == "lookup":
            if p.get("lookup") not in lk_ids:
                err("E-PARAMS", f"Rule {rid}: lookup {p.get('lookup')!r} is not defined", rid)
        elif typ == "map":
            if not isinstance(p.get("values"), dict) or not p.get("values"):
                err("E-PARAMS", f"Rule {rid}: map needs a non-empty 'values' mapping", rid)
        elif typ == "default":
            if "value" not in p:
                err("E-PARAMS", f"Rule {rid}: default needs 'value'", rid)
        elif typ == "date":
            if blank(p.get("output_format")) or not as_list(p.get("input_formats")):
                err("E-PARAMS", f"Rule {rid}: date needs 'input_formats' and 'output_format'", rid)
        elif typ == "regex_replace":
            if blank(p.get("pattern")) or "replacement" not in p:
                err("E-PARAMS", f"Rule {rid}: regex_replace needs 'pattern' and 'replacement'", rid)
            else:
                try:
                    re.compile(str(p["pattern"]))
                except re.error as exc:
                    err("E-PARAMS", f"Rule {rid}: pattern does not compile ({exc})", rid)
        elif typ == "concat":
            parts = as_list(p.get("parts"))
            if len(parts) < 2:
                err("E-PARAMS", f"Rule {rid}: concat needs at least two 'parts'", rid)
            for part in items(parts):
                if "field" not in part and "literal" not in part:
                    err("E-PARAMS", f"Rule {rid}: each concat part needs 'field' or 'literal'", rid)
                for ref in as_list(part.get("rules")):
                    if ref not in ctx.rule_ids():
                        err("E-PARAMS", f"Rule {rid}: concat part refers to unknown rule {ref}", rid)
        elif typ == "conditional":
            for key in ("when", "then", "else"):
                if not isinstance(p.get(key), dict) or not p.get(key):
                    err("E-PARAMS", f"Rule {rid}: conditional needs '{key}'", rid)
        if isinstance(r.get("id"), str) and r["id"] not in used:
            warn("E-UNUSED", f"Rule {rid} is not referenced by any mapping", rid)

    for x in ctx.exclusions:
        xid = x.get("id")
        if not isinstance(xid, str) or not xid.strip():
            err("E-ID", "Exclusion rule without an ID", "Transform")
            xid = "<no id>"
        elif not EXCL_ID_RE.match(xid):
            err("E-ID", f"Exclusion id '{xid}' must look like EX-001", xid)
        if x.get("type") not in EXCLUSION_TYPES:
            err("E-TYPE", f"Exclusion {xid}: type {x.get('type')!r} must be one of {sorted(EXCLUSION_TYPES)}", xid)
        if blank(x.get("logic")):
            err("E-LOGIC", f"Exclusion {xid} has no logic", xid)
        _check_expected(f, xid, x.get("expected"), "exclusion")
        if x.get("type") == "inactive_status" and as_dict(x.get("params")).get("lookup") not in lk_ids:
            err("E-PARAMS", f"Exclusion {xid}: lookup is not defined", xid)
    return f


# ---------------------------------------------------------------------------- gate F
def _check_field_refs(ctx: Ctx, check: dict, tab: str) -> list[str]:
    cols = set(ctx.tab_columns(tab))
    msgs: list[str] = []
    refs: list[str] = []
    for key in ("field", "start", "end", "status_field", "end_field", "if_not_blank"):
        if isinstance(check.get(key), str):
            refs.append(check[key])
    for key in ("fields", "key_fields"):
        refs += [x for x in as_list(check.get(key)) if isinstance(x, str)]
    for name in refs:
        if name not in cols:
            msgs.append(f"field '{name}' is not a column of tab {tab}")
    if check.get("type") == "exists_in":
        ref_tab = check.get("ref_tab")
        if ctx.tab(ref_tab) is None:
            msgs.append(f"ref_tab '{ref_tab}' is unknown")
        else:
            rc = set(ctx.tab_columns(ref_tab))
            msgs += [f"ref field '{x}' is not a column of {ref_tab}" for x in as_list(check.get("ref_fields")) if x not in rc]
    return msgs


def gate_f(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("F", f)
    if not ctx.val_rules:
        err("F-RULES", "No validation rules are defined", "Validate")
        return f
    for d in dup_ids(ctx.val_rules):
        err("F-DUP", f"Duplicate validation rule id {d}", "Validate")
    lk_ids = ctx.lookup_ids()
    layers_seen: set[str] = set()
    tabs_seen: set[str] = set()
    detected: set[str] = set()
    required_covered: set[tuple] = set()
    length_covered: set[tuple] = set()

    for r in ctx.val_rules:
        rid = r.get("id")
        m = None
        if not isinstance(rid, str) or not rid.strip():
            err("F-ID", "Validation rule without an ID", "Validate")
            rid = f"<no id: {as_dict(r.get('check')).get('type')}>"
        else:
            m = VAL_ID_RE.match(rid)
            if not m:
                err("F-ID", f"Validation id '{rid}' must look like VAL-F-001 (F, B, C, U or R)", rid)
        sev = r.get("severity")
        if sev not in SEVERITIES:
            err("F-SEVERITY", f"Rule {rid}: severity {sev!r} must be ERROR or WARNING", rid)
        layer = r.get("layer")
        if layer not in LAYERS:
            err("F-LAYER", f"Rule {rid}: layer {layer!r} must be one of {sorted(LAYERS)}", rid)
        else:
            layers_seen.add(layer)
            if m and LAYER_LETTER[layer] != m.group(1):
                err("F-LAYER", f"Rule {rid}: id letter {m.group(1)} does not match layer {layer}", rid)
        for key in ("logic", "expected"):
            if blank(r.get(key)):
                err("F-LOGIC", f"Rule {rid} has no {key}", rid)
        tab = r.get("tab")
        if ctx.tab(tab) is None:
            err("F-TAB", f"Rule {rid}: tab {tab!r} is not a target tab", rid)
        else:
            tabs_seen.add(tab)
        check = as_dict(r.get("check"))
        ctype = check.get("type")
        if ctype not in CHECK_PARAMS:
            err("F-CHECK", f"Rule {rid}: check type {ctype!r} is unknown", rid)
            continue
        for p in CHECK_PARAMS[ctype]:
            if blank(check.get(p)) and check.get(p) != 0:
                err("F-CHECK", f"Rule {rid}: check '{ctype}' needs '{p}'", rid)
        if ctype == "regex" and isinstance(check.get("pattern"), str):
            try:
                re.compile(check["pattern"])
            except re.error as exc:
                err("F-CHECK", f"Rule {rid}: pattern does not compile ({exc})", rid)
        if ctype == "range" and "min" not in check and "max" not in check:
            err("F-CHECK", f"Rule {rid}: range needs 'min' and/or 'max'", rid)
        if ctype == "allowed_from_lookup" and check.get("lookup") not in lk_ids:
            err("F-CHECK", f"Rule {rid}: lookup {check.get('lookup')!r} is not defined", rid)
        if ctype == "reconcile":
            if check.get("kind") not in RECONCILE_KINDS:
                err("F-CHECK", f"Rule {rid}: reconcile kind {check.get('kind')!r} must be one of {sorted(RECONCILE_KINDS)}", rid)
            if layer != "reconciliation":
                err("F-LAYER", f"Rule {rid}: reconcile checks belong to the reconciliation layer", rid)
        elif isinstance(tab, str) and ctx.tab(tab) is not None:
            for msg in _check_field_refs(ctx, check, tab):
                err("F-FIELD", f"Rule {rid}: {msg}", rid)
        for issue in as_list(r.get("detects")):
            if issue not in KNOWN_ISSUE_TYPES:
                err("F-DETECTS", f"Rule {rid}: unknown injected issue type {issue!r}", rid)
            else:
                detected.add(issue)
        if "detects" not in r:
            warn("F-DETECTS", f"Rule {rid} has no 'detects' list (use [] when none)", rid)
        if ctype == "required":
            required_covered |= {(tab, x) for x in as_list(check.get("fields"))}
        if ctype == "max_length":
            length_covered.add((tab, check.get("field")))

    for layer in CORE_LAYERS:
        if layer not in layers_seen:
            err("F-LAYER-COVERAGE", f"No validation rule in the {layer} layer", "Validate")
    if "reconciliation" not in layers_seen:
        err("F-LAYER-COVERAGE", "No reconciliation rule (source = accepted + rejected + excluded)", "Validate")
    for t in ctx.tabs:
        if not t.get("in_scope", True):
            continue
        if t.get("name") not in tabs_seen:
            err("F-TAB-COVERAGE", f"In-scope tab {t.get('name')} has no validation rule", "Validate")
        for c in items(t.get("columns")):
            key = (t.get("name"), c.get("name"))
            if c.get("required") is True and key not in required_covered:
                err("F-REQUIRED-COVERAGE", f"Required column {c.get('name')} of {t.get('name')} has no 'required' check", f"{key[0]}.{key[1]}")
            if c.get("max_length") and key not in length_covered:
                err("F-LENGTH-COVERAGE", f"Column {c.get('name')} of {t.get('name')} has max_length but no max_length check", f"{key[0]}.{key[1]}")
    for issue in sorted(MUST_DETECT - detected):
        warn("F-ISSUE-COVERAGE", f"No validation rule declares it detects injected issue {issue}", "Validate")
    return f


# ---------------------------------------------------------------------------- gate G
def gate_g(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("G", f)
    sec = ctx.doc.section("Traceability")
    if sec is None:
        err("G-TABLE", "Section 'Traceability' is missing", "Traceability")
        return f
    trace = next((t for t in sec.tables if {"Requirement", "Rules", "Test Cases"} <= set(t.header)), None)
    tests = next((t for t in sec.tables if {"Test Case", "Category", "Stage"} <= set(t.header)), None)
    if trace is None:
        err("G-TABLE", "Traceability needs a table with columns Requirement | Rules | Test Cases", "Traceability")
        return f
    if tests is None:
        err("G-TABLE", "Traceability needs a test case table with columns Test Case | Category | Stage", "Traceability")

    known_rules = (ctx.rule_ids() | {x.get("id") for x in ctx.exclusions} | {r.get("id") for r in ctx.val_rules}
                   | {c.get("id") for c in ctx.pkg_checks} | {c.get("id") for c in ctx.pkg_pre})
    known_rules = {r for r in known_rules if isinstance(r, str)}
    req_ids = {r.get("id") for r in ctx.requirements}
    test_rows = {row.get("Test Case"): row for row in (tests.rows if tests else [])}
    for d in dup_ids([{"id": k.get("Test Case")} for k in (tests.rows if tests else [])]):
        err("G-DUP", f"Duplicate test case {d}", "Traceability")

    traced_reqs: set[str] = set()
    traced_rules: set[str] = set()
    traced_tests: set[str] = set()
    for row in trace.rows:
        req = row.get("Requirement", "")
        if req in traced_reqs:
            err("G-DUP", f"Requirement {req} appears twice in the trace table", req)
        traced_reqs.add(req)
        if req not in req_ids:
            err("G-REQ", f"Trace row refers to unknown requirement {req!r}", req)
        rules = [x.strip() for x in row.get("Rules", "").split(",") if x.strip()]
        tcs = [x.strip() for x in row.get("Test Cases", "").split(",") if x.strip()]
        if not rules:
            err("G-RULES", f"Requirement {req} has no rule", req)
        if not tcs:
            err("G-TESTS", f"Requirement {req} has no test case", req)
        for r in rules:
            traced_rules.add(r)
            if r not in known_rules:
                err("G-RULE-REF", f"{req}: rule {r} does not exist in the SKILL", req)
        for t in tcs:
            traced_tests.add(t)
            if tests is not None and t not in test_rows:
                err("G-TEST-REF", f"{req}: test case {t} is not defined in the test case table", req)
    for req in sorted(r for r in req_ids if isinstance(r, str) and r not in traced_reqs):
        err("G-REQ", f"Requirement {req} is not in the trace table", req)
    for rid in sorted(known_rules - traced_rules):
        err("G-RULE-UNTRACED", f"Rule {rid} is not traced to any requirement", rid)

    if tests is not None:
        for tc, row in test_rows.items():
            if not TC_ID_RE.match(tc or ""):
                err("G-TEST-ID", f"Test case id {tc!r} must look like TC-T01", str(tc))
            if row.get("Stage") not in TEST_STAGES:
                err("G-TEST-STAGE", f"Test case {tc}: stage {row.get('Stage')!r} must be one of {sorted(TEST_STAGES)}", str(tc))
            if row.get("Category") not in TEST_CATEGORIES:
                err("G-TEST-CATEGORY", f"Test case {tc}: category {row.get('Category')!r} must be one of {TEST_CATEGORIES}", str(tc))
            if "Data Reference" in tests.header and blank(row.get("Data Reference")):
                err("G-TEST-DATA", f"Test case {tc} has no data reference", str(tc))
            if tc not in traced_tests:
                warn("G-TEST-ORPHAN", f"Test case {tc} is not used by any requirement", str(tc))
        for stage in ("transformation", "validation"):
            cats = {row.get("Category") for row in test_rows.values() if row.get("Stage") == stage}
            for cat in TEST_CATEGORIES:
                if stage == "transformation" and cat == "reconciliation":
                    continue
                if cat not in cats:
                    err("G-TEST-COVERAGE", f"No {stage} test case of category '{cat}' (slide 16 test matrix)", "Traceability")
    return f


# ---------------------------------------------------------------------------- gate H
def gate_h(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("H", f)
    pkg = ctx.package
    if not pkg:
        err("H-PACKAGE", "package is missing", "Package")
        return f
    pattern = as_dict(pkg.get("zip")).get("name_pattern")
    if blank(pattern):
        err("H-ZIP", "package.zip.name_pattern is missing", "Package")
    elif not str(pattern).lower().endswith(".zip"):
        err("H-ZIP", "package.zip.name_pattern must end with .zip", "Package")
    else:
        for var in re.findall(r"\{(\w+)\}", str(pattern)):
            if var not in ctx.parameters:
                err("H-ZIP", f"ZIP name placeholder {{{var}}} is not a defined parameter", "Package")
    files = items(pkg.get("files"))
    if not files:
        err("H-FILES", "package.files is empty", "Package")
    for d in dup_ids(files, "file"):
        err("H-FILES", f"Duplicate package file {d}", "Package")
    for p in files:
        name = p.get("file")
        if not isinstance(name, str) or not name.lower().endswith(".csv"):
            err("H-FILES", f"Package file {name!r} must be a .csv file", "Package")
        if not isinstance(p.get("required"), bool):
            err("H-FILES", f"Package file {name!r} needs 'required: true|false'", "Package")
    for t in ctx.tabs:
        if t.get("required") is True and t.get("in_scope", True):
            p = next((x for x in files if x.get("tab") == t.get("name")), None)
            if p is None or p.get("required") is not True:
                err("H-FILES", f"Required tab {t.get('name')} must be a required package file", "Package")
    csv = as_dict(pkg.get("csv"))
    for key in ("encoding", "delimiter", "line_ending", "column_order"):
        if blank(csv.get(key)):
            err("H-CSV", f"package.csv.{key} is missing", "Package")
    if not isinstance(csv.get("header_row_in_package"), bool):
        err("H-CSV", "package.csv.header_row_in_package must be true or false", "Package")
    if not blank(csv.get("encoding")) and str(csv.get("encoding")).lower().replace("-", "") not in ("utf8", "utf8sig"):
        err("H-CSV", f"package.csv.encoding {csv.get('encoding')!r} must be utf-8", "Package")
    man = as_dict(pkg.get("manifest"))
    if blank(man.get("file")):
        err("H-MANIFEST", "package.manifest.file is missing (the rubric requires a manifest)", "Package")
    if not as_list(man.get("required_elements")):
        err("H-MANIFEST", "package.manifest.required_elements is empty", "Package")
    if not as_list(man.get("file_entry_attributes")):
        err("H-MANIFEST", "package.manifest.file_entry_attributes is empty", "Package")
    elif "row_count" not in as_list(man.get("file_entry_attributes")):
        err("H-MANIFEST", "manifest file entries must carry row_count", "Package")
    for d in dup_ids(ctx.pkg_checks + ctx.pkg_pre):
        err("H-DUP", f"Duplicate package check id {d}", "Package")
    for c in ctx.pkg_checks + ctx.pkg_pre:
        cid = c.get("id")
        if not isinstance(cid, str) or not PKG_ID_RE.match(cid):
            err("H-CHECK", f"Package check id {cid!r} must look like PKG-001", "Package")
        if blank(c.get("text")):
            err("H-CHECK", f"Package check {cid} has no text", "Package")
    if not ctx.pkg_checks:
        err("H-CHECK", "package.checks is empty (integrity checks are required)", "Package")
    pre_text = " ".join(str(c.get("text", "")).lower() for c in ctx.pkg_pre)
    if "error" not in pre_text:
        err("H-PRECONDITION", "preconditions must state that unresolved ERROR validations block packaging", "Package")
    if "sign-off" not in pre_text and "sign off" not in pre_text:
        err("H-PRECONDITION", "preconditions must record the stakeholder sign-off gate", "Package")
    check_text = " ".join(str(c.get("text", "")).lower() for c in ctx.pkg_checks)
    for word, label in (("zip", "ZIP opens"), ("column", "column check"), ("row count", "row count check"),
                        ("manifest", "manifest check"), ("utf-8", "encoding check")):
        if word not in check_text:
            warn("H-CHECK", f"No package integrity check mentions {label}", "Package")
    return f


# ---------------------------------------------------------------------------- gate T (TBD hygiene)
def _collect_tbd_refs(node: Any, path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if (k == "tbd" or str(k).endswith("_tbd")) and isinstance(v, str):
                out.append((v, path))
            else:
                out += _collect_tbd_refs(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            tag = (v.get("id") or v.get("name") or i) if isinstance(v, dict) else i
            out += _collect_tbd_refs(v, f"{path}[{tag}]")
    return out


def gate_t(ctx: Ctx) -> list[Finding]:
    f: list[Finding] = []
    err, warn = _emitters("T", f)
    if not ctx.register:
        err("T-REGISTER", "TBD Register (yaml key tbd_register) is missing or empty", "TBD Register")
    ids = {e.get("id") for e in ctx.register}
    for d in dup_ids(ctx.register):
        err("T-DUP", f"Duplicate TBD id {d}", "TBD Register")
    for e in ctx.register:
        if not isinstance(e.get("id"), str) or not TBD_ID_RE.match(e["id"]):
            err("T-REGISTER", f"TBD id {e.get('id')!r} must look like TBD-001", "TBD Register")
        for key in ("item", "action", "status"):
            if blank(e.get(key)):
                err("T-REGISTER", f"TBD {e.get('id')} is missing '{key}'", "TBD Register")
        if not blank(e.get("status")) and e.get("status") not in ("open", "confirmed"):
            err("T-REGISTER", f"TBD {e.get('id')}: status must be open or confirmed", "TBD Register")
    used: set[str] = set()
    for sec in ("Object", "Target", "Mapping", "Transform", "Validate", "Package"):
        for ref, path in _collect_tbd_refs(ctx.doc.data(sec), sec):
            used.add(ref)
            if ref not in ids:
                err("T-REF", f"{path}: references {ref} which is not in the TBD Register", path)
    for e in ctx.register:
        if e.get("id") not in used:
            warn("T-UNUSED", f"{e.get('id')} is in the register but referenced nowhere", "TBD Register")
    for t in ctx.tabs:
        for key, label in (("tbd", "tab"), ("file_tbd", "file name"), ("required_tbd", "requiredness")):
            if blank(t.get(key)) and t.get("confirmed") is not True:
                err("T-UNMARKED", f"Tab {t.get('name')}: {label} is not marked TBD (and not confirmed: true)", f"tab {t.get('name')}")
        for c in items(t.get("columns")):
            if blank(c.get("tbd")) and c.get("confirmed") is not True:
                err("T-UNMARKED", f"Column {c.get('name')} of {t.get('name')} is not marked TBD (and not confirmed: true)", f"{t.get('name')}.{c.get('name')}")
    if blank(ctx.obj.get("tbd")) and ctx.obj.get("confirmed") is not True:
        err("T-UNMARKED", "object (Fusion object / profile) is not marked TBD", "Object")
    if blank(ctx.package.get("tbd")) and ctx.package.get("confirmed") is not True:
        err("T-UNMARKED", "package conventions are not marked TBD", "Package")
    status = str(ctx.doc.front_matter.get("status", "")).lower()
    open_ids = [e.get("id") for e in ctx.register if e.get("status") == "open"]
    if status == "final" and open_ids:
        err("T-FINAL", f"status is final but {len(open_ids)} TBD items are still open", "front matter")
    elif open_ids:
        warn("T-OPEN", f"{len(open_ids)} TBD items are open (SKILL status: {status or 'unset'})", "TBD Register")
    return f


GATES: dict[str, tuple[str, Callable[[Ctx], list[Finding]]]] = {
    "A": ("Syntax / schema (and object definition)", gate_a),
    "C": ("Target structure", gate_c),
    "D": ("Mapping completeness", gate_d),
    "E": ("Transformation completeness", gate_e),
    "F": ("Validation completeness", gate_f),
    "G": ("Traceability", gate_g),
    "H": ("Packaging conventions", gate_h),
    "T": ("TBD hygiene", gate_t),
}


# ---------------------------------------------------------------------------- API and CLI
@dataclass
class LintResult:
    path: str
    gates_run: list[str]
    findings: list[Finding]

    @property
    def errors(self) -> list[Finding]:
        return [x for x in self.findings if x.severity == "ERROR"]

    @property
    def warnings(self) -> list[Finding]:
        return [x for x in self.findings if x.severity == "WARNING"]

    def gate_status(self, gate: str) -> str:
        fs = [x for x in self.findings if x.gate == gate]
        if any(x.severity == "ERROR" for x in fs):
            return "FAIL"
        return "WARN" if fs else "PASS"

    def passed(self, strict: bool = False) -> bool:
        return not self.errors and not (strict and self.warnings)

    def codes(self) -> set[str]:
        return {x.code for x in self.findings}


def lint_doc(doc: SkillDoc, gates: Iterable[str] | None = None) -> LintResult:
    selected = [g for g in (gates or GATES) if g in GATES]
    ctx = Ctx(doc)
    findings: list[Finding] = []
    for g in selected:
        findings += GATES[g][1](ctx)
    return LintResult(path=doc.path, gates_run=selected, findings=findings)


def lint_file(path: str | Path, gates: Iterable[str] | None = None) -> LintResult:
    return lint_doc(load_skill(path), gates)


def render_text(res: LintResult) -> str:
    lines = [f"SKILL lint: {res.path}", ""]
    for g in res.gates_run:
        lines.append(f"Gate {g}  {GATES[g][0]:<45} {res.gate_status(g)}")
    lines.append("")
    for fnd in res.findings:
        loc = f" [{fnd.location}]" if fnd.location else ""
        lines.append(f"{fnd.severity:<7} {fnd.gate} {fnd.code}{loc}: {fnd.message}")
    lines.append("")
    lines.append(f"Result: {'PASS' if not res.errors else 'FAIL'} - {len(res.errors)} error(s), {len(res.warnings)} warning(s)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lint a migration SKILL.md (gates A, C, D, E, F, G, H, T).")
    ap.add_argument("skill", nargs="?", default=str(DEFAULT_SKILL), help="path to SKILL.md")
    ap.add_argument("--gates", help="comma separated gates to run, default all (A,C,D,E,F,G,H,T)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = ap.parse_args(argv)
    path = Path(args.skill)
    if not path.exists():
        print(f"SKILL file not found: {path}", file=sys.stderr)
        return 2
    gates = [g.strip().upper() for g in args.gates.split(",")] if args.gates else None
    if gates and any(g not in GATES for g in gates):
        print(f"Unknown gate in {args.gates!r}; valid gates: {','.join(GATES)}", file=sys.stderr)
        return 2
    res = lint_file(path, gates)
    if args.json:
        print(json.dumps({"path": res.path, "gates": {g: res.gate_status(g) for g in res.gates_run},
                          "errors": len(res.errors), "warnings": len(res.warnings),
                          "findings": [asdict(x) for x in res.findings]}, indent=2))
    else:
        print(render_text(res))
    return 0 if res.passed(args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
