"""Generate samples/ebs_inventory_items.xlsx (synthetic Oracle EBS R12 item master extract).

Deterministic: no randomness, so re-running produces the same workbook content.
All data is synthetic. Fusion-side values in the lookup sheets are PLACEHOLDERS to be
confirmed against Oracle's published Item Import template in Sub-Task 2.

Sheets
------
SOURCE_ITEMS      MTL_SYSTEM_ITEMS_B-style rows, with deliberately injected quality issues
UOM_MAP           EBS UOM -> Fusion UOM
ITEM_CLASS_MAP    EBS item class -> Fusion item class (one retired class)
STATUS_MAP        EBS item status -> Fusion status, with IS_ACTIVE flag
ORG_CODES         EBS inventory org -> Fusion org
ITEM_TYPE_MAP     EBS user item type -> Fusion item type (placeholder)
INJECTED_ISSUES   Ground truth: which source rows carry which injected issue
GOLDEN_RECORDS    Clean rows with expected post-transform values (using the lookup sheets)

Run:  python samples/generate_sample.py
"""
from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

OUT_PATH = Path(__file__).resolve().parent / "ebs_inventory_items.xlsx"

SOURCE_COLUMNS = [
    "INVENTORY_ITEM_ID",
    "ORGANIZATION_ID",
    "ORGANIZATION_CODE",
    "SEGMENT1",
    "DESCRIPTION",
    "LONG_DESCRIPTION",
    "PRIMARY_UOM_CODE",
    "ITEM_TYPE",
    "INVENTORY_ITEM_STATUS_CODE",
    "ITEM_CLASS_CODE",
    "INVENTORY_ITEM_FLAG",
    "STOCK_ENABLED_FLAG",
    "MTL_TRANSACTIONS_ENABLED_FLAG",
    "PURCHASING_ITEM_FLAG",
    "CUSTOMER_ORDER_FLAG",
    "SHIPPABLE_ITEM_FLAG",
    "LIST_PRICE_PER_UNIT",
    "UNIT_WEIGHT",
    "WEIGHT_UOM_CODE",
    "PARENT_ITEM_NUMBER",
    "START_DATE_ACTIVE",
    "END_DATE_ACTIVE",
    "CREATION_DATE",
    "LAST_UPDATE_DATE",
]

# --------------------------------------------------------------------------- lookups
UOM_MAP = [
    ("UOM_CODE", "UOM_NAME", "UOM_CLASS", "FUSION_UOM_CODE", "NOTES"),
    ("EA", "Each", "Quantity", "Ea", "Fusion code is a placeholder (TBD confirm)"),
    ("BOX", "Box", "Quantity", "Box", "Fusion code is a placeholder (TBD confirm)"),
    ("CS", "Case", "Quantity", "Case", "Fusion code is a placeholder (TBD confirm)"),
    ("KG", "Kilogram", "Weight", "Kg", "Fusion code is a placeholder (TBD confirm)"),
    ("LB", "Pound", "Weight", "Lb", "Fusion code is a placeholder (TBD confirm)"),
    ("M", "Meter", "Length", "M", "Fusion code is a placeholder (TBD confirm)"),
    ("FT", "Foot", "Length", "Ft", "Fusion code is a placeholder (TBD confirm)"),
    ("L", "Liter", "Volume", "L", "Fusion code is a placeholder (TBD confirm)"),
    ("HR", "Hour", "Time", "Hr", "Fusion code is a placeholder (TBD confirm)"),
]
ITEM_CLASS_MAP = [
    ("ITEM_CLASS_CODE", "ITEM_CLASS_NAME", "FUSION_ITEM_CLASS", "ACTIVE_FLAG"),
    ("ELEC-COMP", "Electronic Components", "Electronic Components", "Y"),
    ("MECH-PART", "Mechanical Parts", "Mechanical Parts", "Y"),
    ("RAW-MAT", "Raw Materials", "Raw Materials", "Y"),
    ("PACK-MAT", "Packaging Materials", "Packaging Materials", "Y"),
    ("MRO-SUP", "MRO Supplies", "MRO Supplies", "Y"),
    ("SERV-ITEM", "Service Items", "Service Items", "Y"),
    ("FIN-GOOD", "Finished Goods", "Finished Goods", "Y"),
    ("OBS-CLASS", "Obsolete Class (retired)", "", "N"),
]
STATUS_MAP = [
    ("EBS_STATUS_CODE", "FUSION_STATUS", "IS_ACTIVE", "DESCRIPTION"),
    ("Active", "Active", "Y", "Fully active item"),
    ("Pending", "Pending", "Y", "Item pending approval"),
    ("Prototype", "Pending", "Y", "Prototype item, mapped to Pending"),
    ("Inactive", "Inactive", "N", "No longer used"),
    ("Obsolete", "Inactive", "N", "Obsolete item, mapped to Inactive"),
]
ORG_CODES = [
    ("EBS_ORG_CODE", "EBS_ORG_ID", "ORG_NAME", "FUSION_ORG_CODE", "IS_MASTER"),
    ("MST", 204, "Item Master Organization", "MST", "Y"),
    ("IO1", 207, "Seattle Plant", "SEA", "N"),
    ("IO2", 208, "Dallas Distribution Center", "DAL", "N"),
    ("IO3", 209, "Chicago Plant", "CHI", "N"),
]
ITEM_TYPE_MAP = [
    ("EBS_ITEM_TYPE", "DESCRIPTION", "FUSION_ITEM_TYPE"),
    ("P", "Purchased item", "Purchased Item"),
    ("RM", "Raw material", "Raw Material"),
    ("SA", "Subassembly", "Subassembly"),
    ("FG", "Finished good", "Finished Good"),
    ("MDL", "Model (parent)", "Model"),
    ("SV", "Service", "Service"),
]

