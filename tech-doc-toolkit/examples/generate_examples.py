"""Generate the two sample .xlsx requirement inputs (RICE user stories and NFR sheet).

Run from tech-doc-toolkit/:  python examples/generate_examples.py

Content is derived from the Inventory Item migration project and the capstone decks.
Anything not found in those sources is marked TBD. The 'Facts' and 'Open Items' sheets
follow the ingest conventions (see scripts/docgen.py).
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent

HEADER_FILL = PatternFill("solid", fgColor="DDE6F3")


def add_sheet(wb: Workbook, title: str, header: list[str], rows: list[list[str]], first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(header)
    for row in rows:
        ws.append(row)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
    for idx, col in enumerate(header, start=1):
        width = max([len(str(col))] + [len(str(r[idx - 1])) for r in rows])
        ws.column_dimensions[get_column_letter(idx)].width = min(width + 2, 70)
    ws.freeze_panes = "A2"
    return ws


def build_rice_stories(path: Path) -> None:
    wb = Workbook()
    add_sheet(
        wb,
        "Requirements",
        ["ID", "RICE Type", "Title", "User Story", "Acceptance Criteria", "Priority", "Migration Ref", "Notes"],
        [
            ["US-001", "Conversion", "Extract item master",
             "As a data migration lead, I want the EBS item master extracted to a source file so that quality issues are profiled before load.",
             "Source file holds the 24 MTL_SYSTEM_ITEMS_B columns; a source quality profile is produced.",
             "Must", "Stage 1", "Volume stated in the BRD: 45,000+ SKUs."],
            ["US-002", "Conversion", "Normalize item identity",
             "As a data steward, I want item numbers trimmed and upper-cased so that duplicates are found reliably.",
             "Business key is organization + item number; length 1 to 40.",
             "Must", "REQ-001", ""],
            ["US-003", "Conversion", "Convert reference codes",
             "As a Fusion functional consultant, I want UOM, item class, status, organization and item type converted to Fusion values so that the import accepts them.",
             "Unknown, blank or retired codes are not loaded and are reported.",
             "Must", "REQ-003 to REQ-007", "Fusion-side values are placeholders: TBD."],
            ["US-004", "Conversion", "Handle inactive items",
             "As a business owner, I want inactive items handled according to the agreed policy so that the Fusion item master holds only the intended items.",
             "Policy applied by rule; excluded rows are counted in the reconciliation.",
             "Must", "REQ-005", "Policy differs between sources: see conflicts."],
            ["US-005", "Conversion", "Reject duplicates",
             "As a data steward, I want exact duplicates excluded and key duplicates rejected so that no ambiguous item is loaded.",
             "Same item in different organizations stays valid.",
             "Must", "REQ-011", ""],
            ["US-006", "Conversion", "Validate parent-child items",
             "As a Fusion functional consultant, I want each child item to reference an existing parent in the same organization so that the item structure loads.",
             "Orphan children are rejected with the failing rule.",
             "Should", "REQ-012", "Parent-before-child load order: TBD."],
            ["US-007", "Conversion", "Reconcile row counts",
             "As an auditor, I want source rows reconciled to accepted, rejected and excluded rows so that the load is auditable.",
             "Source = accepted + rejected + excluded for every run.",
             "Must", "REQ-014", ""],
            ["US-008", "Conversion", "Package for FBDI after sign-off",
             "As a business owner, I want the FBDI package built only after validation and my sign-off so that unapproved data is never loaded.",
             "No ZIP while an ERROR is unresolved or sign-off is missing.",
             "Must", "REQ-015", "Sign-off owner: TBD."],
            ["US-009", "Conversion", "Assign item categories",
             "As a product data manager, I want every item assigned one category so that items can be reported by category.",
             "Category set follows the item class unless the business decides otherwise.",
             "Should", "REQ-016", "Category structure is an open question."],
        ],
        first=True,
    )
    add_sheet(
        wb,
        "Facts",
        ["Key", "Value", "Note"],
        [
            ["rice_object_type", "Conversion", "Inventory Item migration"],
            ["inventory_item_volume", "65,000+", "Looks like the programme total (all objects), not the item count: to be confirmed"],
            ["go_live_deadline", "Q2 2027", ""],
            ["first_pass_success_target_pct", "90", ""],
            ["rollback_approach", "TBD", "No rollback plan stated"],
        ],
    )
    add_sheet(
        wb,
        "Open Items",
        ["Type", "Text"],
        [
            ["OPEN QUESTION", "What is the priority order of the 15 sites for the item load?"],
            ["GAP", "Acceptance criteria for the category assignment are not agreed (US-009)."],
            ["GAP", "Business owner for sign-off is not named (US-008)."],
        ],
    )
    wb.save(path)


def build_nfr(path: Path) -> None:
    wb = Workbook()
    add_sheet(
        wb,
        "NFR",
        ["ID", "Category", "Requirement", "Target", "Measure", "Notes"],
        [
            ["NFR-001", "Data quality", "Migrated items meet the data quality target.", "95%+", "Validated records / transformed records", "Capstone target."],
            ["NFR-002", "Completeness", "Required fields are filled in the validated set.", "99%", "Filled required cells / required cells", ""],
            ["NFR-003", "First-pass success", "Items load into Fusion on the first attempt.", "90%", "Records loaded without error / records loaded", "Today about 40% of records fail on first load."],
            ["NFR-004", "Auditability", "Every run reconciles source rows to accepted, rejected and excluded rows.", "100% of runs", "Reconciliation status BALANCED", ""],
            ["NFR-005", "Traceability", "Rule IDs trace from the specification to the log and the output.", "100% of rules", "Rule ID present in the execution log", ""],
            ["NFR-006", "Efficiency", "Migration effort is reduced compared with the manual approach.", "60% time reduction", "Hours per module versus manual baseline (200+ hours today)", ""],
            ["NFR-007", "Performance", "Production volume of 45,000+ items is processed within the cutover window.", "TBD", "TBD", "Throughput target not defined."],
            ["NFR-008", "Availability", "Cutover downtime for the item load.", "TBD", "Hours of downtime", "As-is cutover downtime is 72 hours; target not defined."],
            ["NFR-009", "Security", "Only authorised roles can sign off validation and package the load.", "TBD", "TBD", "Roles not defined."],
            ["NFR-010", "Encoding", "Files are UTF-8 so special characters are kept.", "UTF-8", "Encoding check in the package integrity step", ""],
        ],
        first=True,
    )
    add_sheet(
        wb,
        "Facts",
        ["Key", "Value", "Note"],
        [
            ["data_quality_target_pct", "95", "NFR-001"],
            ["completeness_target_pct", "99", "NFR-002"],
            ["first_pass_success_target_pct", "90", "NFR-003"],
            ["description_max_length", "240", "Sample limit used by the migration engine"],
            ["cutover_downtime_target_hours", "TBD", "NFR-008"],
        ],
    )
    add_sheet(
        wb,
        "Open Items",
        ["Type", "Text"],
        [
            ["GAP", "No throughput or batch window target is defined for the 45,000+ item load (NFR-007)."],
            ["OPEN QUESTION", "Which roles may run the package step in production?"],
        ],
    )
    wb.save(path)


def main() -> int:
    build_rice_stories(HERE / "user_stories_rice_requirements.xlsx")
    build_nfr(HERE / "nfr_sheet.xlsx")
    print("Wrote user_stories_rice_requirements.xlsx and nfr_sheet.xlsx in", HERE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
