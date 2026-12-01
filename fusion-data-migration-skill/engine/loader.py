"""Extract step: read the EBS Excel workbook and write the Source CSV.

The Source CSV is a faithful copy of the SOURCE_ITEMS sheet. No cleansing is done here
(whitespace, casing and invalid codes are preserved) so that transformation and validation
can be proven against the raw extract.

Usage:
    python engine/loader.py [--input samples/ebs_inventory_items.xlsx] [--output output/source_items.csv]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from pathlib import Path

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = PROJECT_ROOT / "samples" / "ebs_inventory_items.xlsx"
DEFAULT_OUTPUT = PROJECT_ROOT / "output" / "source_items.csv"
SOURCE_SHEET = "SOURCE_ITEMS"
LOOKUP_SHEETS = ("UOM_MAP", "ITEM_CLASS_MAP", "STATUS_MAP", "ORG_CODES", "ITEM_TYPE_MAP")


def _to_text(value) -> str:
    """Convert a cell value to CSV text; None becomes an empty string."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d") if value.time() == dt.time(0) else value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value)) if abs(value) < 1e15 else repr(value)
    return str(value)


def read_sheet(path: Path, sheet: str) -> tuple[list[str], list[dict[str, str]]]:
    """Return (header, rows) for a sheet; rows are dicts of text values."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in wb.sheetnames:
            raise ValueError(f"Sheet '{sheet}' not found in {path}. Found: {wb.sheetnames}")
        it = wb[sheet].iter_rows(values_only=True)
        header = [str(h).strip() for h in next(it) if h is not None]
        rows = []
        for values in it:
            if all(v is None for v in values):
                continue
            rows.append({h: _to_text(v) for h, v in zip(header, values)})
        return header, rows
    finally:
        wb.close()


def load_lookups(path: Path = DEFAULT_INPUT) -> dict[str, list[dict[str, str]]]:
    """Return every lookup sheet as a list of row dicts."""
    return {name: read_sheet(path, name)[1] for name in LOOKUP_SHEETS}


def extract(input_path: Path = DEFAULT_INPUT, output_path: Path = DEFAULT_OUTPUT) -> int:
    """Write SOURCE_ITEMS to a UTF-8 CSV. Returns the number of data rows written."""
    header, rows = read_sheet(Path(input_path), SOURCE_SHEET)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract EBS item workbook to Source CSV")
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = ap.parse_args(argv)
    n = extract(args.input, args.output)
    print(f"Extracted {n} rows from {args.input} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