UOM = {r[0]: r for r in UOM_MAP[1:]}
CLASSES = {r[0]: r for r in ITEM_CLASS_MAP[1:]}
STATUSES = {r[0]: r for r in STATUS_MAP[1:]}
ORGS = {r[0]: r for r in ORG_CODES[1:]}
TYPES = {r[0]: r for r in ITEM_TYPE_MAP[1:]}

# --------------------------------------------------------------------------- builders
ROWS: list[dict] = []
TRUTH: list[tuple] = []  # (row_index_in_ROWS, issue_type, notes)
GOLDEN: list[int] = []
_next_id = [100001]
_org_cycle = ["IO1", "IO2", "IO3", "MST"]


def _date(offset_days: int) -> dt.datetime:
    return dt.datetime(2015, 1, 5) + dt.timedelta(days=offset_days)


def make_row(item, desc, uom, itype, cls, *, org=None, status="Active", price=None, weight=None,
             wuom=None, parent=None, long_desc=None, end=None, shippable="Y", purchasing="Y",
             customer_order="Y", seq=None):
    idx = len(ROWS)
    org = org or _org_cycle[idx % 3]
    iid = _next_id[0]
    _next_id[0] += 1
    org_id = ORGS[org][1] if org in ORGS else 299
    created = _date((idx * 11) % 900)  # 2015-01 .. mid 2017, always before the injected end dates
    row = {
        "INVENTORY_ITEM_ID": iid,
        "ORGANIZATION_ID": org_id,
        "ORGANIZATION_CODE": org,
        "SEGMENT1": item,
        "DESCRIPTION": desc,
        "LONG_DESCRIPTION": long_desc if long_desc is not None else (
            f"{desc} - standard catalog entry" if isinstance(desc, str) and desc.strip() else None),
        "PRIMARY_UOM_CODE": uom,
        "ITEM_TYPE": itype,
        "INVENTORY_ITEM_STATUS_CODE": status,
        "ITEM_CLASS_CODE": cls,
        "INVENTORY_ITEM_FLAG": "Y",
        "STOCK_ENABLED_FLAG": "Y",
        "MTL_TRANSACTIONS_ENABLED_FLAG": "Y",
        "PURCHASING_ITEM_FLAG": purchasing,
        "CUSTOMER_ORDER_FLAG": customer_order,
        "SHIPPABLE_ITEM_FLAG": shippable,
        "LIST_PRICE_PER_UNIT": price,
        "UNIT_WEIGHT": weight,
        "WEIGHT_UOM_CODE": wuom,
        "PARENT_ITEM_NUMBER": parent,
        "START_DATE_ACTIVE": created,
        "END_DATE_ACTIVE": end,
        "CREATION_DATE": created,
        "LAST_UPDATE_DATE": created + dt.timedelta(days=90),
    }
    ROWS.append(row)
    return idx


