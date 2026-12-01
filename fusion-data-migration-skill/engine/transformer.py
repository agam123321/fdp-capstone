"""Transformation engine: apply the SKILL.md rules to the Source CSV and write the FBDI tab CSVs.

Everything the engine does comes from ``skills/inventory-item/SKILL.md`` (read with ``skill_parser``):
tabs and column order (Target), the mapping pipelines (Mapping), rule definitions, lookups and
exclusions (Transform) and the CSV conventions (Package). No Oracle value is hardcoded here.

Flow (``Transformer.run``):
    1. run the linter; refuse to transform when it fails (``LintFailed``)
    2. read ``output/source_items.csv`` (generated with ``loader`` when missing)
    3. apply the exclusion rules (EX-001, EX-002) in SKILL order
    4. apply every mapping row's rule pipeline to each remaining row
    5. write one CSV per tab, ``staging_items.csv``, ``excluded_items.csv``,
       ``execution_log.jsonl`` and ``transform_summary.json`` into the output folder

Usage:
    python engine/transformer.py [--skill PATH] [--source CSV] [--workbook XLSX] [--output-dir DIR]
                                 [--batch-id N] [--run-id ID] [--as-of YYYY-MM-DD]
Exit code: 0 = done, 1 = lint failed (nothing written), 2 = other error (missing file, bad SKILL).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, NamedTuple

import linter
import loader
from skill_parser import SkillDoc, load_skill

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
LOG_FILE = "execution_log.jsonl"
SUMMARY_FILE = "transform_summary.json"
EXCLUDED_FILE = "excluded_items.csv"
EXCLUDED_COLUMNS = ["SOURCE_ROW_NUMBER", "EXCEL_ROW", "RECORD_KEY", "EXCLUSION_RULE", "REASON"]
PARAM_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
FLAG_MAP = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}
SIMPLE_NORMALIZERS: dict[str, Callable[[str], str]] = {
    "trim": lambda v: v.strip(), "uppercase": lambda v: v.upper(), "lowercase": lambda v: v.lower(),
}


class TransformError(Exception):
    """The SKILL.md or an input file cannot be used for transformation."""


class LintFailed(TransformError):
    """The linter reported errors. Nothing is transformed."""

    def __init__(self, result: linter.LintResult):
        super().__init__(f"SKILL lint failed with {len(result.errors)} error(s)")
        self.result = result


class R(NamedTuple):
    """Result of one rule application."""
    value: str
    action: str | None = None  # UNMAPPED | INVALID when the rule could not convert the input
    reason: str = ""
    before: str | None = None  # overrides the logged "before" (multi-field rules)


def is_blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


@dataclass
class Env:
    """Context of the field being computed: raw source row, target columns computed so far, log keys."""
    source: dict[str, str] = field(default_factory=dict)
    target: dict[str, str] = field(default_factory=dict)
    source_row: int = 0
    record_key: str = ""
    tab: str = ""
    mapping_id: str = ""
    field: str = ""
    source_field: str = ""
    required: bool = True


@dataclass
class Lookup:
    id: str
    sheet: str
    key_column: str
    value_column: str
    active_column: str = ""
    trim: bool = True
    ignore_case: bool = True
    blank_value_is_unmapped: bool = True
    entries: dict[str, tuple[str, str]] = field(default_factory=dict)  # key -> (fusion value, active flag)

    def norm(self, key: Any) -> str:
        k = "" if key is None else str(key)
        if self.trim:
            k = k.strip()
        return k.upper() if self.ignore_case else k

    def resolve(self, key: Any) -> tuple[str, str, str]:
        """Return (status, fusion value, active flag); status is found, blank_input, unknown or retired."""
        k = self.norm(key)
        if k == "":
            return "blank_input", "", ""
        entry = self.entries.get(k)
        if entry is None:
            return "unknown", "", ""
        if entry[0].strip() == "" and self.blank_value_is_unmapped:
            return "retired", "", entry[1]
        return "found", entry[0], entry[1]


@dataclass
class RunResult:
    run_id: str
    source_rows: int
    source_generated: bool
    excluded: list[dict[str, Any]]
    tab_rows: dict[str, int]
    staging_rows: int
    log_entries: int
    rule_stats: dict[str, dict[str, int]]
    files: dict[str, str]
    lint: dict[str, Any]

    @property
    def transformed_rows(self) -> int:
        return self.staging_rows


class Transformer:
    def __init__(self, skill_path: Path | str = DEFAULT_SKILL, source_csv: Path | str | None = None,
                 workbook: Path | str | None = None, output_dir: Path | str = DEFAULT_OUTPUT_DIR,
                 params: dict[str, str] | None = None):
        self.skill_path = Path(skill_path)
        if not self.skill_path.exists():
            raise TransformError(f"SKILL file not found: {self.skill_path}")
        self.doc: SkillDoc = load_skill(self.skill_path)
        self.obj = self.doc.data("Object").get("object") or {}
        self.target = self.doc.data("Target").get("target") or {}
        self.mapping: list[dict] = self.doc.data("Mapping").get("mapping") or []
        tr = self.doc.data("Transform").get("transform") or {}
        self.rules: dict[str, dict] = {r["id"]: r for r in tr.get("rules") or []}
        self.exclusions: list[dict] = tr.get("exclusions") or []
        self.lookup_defs: list[dict] = tr.get("lookups") or []
        self.package_csv: dict = (self.doc.data("Package").get("package") or {}).get("csv") or {}
        self.source_csv = self._resolve(source_csv or self.obj.get("source_file", "output/source_items.csv"))
        self.workbook = self._resolve(workbook or self.obj.get("source_workbook", "samples/ebs_inventory_items.xlsx"))
        self.output_dir = Path(output_dir)
        self.params = {name: str(spec.get("default", "")) for name, spec in (self.target.get("parameters") or {}).items()}
        for name, value in (params or {}).items():
            if name not in self.params:
                raise TransformError(f"Unknown parameter {name!r}; SKILL defines {sorted(self.params)}")
            self.params[name] = str(value)

        self.tabs = [t for t in self.target.get("tabs") or [] if t.get("in_scope", True)]
        self.lookups: dict[str, Lookup] = {}
        self._sink: Callable[[dict], None] | None = None
        self._quiet = False
        self.rule_stats: dict[str, dict[str, int]] = {}
        self._seq = 0

    # ------------------------------------------------------------------ setup helpers
    def _check_skill(self) -> None:
        """Structural checks on the SKILL data; run() calls this after the linter passed."""
        if not (self.obj and self.target and self.mapping and self.rules):
            raise TransformError("SKILL.md is missing Object, Target, Mapping or Transform data")
        for rid, rule in self.rules.items():
            if rule.get("type") not in self.handlers():
                raise TransformError(f"Rule {rid}: unsupported rule type {rule.get('type')!r}")

    @staticmethod
    def _resolve(path: Path | str) -> Path:
        p = Path(path)
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    def _load_lookups(self) -> None:
        self.lookups = {}
        for d in self.lookup_defs:
            lk = Lookup(id=d["id"], sheet=d["sheet"], key_column=d["key_column"], value_column=d["value_column"],
                        active_column=d.get("active_column", ""), trim=bool(d.get("trim", True)),
                        ignore_case=bool(d.get("ignore_case", True)),
                        blank_value_is_unmapped=bool(d.get("blank_value_is_unmapped", True)))
            header, rows = loader.read_sheet(self.workbook, lk.sheet)
            for col in (lk.key_column, lk.value_column, lk.active_column):
                if col and col not in header:
                    raise TransformError(f"Lookup {lk.id}: column {col!r} not found in sheet {lk.sheet}")
            for row in rows:
                key = lk.norm(row.get(lk.key_column))
                if key and key not in lk.entries:  # first occurrence wins
                    lk.entries[key] = (row.get(lk.value_column, ""), row.get(lk.active_column, "") if lk.active_column else "")
            self.lookups[lk.id] = lk

    def _read_source(self) -> tuple[list[dict[str, str]], bool]:
        generated = False
        if not self.source_csv.exists():
            if not self.workbook.exists():
                raise TransformError(f"Source CSV {self.source_csv} is missing and workbook {self.workbook} not found")
            loader.extract(self.workbook, self.source_csv)
            generated = True
        encoding = "utf-8-sig" if str(self.obj.get("source_encoding", "utf-8")).lower() in ("utf-8", "utf8") else self.obj["source_encoding"]
        with self.source_csv.open("r", encoding=encoding, newline="") as fh:
            reader = csv.DictReader(fh, restval="")
            header = reader.fieldnames or []
            missing = [c for c in self.obj.get("source_columns") or [] if c not in header]
            if missing:
                raise TransformError(f"Source CSV {self.source_csv} lacks columns required by SKILL: {missing}")
            rows = [{k: (v if v is not None else "") for k, v in r.items()} for r in reader]
        return rows, generated

    def _subst(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            if m.group(1) not in self.params:
                raise TransformError(f"Unknown parameter ${{{m.group(1)}}} in SKILL constant {text!r}")
            return self.params[m.group(1)]
        return PARAM_RE.sub(repl, text)

    # ------------------------------------------------------------------ logging and statistics
    def _stat(self, rule_id: str, key: str) -> None:
        if not self._quiet:
            s = self.rule_stats.setdefault(rule_id, {"applied": 0, "changed": 0, "unmapped": 0, "invalid": 0, "excluded": 0})
            s[key] += 1

    def _emit(self, rule_id: str, rule_type: str, action: str, before: str, after: str, env: Env, message: str = "") -> None:
        if self._quiet or self._sink is None:
            return
        self._seq += 1
        self._sink({
            "seq": self._seq, "run_id": self.params.get("RUN_ID", ""), "rule_id": rule_id, "rule_type": rule_type,
            "action": action, "source_row_number": env.source_row, "excel_row": env.source_row + 1,
            "record_key": env.record_key, "tab": env.tab, "mapping_id": env.mapping_id, "field": env.field,
            "source_field": env.source_field, "before": before, "after": after, "message": message,
        })

    # ------------------------------------------------------------------ rule application
    def apply_rule(self, rule_id: str, value: str, env: Env) -> str:
        rule = self.rules.get(rule_id)
        if rule is None:
            raise TransformError(f"Unknown rule id {rule_id!r}")
        res: R = self.handlers()[rule["type"]](self, rule, value, env)
        changed = res.value != value
        self._stat(rule_id, "applied")
        if changed:
            self._stat(rule_id, "changed")
        if res.action:
            self._stat(rule_id, res.action.lower())
        if changed or res.action:
            self._emit(rule_id, rule["type"], res.action or "CHANGED", value if res.before is None else res.before,
                       res.value, env, res.reason)
        return res.value

    def run_pipeline(self, rule_ids: list[str], value: str, env: Env) -> str:
        for rid in rule_ids or []:
            value = self.apply_rule(rid, value, env)
        return value

    def evaluate_example(self, rule_id: str, example_input: Any) -> str:
        """Apply one rule to a SKILL ``expected`` input without logging (used by tests).

        A dict input carries named values: ``current`` is the pipeline value, the other keys are
        available as source columns and as already computed target columns."""
        env = Env()
        current = ""
        if isinstance(example_input, dict):
            current = str(example_input.get("current", ""))
            env.source = {k: str(v) for k, v in example_input.items() if k != "current"}
            env.target = dict(env.source)
        else:
            current = "" if example_input is None else str(example_input)
        self._quiet = True
        try:
            if not self.lookups:
                self._load_lookups()
            return self.apply_rule(rule_id, current, env)
        finally:
            self._quiet = False

    # ---- handlers: (self, rule, value, env) -> R
    def _h_trim(self, rule, value, env):
        return R(value.strip())

    def _h_uppercase(self, rule, value, env):
        return R(value.upper())

    def _h_lowercase(self, rule, value, env):
        return R(value.lower())

    def _h_digits_only(self, rule, value, env):
        return R(re.sub(r"[^0-9]", "", value))

    def _h_regex_replace(self, rule, value, env):
        p = rule.get("params") or {}
        flags = 0
        for ch in str(p.get("flags", "")):
            flags |= FLAG_MAP.get(ch.lower(), 0)
        return R(re.sub(p["pattern"], p.get("replacement", ""), value, flags=flags))

    def _h_default(self, rule, value, env):
        p = rule.get("params") or {}
        when = p.get("when", "blank")
        if when != "blank":
            raise TransformError(f"Rule {rule['id']}: unsupported default condition {when!r}")
        return R(str(p.get("value", ""))) if is_blank(value) else R(value)

    def _h_map(self, rule, value, env):
        p = rule.get("params") or {}
        values = {str(k): str(v) for k, v in (p.get("values") or {}).items()}
        if value in values:
            return R(values[value])
        if is_blank(value):
            return R("" if p.get("on_unknown", "blank") == "blank" else value)
        keep = p.get("on_unknown", "blank") == "keep"
        return R(value if keep else "", "UNMAPPED", f"value {value!r} not in map")

    def _h_lookup(self, rule, value, env):
        p = rule.get("params") or {}
        lk = self.lookups.get(p.get("lookup"))
        if lk is None:
            raise TransformError(f"Rule {rule['id']}: lookup {p.get('lookup')!r} is not defined")
        status, fusion, _ = lk.resolve(value)
        if status == "found":
            return R(fusion)
        keep = p.get("on_unknown", "blank") == "keep"
        out = value if keep else ""
        if status == "blank_input":
            return R(out, "UNMAPPED" if env.required else None, "blank source value")
        reason = f"code not found in {lk.id}" if status == "unknown" else f"{lk.id} has no Fusion value (retired)"
        return R(out, "UNMAPPED", reason)

    @staticmethod
    def _py_format(fmt: str) -> str:
        return fmt.replace("YYYY", "%Y").replace("MM", "%m").replace("DD", "%d")

    def _h_date(self, rule, value, env):
        p = rule.get("params") or {}
        if is_blank(value):
            return R("")
        for fmt in p.get("input_formats") or []:
            try:
                parsed = dt.datetime.strptime(value.strip(), self._py_format(fmt))
            except ValueError:
                continue
            return R(parsed.strftime(self._py_format(p["output_format"])))
        if p.get("on_invalid", "blank") == "keep":
            return R(value, "INVALID", "date not in any input format")
        return R("", "INVALID", "date not in any input format")

    @staticmethod
    def _scope_value(spec: dict, current: str, env: Env) -> str:
        if "literal" in spec:
            return str(spec["literal"])
        scope = spec.get("scope", "current")
        if scope == "current":
            return current
        fname = spec.get("field")
        if scope == "source":
            return env.source.get(fname, "")
        if scope == "target":
            return env.target.get(fname, "")
        raise TransformError(f"Unsupported conditional scope {scope!r}")

    def _h_conditional(self, rule, value, env):
        p = rule.get("params") or {}
        when = p.get("when") or {}
        probe = self._scope_value(when, value, env)
        op = when.get("op", "blank")
        if op == "blank":
            hit = is_blank(probe)
        elif op == "not_blank":
            hit = not is_blank(probe)
        elif op == "equals":
            hit = probe == str(when.get("value", ""))
        elif op == "not_equals":
            hit = probe != str(when.get("value", ""))
        else:
            raise TransformError(f"Rule {rule['id']}: unsupported condition op {op!r}")
        return R(self._scope_value(p.get("then") or {}, value, env) if hit else self._scope_value(p.get("else") or {}, value, env))

    def _h_concat(self, rule, value, env):
        parts, raw = [], {}
        for part in (rule.get("params") or {}).get("parts") or []:
            if "literal" in part:
                parts.append(str(part["literal"]))
                continue
            fname = part["field"]
            raw[fname] = env.source.get(fname, "")
            saved = env.source_field
            env.source_field = fname
            try:
                parts.append(self.run_pipeline(part.get("rules") or [], raw[fname], env))
            finally:
                env.source_field = saved
        return R("".join(parts), before=json.dumps(raw, ensure_ascii=False))

    @classmethod
    def handlers(cls) -> dict[str, Callable]:
        return {
            "trim": cls._h_trim, "uppercase": cls._h_uppercase, "lowercase": cls._h_lowercase,
            "map": cls._h_map, "lookup": cls._h_lookup, "date": cls._h_date, "digits_only": cls._h_digits_only,
            "concat": cls._h_concat, "default": cls._h_default, "conditional": cls._h_conditional,
            "regex_replace": cls._h_regex_replace,
        }

    # ------------------------------------------------------------------ keys and exclusions
    def record_key(self, row: dict[str, str]) -> str:
        norms = [SIMPLE_NORMALIZERS[n] for n in self.obj.get("business_key_normalization") or [] if n in SIMPLE_NORMALIZERS]
        parts = []
        for col in self.obj.get("business_key") or []:
            v = row.get(col, "")
            for fn in norms:
                v = fn(v)
            parts.append(v)
        return "|".join(parts)

    def _lookup_source_column(self, rule: dict) -> str:
        """Source column feeding a lookup: params.source_field, else the mapping row that applies the lookup."""
        p = rule.get("params") or {}
        if p.get("source_field"):
            return p["source_field"]
        for m in self.mapping:
            for rid in m.get("rules") or []:
                r = self.rules.get(rid) or {}
                if r.get("type") == "lookup" and (r.get("params") or {}).get("lookup") == p.get("lookup") and isinstance(m.get("source"), str):
                    return m["source"]
        raise TransformError(f"Exclusion {rule['id']}: cannot find the source column for lookup {p.get('lookup')!r}")

    def _make_exclusion_checks(self) -> list[tuple[dict, Callable[[int, dict], str | None]]]:
        checks = []
        for rule in self.exclusions:
            p = rule.get("params") or {}
            if rule.get("type") == "exact_duplicate":
                cols = self.obj.get("source_columns") if p.get("compare") == "all_source_columns" else p.get("compare")
                if not isinstance(cols, list) or not cols:
                    raise TransformError(f"Exclusion {rule['id']}: unsupported compare {p.get('compare')!r}")
                seen: dict[tuple, int] = {}

                def check(n, row, cols=cols, seen=seen):
                    sig = tuple(row.get(c, "") for c in cols)
                    first = seen.setdefault(sig, n)
                    return f"identical to source row {first}" if first != n else None
            elif rule.get("type") == "inactive_status":
                lk = self.lookups.get(p.get("lookup"))
                if lk is None:
                    raise TransformError(f"Exclusion {rule['id']}: lookup {p.get('lookup')!r} is not defined")
                src = self._lookup_source_column(rule)
                flag = str(p.get("exclude_when", "N")).upper()

                def check(n, row, lk=lk, src=src, flag=flag):
                    status, _, active = lk.resolve(row.get(src, ""))
                    if status in ("found", "retired") and active.strip().upper() == flag:
                        return f"{src} {row.get(src, '')!r} is {lk.id} {lk.active_column}={flag}"
                    return None
            else:
                raise TransformError(f"Exclusion {rule['id']}: unsupported type {rule.get('type')!r}")
            checks.append((rule, check))
        return checks

    # ------------------------------------------------------------------ mapping
    def _tab_mappings(self, tab_name: str) -> list[dict]:
        return [m for m in self.mapping if m.get("tab") == tab_name]

    def _compute_target(self, tab: dict, row: dict[str, str], env: Env) -> dict[str, str]:
        columns = tab.get("columns") or []
        required = {c["name"]: bool(c.get("required")) for c in columns}
        env.tab, env.target = tab["name"], {}
        for m in self._tab_mappings(tab["name"]):
            env.mapping_id, env.field = m["id"], m["target"]
            env.required = required.get(m["target"], False)
            src = m.get("source")
            env.source_field = ",".join(src) if isinstance(src, list) else (src or "")
            if "constant" in m:
                value = self._subst(str(m["constant"]))
            elif isinstance(src, list):
                value = ""
            else:
                value = row.get(src, "")
            env.target[m["target"]] = self.run_pipeline(m.get("rules") or [], value, env)
        missing = [c["name"] for c in columns if c["name"] not in env.target]
        if missing:
            raise TransformError(f"Tab {tab['name']}: no mapping row for column(s) {missing}")
        return env.target

    def _compute_carry(self, row: dict[str, str], env: Env, source_row: int) -> dict[str, str]:
        staging = self.target.get("staging") or {}
        out: dict[str, str] = {}
        env.tab, env.mapping_id, env.required = staging.get("file", "staging"), "", False
        for cf in staging.get("carry_fields") or []:
            env.field = cf["name"]
            if cf.get("generated"):
                out[cf["name"]] = str(source_row)
                continue
            env.source_field = cf.get("source", "")
            out[cf["name"]] = self.run_pipeline(cf.get("rules") or [], row.get(cf.get("source", ""), ""), env)
        return out

    # ------------------------------------------------------------------ output
    def _csv_dialect(self) -> dict[str, Any]:
        endings = {"CRLF": "\r\n", "LF": "\n"}
        return {"delimiter": self.package_csv.get("delimiter", ","), "quotechar": self.package_csv.get("quote_char", '"'),
                "lineterminator": endings.get(str(self.package_csv.get("line_ending", "CRLF")).upper(), "\r\n"),
                "quoting": csv.QUOTE_MINIMAL}

    def _write_csv(self, path: Path, header: list[str], rows: list[list[str]]) -> None:
        with path.open("w", encoding=self.package_csv.get("encoding", "utf-8"), newline="") as fh:
            w = csv.writer(fh, **self._csv_dialect())
            w.writerow(header)
            w.writerows(rows)

    # ------------------------------------------------------------------ run
    def run(self) -> RunResult:
        lint = linter.lint_file(self.skill_path)
        if not lint.passed():
            raise LintFailed(lint)
        self._check_skill()
        lint_info = {"passed": True, "errors": len(lint.errors), "warnings": len(lint.warnings),
                     "gates": {g: lint.gate_status(g) for g in lint.gates_run}}

        rows, generated = self._read_source()
        self._load_lookups()
        self.rule_stats, self._seq = {}, 0
        out_dir = self.output_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        files: dict[str, str] = {}

        log_path = out_dir / LOG_FILE
        with log_path.open("w", encoding="utf-8", newline="") as log_fh:
            self._sink = lambda rec: log_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            try:
                kept, excluded = self._exclude(rows)
                tab_rows, staging_rows = self._map_rows(kept)
            finally:
                self._sink = None
        files["execution_log"] = LOG_FILE

        main_tab = next((t for t in self.tabs if t.get("required")), self.tabs[0])
        for tab in self.tabs:
            self._write_csv(out_dir / tab["file"], [c["name"] for c in tab["columns"]], tab_rows[tab["name"]])
            files[tab["name"]] = tab["file"]
        staging = self.target.get("staging") or {}
        staging_header = [c["name"] for c in main_tab["columns"]] + [cf["name"] for cf in staging.get("carry_fields") or []]
        self._write_csv(out_dir / staging.get("file", "staging_items.csv"), staging_header, staging_rows)
        files["staging"] = staging.get("file", "staging_items.csv")
        self._write_csv(out_dir / EXCLUDED_FILE, EXCLUDED_COLUMNS, [[str(e[c]) for c in EXCLUDED_COLUMNS] for e in excluded])
        files["excluded"] = EXCLUDED_FILE

        result = RunResult(run_id=self.params.get("RUN_ID", ""), source_rows=len(rows), source_generated=generated,
                           excluded=excluded, tab_rows={k: len(v) for k, v in tab_rows.items()},
                           staging_rows=len(staging_rows), log_entries=self._seq, rule_stats=self.rule_stats,
                           files=files, lint=lint_info)
        files["summary"] = SUMMARY_FILE
        self._write_summary(out_dir / SUMMARY_FILE, result, main_tab["name"])
        return result

    def _exclude(self, rows: list[dict[str, str]]) -> tuple[list[tuple[int, dict]], list[dict[str, Any]]]:
        checks = self._make_exclusion_checks()
        kept, excluded = [], []
        for n, row in enumerate(rows, start=1):
            key = self.record_key(row)
            hit = None
            for rule, check in checks:
                reason = check(n, row)
                if reason:
                    hit = (rule, reason)
                    break
            if hit is None:
                kept.append((n, row))
                continue
            rule, reason = hit
            excluded.append({"SOURCE_ROW_NUMBER": n, "EXCEL_ROW": n + 1, "RECORD_KEY": key,
                             "EXCLUSION_RULE": rule["id"], "REASON": reason})
            self._stat(rule["id"], "excluded")
            env = Env(source=row, source_row=n, record_key=key, tab="", field="(row)")
            self._emit(rule["id"], rule["type"], "EXCLUDED", "included", "excluded", env, reason)
        return kept, excluded

    def _map_rows(self, kept: list[tuple[int, dict]]) -> tuple[dict[str, list[list[str]]], list[list[str]]]:
        tab_rows: dict[str, list[list[str]]] = {t["name"]: [] for t in self.tabs}
        staging_rows: list[list[str]] = []
        main_tab = next((t for t in self.tabs if t.get("required")), self.tabs[0])
        for n, row in kept:
            env = Env(source=row, source_row=n, record_key=self.record_key(row))
            main_target: dict[str, str] = {}
            for tab in self.tabs:
                target = self._compute_target(tab, row, env)
                tab_rows[tab["name"]].append([target[c["name"]] for c in tab["columns"]])
                if tab is main_tab:
                    main_target = dict(target)
            carry = self._compute_carry(row, env, n)
            staging_rows.append([main_target[c["name"]] for c in main_tab["columns"]] + list(carry.values()))
        return tab_rows, staging_rows

    def _write_summary(self, path: Path, res: RunResult, main_tab: str) -> None:
        by_rule: dict[str, int] = {}
        for e in res.excluded:
            by_rule[e["EXCLUSION_RULE"]] = by_rule.get(e["EXCLUSION_RULE"], 0) + 1
        main_rows = res.tab_rows.get(main_tab, 0)
        summary = {
            "run_id": res.run_id, "skill": str(self.skill_path), "skill_name": self.doc.front_matter.get("name"),
            "skill_version": self.doc.front_matter.get("version"), "skill_status": self.doc.front_matter.get("status"),
            "parameters": self.params, "source_file": str(self.source_csv), "source_generated_by_loader": res.source_generated,
            "lint": res.lint, "source_rows": res.source_rows, "excluded_rows": len(res.excluded),
            "excluded_by_rule": by_rule, "main_tab": main_tab, "transformed_rows": main_rows,
            "tab_rows": res.tab_rows, "staging_rows": res.staging_rows,
            "row_accounting": {"source": res.source_rows, "excluded": len(res.excluded), "transformed": main_rows,
                               "balanced": res.source_rows == len(res.excluded) + main_rows},
            "log_entries": res.log_entries, "rule_stats": res.rule_stats, "files": res.files,
            "excluded": res.excluded,
        }
        path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Transform the Source CSV into FBDI tab CSVs using SKILL.md rules.")
    ap.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="path to SKILL.md")
    ap.add_argument("--source", type=Path, help="Source CSV (default: object.source_file; generated with loader if missing)")
    ap.add_argument("--workbook", type=Path, help="EBS workbook with the lookup sheets (default: object.source_workbook)")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    ap.add_argument("--batch-id", help="override parameter BATCH_ID")
    ap.add_argument("--run-id", help="override parameter RUN_ID")
    ap.add_argument("--as-of", help="override parameter AS_OF (YYYY-MM-DD)")
    args = ap.parse_args(argv)
    overrides = {k: v for k, v in (("BATCH_ID", args.batch_id), ("RUN_ID", args.run_id), ("AS_OF", args.as_of)) if v}
    try:
        t = Transformer(args.skill, args.source, args.workbook, args.output_dir, overrides)
        res = t.run()
    except LintFailed as exc:
        print(linter.render_text(exc.result), file=sys.stderr)
        print("Transformation refused: SKILL.md failed the linter.", file=sys.stderr)
        return 1
    except (TransformError, OSError, ValueError) as exc:
        print(f"Transformation failed: {exc}", file=sys.stderr)
        return 2
    by_rule: dict[str, int] = {}
    for e in res.excluded:
        by_rule[e["EXCLUSION_RULE"]] = by_rule.get(e["EXCLUSION_RULE"], 0) + 1
    print(f"Lint passed ({res.lint['errors']} errors, {res.lint['warnings']} warnings).")
    if res.source_generated:
        print(f"Source CSV was missing; generated with loader -> {t.source_csv}")
    print(f"Source rows: {res.source_rows}; excluded: {len(res.excluded)} {by_rule}; "
          f"transformed: {res.staging_rows}; log entries: {res.log_entries}")
    for tab, n in res.tab_rows.items():
        print(f"  {tab}: {n} rows -> {args.output_dir / res.files[tab]}")
    print(f"Staging, excluded rows, log and summary written to {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
