"""Source quality profile for the EBS item extract.

Reads the Source CSV (from loader.py) and the lookup sheets from the workbook, then counts
data quality issues. Nothing is changed or removed; this only measures the raw source.

Outputs (default, in output/):
    source_quality_profile.json   machine-readable counts
    source_quality_profile.md     human-readable summary
    source_quality_issues.csv     one row per (source row, issue) for drill-down

Usage:
    python engine/source_profile.py [--csv output/source_items.csv] [--workbook samples/ebs_inventory_items.xlsx]
                             [--out-dir output] [--as-of 2025-01-01]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path

try:  # works both as `python engine/source_profile.py` and as a package import
    from loader import DEFAULT_INPUT, DEFAULT_OUTPUT, extract, load_lookups
except ImportError:  # pragma: no cover
    from engine.loader import DEFAULT_INPUT, DEFAULT_OUTPUT, extract, load_lookups

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = PROJECT_ROOT / "output"
DEFAULT_AS_OF = dt.date(2025, 1, 1)  # fixed so the profile is reproducible

MAX_ITEM_NUMBER_LEN = 40   # assumption; confirm against Fusion template in Sub-Task 2
MAX_DESCRIPTION_LEN = 240  # assumption; confirm against Fusion template in Sub-Task 2
MAX_LONG_DESCRIPTION_LEN = 4000

ISSUE_ORDER = [
    "exact_duplicate_row",
    "business_key_duplicate",
    "blank_description",
    "description_whitespace",
    "description_all_upper",
    "description_all_lower",
    "description_too_long",
    "control_characters",
    "blank_uom",
    "invalid_uom",
    "uom_needs_normalisation",
    "blank_item_class",
    "invalid_item_class",
    "retired_item_class",
    "item_class_needs_normalisation",
    "invalid_status",
    "invalid_org",
    "invalid_item_type",
    "inactive_status",
    "end_date_in_past",
    "end_date_before_start_date",
    "item_number_too_long",
    "item_number_needs_normalisation",
    "negative_price",
    "orphan_child_item",
]


def _norm(v: str) -> str:
    return (v or "").strip().upper()


def _parse_date(v: str) -> dt.date | None:
    v = (v or "").strip()
    if not v:
        return None
    try:
        return dt.date.fromisoformat(v[:10])
    except ValueError:
        return None


def read_source_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with Path(path).open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def profile(rows: list[dict[str, str]], lookups: dict[str, list[dict[str, str]]],
            as_of: dt.date = DEFAULT_AS_OF) -> tuple[dict, list[dict]]:
    """Return (summary, issue_rows). Row numbers are CSV data-row numbers + 1 (Excel row)."""
    uoms = {_norm(r["UOM_CODE"]) for r in lookups["UOM_MAP"]}
    uoms_exact = {r["UOM_CODE"] for r in lookups["UOM_MAP"]}
    classes = {r["ITEM_CLASS_CODE"]: r for r in lookups["ITEM_CLASS_MAP"]}
    statuses = {r["EBS_STATUS_CODE"]: r for r in lookups["STATUS_MAP"]}
    orgs = {r["EBS_ORG_CODE"] for r in lookups["ORG_CODES"]}
    types = {r["EBS_ITEM_TYPE"] for r in lookups["ITEM_TYPE_MAP"]}

    issues: list[dict] = []
    flagged: dict[str, set[int]] = defaultdict(set)

    def flag(i: int, issue: str, detail: str = "") -> None:
        row = rows[i]
        flagged[issue].add(i)
        issues.append({
            "EXCEL_ROW": i + 2,
            "INVENTORY_ITEM_ID": row.get("INVENTORY_ITEM_ID", ""),
            "ORGANIZATION_CODE": row.get("ORGANIZATION_CODE", ""),
            "SEGMENT1": row.get("SEGMENT1", ""),
            "ISSUE": issue,
            "DETAIL": detail,
        })

    # ---- duplicates
    seen_full: dict[tuple, int] = {}
    key_groups: dict[tuple, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        full = tuple(r.items())
        if full in seen_full:
            flag(i, "exact_duplicate_row", f"identical to Excel row {seen_full[full] + 2}")
        else:
            seen_full[full] = i
        key_groups[(_norm(r["ORGANIZATION_CODE"]), _norm(r["SEGMENT1"]))].append(i)
    dup_groups = {k: v for k, v in key_groups.items() if len(v) > 1}
    for key, idxs in dup_groups.items():
        for i in idxs[1:]:
            flag(i, "business_key_duplicate", f"org+item {key[0]}/{key[1]} first seen at Excel row {idxs[0] + 2}")

    item_numbers = {_norm(r["SEGMENT1"]) for r in rows}

    for i, r in enumerate(rows):
        # ---- description
        d = r["DESCRIPTION"]
        if not d.strip():
            flag(i, "blank_description", repr(d))
        else:
            if d != d.strip() or "  " in d:
                flag(i, "description_whitespace", repr(d[:60]))
            if any(c.isalpha() for c in d):
                if d.isupper():
                    flag(i, "description_all_upper", d[:60])
                elif d.islower():
                    flag(i, "description_all_lower", d[:60])
            if len(d) > MAX_DESCRIPTION_LEN:
                flag(i, "description_too_long", f"{len(d)} > {MAX_DESCRIPTION_LEN}")
            if any(ord(c) < 32 for c in d):
                flag(i, "control_characters", repr(d[:60]))

        # ---- UOM
        u = r["PRIMARY_UOM_CODE"]
        if not u.strip():
            flag(i, "blank_uom")
        elif _norm(u) not in uoms:
            flag(i, "invalid_uom", repr(u))
        elif u not in uoms_exact:
            flag(i, "uom_needs_normalisation", repr(u))

        # ---- item class
        c = r["ITEM_CLASS_CODE"]
        if not c.strip():
            flag(i, "blank_item_class")
        else:
            match = classes.get(c) or classes.get(_norm(c))
            if match is None:
                flag(i, "invalid_item_class", repr(c))
            else:
                if c not in classes:
                    flag(i, "item_class_needs_normalisation", repr(c))
                if match["ACTIVE_FLAG"] != "Y":
                    flag(i, "retired_item_class", repr(c))

        # ---- status / org / type
        st = r["INVENTORY_ITEM_STATUS_CODE"]
        if st not in statuses:
            flag(i, "invalid_status", repr(st))
        elif statuses[st]["IS_ACTIVE"] != "Y":
            flag(i, "inactive_status", st)
        if r["ORGANIZATION_CODE"] not in orgs:
            flag(i, "invalid_org", repr(r["ORGANIZATION_CODE"]))
        if r["ITEM_TYPE"] not in types:
            flag(i, "invalid_item_type", repr(r["ITEM_TYPE"]))

        # ---- dates
        end, start = _parse_date(r["END_DATE_ACTIVE"]), _parse_date(r["START_DATE_ACTIVE"])
        if end and end < as_of:
            flag(i, "end_date_in_past", f"{end} < {as_of}")
        if end and start and end < start:
            flag(i, "end_date_before_start_date", f"{end} < {start}")

        # ---- item number / numerics
        item = r["SEGMENT1"]
        if len(item) > MAX_ITEM_NUMBER_LEN:
            flag(i, "item_number_too_long", f"{len(item)} > {MAX_ITEM_NUMBER_LEN}")
        if item != item.strip() or item != item.upper():
            flag(i, "item_number_needs_normalisation", repr(item))
        try:
            if r["LIST_PRICE_PER_UNIT"] and float(r["LIST_PRICE_PER_UNIT"]) < 0:
                flag(i, "negative_price", r["LIST_PRICE_PER_UNIT"])
        except ValueError:
            flag(i, "negative_price", f"non-numeric {r['LIST_PRICE_PER_UNIT']!r}")

        # ---- parent / child
        parent = r["PARENT_ITEM_NUMBER"]
        if parent.strip() and _norm(parent) not in item_numbers:
            flag(i, "orphan_child_item", f"parent {parent} not in extract")

    # ---- reference-data summaries
    non_exact_dups = len(flagged["business_key_duplicate"] - flagged["exact_duplicate_row"])
    inactive_any = flagged["inactive_status"] | flagged["end_date_in_past"]
    boundary = {
        "item_number_len_min": min((len(r["SEGMENT1"]) for r in rows), default=0),
        "item_number_len_max": max((len(r["SEGMENT1"]) for r in rows), default=0),
        "description_len_max": max((len(r["DESCRIPTION"]) for r in rows), default=0),
        "rows_with_zero_price": sum(1 for r in rows if r["LIST_PRICE_PER_UNIT"] not in ("",) and _is_zero(r["LIST_PRICE_PER_UNIT"])),
    }
    summary = {
        "as_of_date": as_of.isoformat(),
        "total_rows": len(rows),
        "distinct_business_keys": len(key_groups),
        "duplicates": {
            "exact_duplicate_rows": len(flagged["exact_duplicate_row"]),
            "business_key_duplicate_groups": len(dup_groups),
            "business_key_duplicate_extra_rows": len(flagged["business_key_duplicate"]),
            "business_key_duplicate_extra_rows_not_exact": non_exact_dups,
        },
        "blanks": {
            "blank_description": len(flagged["blank_description"]),
            "blank_uom": len(flagged["blank_uom"]),
            "blank_item_class": len(flagged["blank_item_class"]),
        },
        "invalid_codes": {
            "invalid_uom": len(flagged["invalid_uom"]),
            "invalid_item_class": len(flagged["invalid_item_class"]),
            "retired_item_class": len(flagged["retired_item_class"]),
            "invalid_status": len(flagged["invalid_status"]),
            "invalid_org": len(flagged["invalid_org"]),
            "invalid_item_type": len(flagged["invalid_item_type"]),
        },
        "inactive": {
            "inactive_status": len(flagged["inactive_status"]),
            "end_date_in_past": len(flagged["end_date_in_past"]),
            "inactive_either": len(inactive_any),
        },
        "description_quality": {
            "whitespace": len(flagged["description_whitespace"]),
            "all_upper": len(flagged["description_all_upper"]),
            "all_lower": len(flagged["description_all_lower"]),
            "too_long": len(flagged["description_too_long"]),
            "control_characters": len(flagged["control_characters"]),
        },
        "normalisation_needed": {
            "uom": len(flagged["uom_needs_normalisation"]),
            "item_class": len(flagged["item_class_needs_normalisation"]),
            "item_number": len(flagged["item_number_needs_normalisation"]),
        },
        "other": {
            "end_date_before_start_date": len(flagged["end_date_before_start_date"]),
            "item_number_too_long": len(flagged["item_number_too_long"]),
            "negative_price": len(flagged["negative_price"]),
            "orphan_child_items": len(flagged["orphan_child_item"]),
        },
        "boundary": boundary,
        "issue_row_counts": {k: len(flagged[k]) for k in ISSUE_ORDER},
        "rows_with_any_issue": len({i for s in flagged.values() for i in s}),
        "rows_clean": len(rows) - len({i for s in flagged.values() for i in s}),
        "value_distribution": {
            "status": dict(Counter(r["INVENTORY_ITEM_STATUS_CODE"] for r in rows)),
            "organization": dict(Counter(r["ORGANIZATION_CODE"] for r in rows)),
            "item_type": dict(Counter(r["ITEM_TYPE"] for r in rows)),
        },
    }
    issues.sort(key=lambda x: (x["EXCEL_ROW"], ISSUE_ORDER.index(x["ISSUE"])))
    return summary, issues


def _is_zero(v: str) -> bool:
    try:
        return float(v) == 0.0
    except ValueError:
        return False


def render_markdown(s: dict) -> str:
    def block(title: str, d: dict) -> str:
        lines = [f"### {title}", "", "| Check | Count |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in d.items()]
        return "\n".join(lines) + "\n"

    parts = [
        "# Source Quality Profile - EBS Inventory Items",
        "",
        f"- As-of date for 'end date in past': {s['as_of_date']}",
        f"- Total source rows: {s['total_rows']}",
        f"- Distinct business keys (org + item number, normalised): {s['distinct_business_keys']}",
        f"- Rows with at least one issue: {s['rows_with_any_issue']}",
        f"- Rows with no issue detected: {s['rows_clean']}",
        "",
        block("Duplicates", s["duplicates"]),
        block("Blanks", s["blanks"]),
        block("Invalid codes", s["invalid_codes"]),
        block("Inactive", s["inactive"]),
        block("Description quality", s["description_quality"]),
        block("Needs normalisation (valid after trim and upper-case)", s["normalisation_needed"]),
        block("Other", s["other"]),
        block("Boundary observations", s["boundary"]),
        block("All issue types (rows flagged)", s["issue_row_counts"]),
    ]
    return "\n".join(parts)


def write_outputs(summary: dict, issues: list[dict], out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "source_quality_profile.json",
        "md": out_dir / "source_quality_profile.md",
        "issues": out_dir / "source_quality_issues.csv",
    }
    paths["json"].write_text(json.dumps(summary, indent=2), encoding="utf-8")
    paths["md"].write_text(render_markdown(summary), encoding="utf-8")
    with paths["issues"].open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["EXCEL_ROW", "INVENTORY_ITEM_ID", "ORGANIZATION_CODE",
                                           "SEGMENT1", "ISSUE", "DETAIL"], lineterminator="\r\n")
        w.writeheader()
        w.writerows(issues)
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Profile the Source CSV for data quality issues")
    ap.add_argument("--csv", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--workbook", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--as-of", type=dt.date.fromisoformat, default=DEFAULT_AS_OF)
    args = ap.parse_args(argv)

    if not args.csv.exists():
        extract(args.workbook, args.csv)
    _, rows = read_source_csv(args.csv)
    summary, issues = profile(rows, load_lookups(args.workbook), args.as_of)
    paths = write_outputs(summary, issues, args.out_dir)
    print(f"Profiled {summary['total_rows']} rows; {summary['rows_with_any_issue']} with issues")
    for k, p in paths.items():
        print(f"  {k}: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