def tag(idx, issue, notes=""):
    TRUTH.append((idx, issue, notes))


# --------------------------------------------------------------------------- clean base rows
def build_clean_rows():
    # Electronic components: resistors
    for i, ohms in enumerate(["100", "220", "470", "1K", "4.7K", "10K", "47K", "100K"]):
        make_row(f"EL-RES-{1001 + i}", f"Resistor, {ohms} ohm, 1/4W, 5%", "EA", "P", "ELEC-COMP",
                 price=round(0.02 + i * 0.005, 3), weight=0.001, wuom="KG")
    # Mechanical parts: bolts
    for i, (m, ln) in enumerate([(6, 20), (8, 30), (8, 40), (10, 50), (12, 60), (16, 80)]):
        make_row(f"ME-BLT-{2001 + i}", f"Hex bolt M{m} x {ln}mm, zinc plated", "EA", "P", "MECH-PART",
                 price=round(0.1 + i * 0.07, 2), weight=round(0.01 * (i + 1), 3), wuom="KG")
    # Raw materials
    raw = [
        ("RM-STL-3001", "Steel sheet 2mm, cold rolled", "KG", 1.85),
        ("RM-CUW-3002", "Copper wire 1.5mm2, bare", "M", 0.62),
        ("RM-RSN-3003", "Epoxy resin, two-part, clear", "L", 14.20),
        ("RM-ALR-3004", "Aluminum rod 12mm, 6061-T6", "FT", 3.40),
        ("RM-STL-3005", "Stainless steel bar 20mm, 304", "KG", 4.95),
        ("RM-PVC-3006", "PVC pellets, general purpose", "KG", 1.10),
    ]
    for item, desc, uom, price in raw:
        make_row(item, desc, uom, "RM", "RAW-MAT", price=price, shippable="N", customer_order="N")
    # Packaging
    pack = [
        ("PK-CRT-4001", "Corrugated carton 400x300x200mm", "EA", 0.85),
        ("PK-PLT-4002", "Wooden pallet 1200x1000mm", "EA", 12.50),
        ("PK-TPE-4003", "Packing tape 48mm, clear", "M", 0.03),
        ("PK-FLM-4004", "Stretch film 500mm, 23 micron", "KG", 2.75),
    ]
    for item, desc, uom, price in pack:
        make_row(item, desc, uom, "P", "PACK-MAT", price=price, shippable="N", customer_order="N")
    # MRO supplies
    mro = [
        ("MR-GLV-5001", "Nitrile gloves, size L, box of 100", "BOX", 9.90),
        ("MR-LUB-5002", "Machine lubricant ISO VG 68", "L", 7.30),
        ("MR-WPE-5003", "Industrial wipes, case of 12 rolls", "CS", 28.00),
        ("MR-SFT-5004", "Safety glasses, anti-fog", "EA", 3.60),
    ]
    for item, desc, uom, price in mro:
        make_row(item, desc, uom, "P", "MRO-SUP", price=price, shippable="N", customer_order="N")
    # Services
    make_row("SV-CAL-6001", "Calibration service, on-site", "HR", "SV", "SERV-ITEM", price=95.0,
             shippable="N", purchasing="N")
    make_row("SV-INS-6002", "Installation service, standard", "HR", "SV", "SERV-ITEM", price=120.0,
             shippable="N", purchasing="N")
    # Finished goods
    fg = [
        ("FG-PMP-7001", "Centrifugal pump 1.5kW, 230V", 245.00, 18.5),
        ("FG-PMP-7002", "Centrifugal pump 3.0kW, 400V", 389.00, 26.0),
        ("FG-VLV-7003", "Ball valve DN25, brass", 18.75, 0.65),
        ("FG-VLV-7004", "Ball valve DN50, stainless", 64.20, 2.10),
        ("FG-FLT-7005", "Inline filter 10 micron, 1 inch", 22.40, 0.80),
        ("FG-CTL-7006", "Pump controller panel, single phase", 310.00, 4.20),
    ]
    for item, desc, price, wt in fg:
        make_row(item, desc, "EA", "FG", "FIN-GOOD", price=price, weight=wt, wuom="KG",
                 customer_order="Y", purchasing="N")
    # Same item in a second organisation (legitimate multi-org rows, NOT duplicates)
    for idx in (0, 8, 14, 20, 24):
        base = ROWS[idx]
        other = "MST" if base["ORGANIZATION_CODE"] != "MST" else "IO1"
        r = make_row(base["SEGMENT1"], base["DESCRIPTION"], base["PRIMARY_UOM_CODE"], base["ITEM_TYPE"],
                     base["ITEM_CLASS_CODE"], org=other, price=base["LIST_PRICE_PER_UNIT"],
                     weight=base["UNIT_WEIGHT"], wuom=base["WEIGHT_UOM_CODE"])
        tag(r, "MULTI_ORG_VALID", f"Same item as row index {idx} in a different org; valid, not a duplicate")


# --------------------------------------------------------------------------- golden records
def mark_golden():
    # Hand-picked clean rows that cover each class, UOM type and status path
    picks = [0, 8, 14, 15, 18, 22, 24, 27, 28, 30]
    GOLDEN.extend(picks)
    for i in picks:
        tag(i, "GOLDEN", "Clean record with known expected output")


# --------------------------------------------------------------------------- injected issues
def inject_issues():
    # --- exact duplicates (same id, all columns identical)
    for src_idx in (2, 17):
        dup = copy.deepcopy(ROWS[src_idx])
        ROWS.append(dup)
        tag(len(ROWS) - 1, "DUP_EXACT", f"Exact copy of row index {src_idx}")

    # --- duplicate business key (new id, same org + item number)
    for src_idx, mod in ((3, "same_desc"), (9, "diff_desc"), (19, "diff_desc"), (26, "ws_case_key")):
        base = ROWS[src_idx]
        item = base["SEGMENT1"]
        desc = base["DESCRIPTION"]
        if mod == "diff_desc":
            desc = desc + " (rev B)"
        if mod == "ws_case_key":
            item = " " + item.lower() + " "
        r = make_row(item, desc, base["PRIMARY_UOM_CODE"], base["ITEM_TYPE"], base["ITEM_CLASS_CODE"],
                     org=base["ORGANIZATION_CODE"], price=base["LIST_PRICE_PER_UNIT"],
                     weight=base["UNIT_WEIGHT"], wuom=base["WEIGHT_UOM_CODE"])
        tag(r, "DUP_BUSINESS_KEY", f"Same org + item number as row index {src_idx} ({mod})")

    # --- blank descriptions (None, whitespace only)
    for item, blank in (("EL-CAP-1101", None), ("EL-CAP-1102", "   "), ("ME-NUT-2101", None),
                        ("MR-TAP-5101", "\t"), ("PK-LBL-4101", None)):
        cls = {"EL": "ELEC-COMP", "ME": "MECH-PART", "MR": "MRO-SUP", "PK": "PACK-MAT"}[item[:2]]
        r = make_row(item, blank, "EA", "P", cls, price=0.5, long_desc=None)
        tag(r, "BLANK_DESCRIPTION", repr(blank))

    # --- inconsistent descriptions: casing
    for item, desc in (("EL-CAP-1103", "CERAMIC CAPACITOR 100NF 50V"),
                       ("EL-CAP-1104", "ceramic capacitor 220nf 50v"),
                       ("ME-NUT-2102", "HEX NUT M8, ZINC PLATED"),
                       ("ME-NUT-2103", "hex nut m10, zinc plated")):
        cls = "ELEC-COMP" if item.startswith("EL") else "MECH-PART"
        r = make_row(item, desc, "EA", "P", cls, price=0.15)
        tag(r, "DESC_CASING", "all upper or all lower case")

    # --- inconsistent descriptions: whitespace
    for item, desc in (("EL-CAP-1105", "  Ceramic capacitor 330nF 50V"),
                       ("ME-NUT-2104", "Hex nut M12,   zinc  plated  "),
                       ("ME-WSH-2105", "Flat washer   M8"),
                       ("MR-TAP-5102", "Masking tape 25mm   ")):
        cls = "ELEC-COMP" if item.startswith("EL") else ("MECH-PART" if item.startswith("ME") else "MRO-SUP")
        r = make_row(item, desc, "EA", "P", cls, price=0.2)
        tag(r, "DESC_WHITESPACE", "leading, trailing or repeated spaces")

    # --- invalid / unknown UOM
    for item, uom, note in (("ME-SCR-2201", "EACH", "unknown code"),
                            ("ME-SCR-2202", "XX", "unknown code"),
                            ("ME-SCR-2203", None, "blank UOM"),
                            ("ME-SCR-2204", "PCS", "unknown code (not in UOM_MAP)")):
        r = make_row(item, f"Machine screw {item[-4:]}, steel", uom, "P", "MECH-PART", price=0.09)
        tag(r, "INVALID_UOM", note)
    r = make_row("ME-SCR-2205", "Machine screw 2205, steel", " ea ", "P", "MECH-PART", price=0.09)
    tag(r, "UOM_CASE_VARIANT", "valid after trim + upper-case")

    # --- invalid / unknown / retired item class
    for item, cls, issue, note in (("MR-ODD-5201", "ZZ-999", "INVALID_ITEM_CLASS", "unknown code"),
                                   ("MR-ODD-5202", "UNKNOWN", "INVALID_ITEM_CLASS", "unknown code"),
                                   ("MR-ODD-5203", None, "BLANK_ITEM_CLASS", "blank item class"),
                                   ("MR-ODD-5204", "OBS-CLASS", "RETIRED_ITEM_CLASS", "class inactive (N)"),
                                   ("MR-ODD-5205", "OBS-CLASS", "RETIRED_ITEM_CLASS", "class inactive (N)")):
        r = make_row(item, f"Miscellaneous supply {item[-4:]}", "EA", "P", cls, price=1.0)
        tag(r, issue, note)
    r = make_row("MR-ODD-5206", "Miscellaneous supply 5206", "EA", "P", " mro-sup ", price=1.0)
    tag(r, "ITEM_CLASS_CASE_VARIANT", "valid after trim + upper-case")

    # --- unknown status, org and item type
    r = make_row("MR-ODD-5207", "Miscellaneous supply 5207", "EA", "P", "MRO-SUP", status="XYZ", price=1.0)
    tag(r, "UNKNOWN_STATUS", "status not in STATUS_MAP")
    r = make_row("MR-ODD-5208", "Miscellaneous supply 5208", "EA", "P", "MRO-SUP", org="ZZ9", price=1.0)
    tag(r, "UNKNOWN_ORG", "org code not in ORG_CODES")
    r = make_row("MR-ODD-5209", "Miscellaneous supply 5209", "EA", "ZZ", "MRO-SUP", price=1.0)
    tag(r, "INVALID_ITEM_TYPE", "item type not in ITEM_TYPE_MAP")

    # --- inactive items (status and/or end date in the past)
    for item, status, end in (("EL-OLD-1201", "Inactive", dt.datetime(2020, 6, 30)),
                              ("EL-OLD-1202", "Obsolete", dt.datetime(2019, 12, 31)),
                              ("ME-OLD-2301", "Inactive", dt.datetime(2021, 3, 31)),
                              ("RM-OLD-3101", "Obsolete", dt.datetime(2018, 12, 31)),
                              ("PK-OLD-4201", "Inactive", None)):
        cls = {"EL": "ELEC-COMP", "ME": "MECH-PART", "RM": "RAW-MAT", "PK": "PACK-MAT"}[item[:2]]
        r = make_row(item, f"Legacy item {item}", "EA", "P", cls, status=status, end=end, price=0.4)
        tag(r, "INACTIVE_STATUS", f"status={status}")
        if end:
            tag(r, "INACTIVE_END_DATE", f"end date {end:%Y-%m-%d} in the past")
    r = make_row("FG-OLD-7101", "Discontinued pump model 0.5kW", "EA", "FG", "FIN-GOOD", status="Active",
                 end=dt.datetime(2022, 1, 31), price=150.0)
    tag(r, "INACTIVE_END_DATE", "status Active but end date in the past")

    # --- bad date range
    r = make_row("EL-DAT-1301", "Capacitor with bad dates", "EA", "P", "ELEC-COMP", price=0.3,
                 end=dt.datetime(2014, 1, 1))
    tag(r, "BAD_DATE_RANGE", "end date before start date")
    tag(r, "INACTIVE_END_DATE", "end date in the past")

    # --- boundary values
    r = make_row("X", "Single character item number", "EA", "P", "MECH-PART", price=1.0)
    tag(r, "BOUNDARY_ITEM_NUMBER_MIN", "1 character item number")
    long_item = "MECH-PART-BOUNDARY-" + "A" * 21
    assert len(long_item) == 40
    r = make_row(long_item, "Item number at 40 characters", "EA", "P", "MECH-PART", price=1.0)
    tag(r, "BOUNDARY_ITEM_NUMBER_MAX", "40 character item number")
    desc240 = ("Boundary description of exactly two hundred and forty characters " * 4)[:240]
    assert len(desc240) == 240
    r = make_row("BD-DSC-9001", desc240, "EA", "P", "MECH-PART", price=1.0)
    tag(r, "BOUNDARY_DESC_240", "description exactly 240 characters")
    desc241 = desc240 + "X"
    r = make_row("BD-DSC-9002", desc241, "EA", "P", "MECH-PART", price=1.0)
    tag(r, "BOUNDARY_DESC_OVER", "description 241 characters (over 240)")
    r = make_row("BD-PRC-9003", "Zero price and zero weight item", "EA", "P", "MECH-PART", price=0, weight=0,
                 wuom="KG")
    tag(r, "BOUNDARY_ZERO_VALUES", "price 0 and weight 0")
    r = make_row("BD-PRC-9004", "Maximum price and weight item", "EA", "P", "MECH-PART", price=9999999.99,
                 weight=99999.999, wuom="KG")
    tag(r, "BOUNDARY_MAX_VALUES", "price 9999999.99, weight 99999.999")
    r = make_row("BD-PRC-9005", "Negative price item", "EA", "P", "MECH-PART", price=-1.5)
    tag(r, "NEGATIVE_PRICE", "negative list price")
    r = make_row("BD-LNG-9006", "Item with long description", "EA", "P", "MECH-PART", price=1.0,
                 long_desc=("Long description text. " * 100)[:2000])
    tag(r, "BOUNDARY_LONG_DESC_2000", "long description 2000 characters")

    # --- special characters / encoding
    for item, desc, note in (("SP-CHR-9101", "Cable gland M20 \u00d8 12mm \u2013 Gr\u00fcn, \u00e9tanche", "unicode"),
                             ("SP-CHR-9102", 'Bracket "L" type, 3/4" & 1/2", <steel>', "quotes, ampersand, comma, angle brackets"),
                             ("SP-CHR-9103", "Label holder\nsecond line of text", "embedded newline")):
        r = make_row(item, desc, "EA", "P", "MECH-PART", price=2.0)
        tag(r, "SPECIAL_CHARS", note)

    # --- parent-child
    parent_idx = make_row("FG-PUMP-8000", "Pump assembly family (model)", "EA", "MDL", "FIN-GOOD", price=0,
                          org="MST", purchasing="N")
    tag(parent_idx, "PARENT_ITEM", "parent / model item")
    for item, desc in (("FG-PUMP-8000-A", "Pump assembly, 1.5kW variant"),
                       ("FG-PUMP-8000-B", "Pump assembly, 3.0kW variant")):
        r = make_row(item, desc, "EA", "FG", "FIN-GOOD", org="MST", price=250.0, parent="FG-PUMP-8000",
                     purchasing="N")
        tag(r, "CHILD_ITEM_VALID", "parent exists in extract")
    r = make_row("FG-PUMP-9999-A", "Orphan pump variant", "EA", "FG", "FIN-GOOD", org="MST", price=250.0,
                 parent="FG-PUMP-9999", purchasing="N")
    tag(r, "ORPHAN_CHILD", "parent FG-PUMP-9999 not present in extract")


# --------------------------------------------------------------------------- workbook writer
def _write_sheet(wb, name, header, rows):
    ws = wb.create_sheet(name)
    ws.append(list(header))
    for r in rows:
        ws.append(list(r))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
    ws.freeze_panes = "A2"
    for i, col in enumerate(ws.columns, start=1):
        width = max(len(str(c.value)) if c.value is not None else 0 for c in list(col)[:60])
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 50)
    return ws


def build_workbook(path: Path = OUT_PATH) -> Path:
    ROWS.clear()
    TRUTH.clear()
    GOLDEN.clear()
    _next_id[0] = 100001
    build_clean_rows()
    mark_golden()
    inject_issues()

    wb = Workbook()
    wb.remove(wb.active)

    ws = _write_sheet(wb, "SOURCE_ITEMS", SOURCE_COLUMNS, [[r[c] for c in SOURCE_COLUMNS] for r in ROWS])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, dt.datetime):
                cell.number_format = "yyyy-mm-dd"

    _write_sheet(wb, "UOM_MAP", UOM_MAP[0], UOM_MAP[1:])
    _write_sheet(wb, "ITEM_CLASS_MAP", ITEM_CLASS_MAP[0], ITEM_CLASS_MAP[1:])
    _write_sheet(wb, "STATUS_MAP", STATUS_MAP[0], STATUS_MAP[1:])
    _write_sheet(wb, "ORG_CODES", ORG_CODES[0], ORG_CODES[1:])
    _write_sheet(wb, "ITEM_TYPE_MAP", ITEM_TYPE_MAP[0], ITEM_TYPE_MAP[1:])

    truth_rows = []
    for idx, issue, notes in sorted(TRUTH, key=lambda t: (t[0], t[1])):
        r = ROWS[idx]
        truth_rows.append((idx + 2, r["INVENTORY_ITEM_ID"], r["ORGANIZATION_CODE"], r["SEGMENT1"], issue, notes))
    _write_sheet(wb, "INJECTED_ISSUES",
                 ("EXCEL_ROW", "INVENTORY_ITEM_ID", "ORGANIZATION_CODE", "SEGMENT1", "ISSUE_TYPE", "NOTES"),
                 truth_rows)

    golden_rows = []
    for idx in GOLDEN:
        r = ROWS[idx]
        golden_rows.append((
            idx + 2, r["INVENTORY_ITEM_ID"], r["ORGANIZATION_CODE"], r["SEGMENT1"],
            r["DESCRIPTION"],
            UOM[r["PRIMARY_UOM_CODE"]][3],
            CLASSES[r["ITEM_CLASS_CODE"]][2],
            STATUSES[r["INVENTORY_ITEM_STATUS_CODE"]][1],
            ORGS[r["ORGANIZATION_CODE"]][3],
            TYPES[r["ITEM_TYPE"]][2],
        ))
    _write_sheet(wb, "GOLDEN_RECORDS",
                 ("EXCEL_ROW", "INVENTORY_ITEM_ID", "ORGANIZATION_CODE", "SEGMENT1", "EXPECTED_DESCRIPTION",
                  "EXPECTED_FUSION_UOM", "EXPECTED_FUSION_ITEM_CLASS", "EXPECTED_FUSION_STATUS",
                  "EXPECTED_FUSION_ORG", "EXPECTED_FUSION_ITEM_TYPE"),
                 golden_rows)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    p = build_workbook()
    print(f"Wrote {p} with {len(ROWS)} source rows, {len(TRUTH)} injected-issue tags, {len(GOLDEN)} golden records")
