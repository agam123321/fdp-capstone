"""Linter tests: the real SKILL.md must pass; deliberately broken copies must fail the right gate (TC-S01)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
LINTER = ROOT / "engine" / "linter.py"

import linter  # noqa: E402  (engine/ is on sys.path via tests/conftest.py)
from skill_parser import parse_skill_text  # noqa: E402

BASE = SKILL_PATH.read_text(encoding="utf-8")


def lint_text(text: str, gates=None) -> linter.LintResult:
    return linter.lint_doc(parse_skill_text(text, "<test>"), gates)


def mutate(old: str, new: str, count: int = 1) -> str:
    """Replace text in the real SKILL; fail loudly if the anchor does not exist (keeps tests honest)."""
    assert old in BASE, f"mutation anchor not found: {old[:60]!r}"
    return BASE.replace(old, new, count)


def remove_block(start_marker: str, end_marker: str) -> str:
    """Remove the text from start_marker up to (not including) end_marker."""
    i = BASE.index(start_marker)
    j = BASE.index(end_marker, i + len(start_marker))
    return BASE[:i] + BASE[j:]


def assert_fails(text: str, gate: str, code: str) -> linter.LintResult:
    res = lint_text(text)
    hits = [f for f in res.errors if f.gate == gate and f.code == code]
    assert hits, f"expected {gate}/{code} error, got: {[(f.gate, f.code, f.message) for f in res.errors]}"
    assert res.gate_status(gate) == "FAIL"
    assert not res.passed()
    return res


# ----------------------------------------------------------------------------------- valid SKILL
def test_real_skill_passes_all_gates():
    res = linter.lint_file(SKILL_PATH)
    assert res.errors == [], [(f.gate, f.code, f.message) for f in res.errors]
    assert res.passed()
    assert res.gates_run == ["A", "C", "D", "E", "F", "G", "H", "T"]
    for gate in "ACDEFGH":
        assert res.gate_status(gate) == "PASS", [(f.code, f.message) for f in res.findings if f.gate == gate]


def test_real_skill_only_warns_about_open_tbd():
    res = linter.lint_file(SKILL_PATH)
    assert {f.code for f in res.warnings} == {"T-OPEN"}


def test_real_skill_has_required_sections_and_rule_ids():
    doc = parse_skill_text(BASE)
    for name in linter.REQUIRED_SECTIONS + ["TBD Register"]:
        assert doc.section(name) is not None, name
    rules = doc.data("Transform")["transform"]["rules"]
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids))
    assert {r["type"] for r in rules} == {"trim", "uppercase", "regex_replace", "lookup", "map", "default",
                                         "date", "conditional", "digits_only", "concat"}
    val = doc.data("Validate")["validate"]["rules"]
    assert {r["layer"] for r in val} == {"format", "business", "completeness", "uniqueness", "reconciliation"}
    assert {r["severity"] for r in val} == {"ERROR", "WARNING"}


def test_every_rule_in_real_skill_has_expected_result():
    doc = parse_skill_text(BASE)
    for r in doc.data("Transform")["transform"]["rules"]:
        assert r["expected"], r["id"]
        assert r["logic"], r["id"]


def test_every_tbd_reference_resolves():
    doc = parse_skill_text(BASE)
    register = {e["id"] for e in doc.data("TBD Register")["tbd_register"]}
    referenced = set(re.findall(r"TBD-\d{3}", BASE.split("\n## TBD Register\n")[0]))
    assert referenced and referenced <= register


def test_lint_is_deterministic():
    r1 = [(f.code, f.message) for f in lint_text(BASE).findings]
    r2 = [(f.code, f.message) for f in lint_text(BASE).findings]
    assert r1 == r2

# ----------------------------------------------------------------------------------- gate A
def test_gate_a_missing_section():
    text = remove_block("## Package\n", "## Traceability")
    res = assert_fails(text, "A", "A-SECTION")
    assert any("Package" in f.message for f in res.errors)


def test_gate_a_missing_transform_section_and_traceability():
    text = remove_block("## Transform\n", "## Validate")
    assert_fails(text, "A", "A-SECTION")
    text = BASE.split("## Traceability")[0] + "\n## TBD Register\n" + BASE.split("\n## TBD Register\n")[1]
    assert_fails(text, "A", "A-SECTION")


def test_gate_a_missing_front_matter():
    text = BASE[BASE.index("# Inventory Item Migration SKILL"):]
    assert_fails(text, "A", "A-FRONT")


def test_gate_a_front_matter_without_name():
    assert_fails(mutate("name: inventory-item-migration\n", ""), "A", "A-FRONT")


def test_gate_a_invalid_yaml():
    text = mutate("  name: Inventory Item\n", "  name: [Inventory Item\n")
    assert_fails(text, "A", "A-PARSE")


def test_gate_a_unclosed_fence():
    assert_fails(BASE + "\n```yaml\nfoo: bar\n", "A", "A-PARSE")


def test_gate_a_wrong_top_level_key():
    assert_fails(mutate("```yaml\nobject:\n", "```yaml\nobjekt:\n"), "A", "A-SCHEMA")


def test_gate_a_object_without_scope():
    text = re.sub(r"  scope: >-\n(?:    .*\n)+", "", BASE, count=1)
    assert text != BASE
    assert_fails(text, "A", "A-OBJECT")


def test_gate_a_business_key_not_in_source_columns():
    assert_fails(mutate("business_key: [ORGANIZATION_CODE, SEGMENT1]", "business_key: [ORGANIZATION_CODE, NOPE]"),
                 "A", "A-OBJECT")


def test_gate_a_duplicate_requirement_id():
    assert_fails(mutate("{id: REQ-002,", "{id: REQ-001,"), "A", "A-DUP")


# ----------------------------------------------------------------------------------- gate C
def test_gate_c_required_tab_not_mapped():
    lines = [l for l in BASE.splitlines() if "tab: EgpSystemItemsInterface, target:" not in l]
    res = assert_fails("\n".join(lines), "C", "C-REPRESENTED")
    assert any("no mapping rows" in f.message for f in res.errors)


def test_gate_c_required_tab_missing_from_package():
    lines = [l for l in BASE.splitlines() if "{tab: EgpSystemItemsInterface, file:" not in l]
    res = assert_fails("\n".join(lines), "C", "C-REPRESENTED")
    assert any("package.files" in f.message for f in res.errors)


def test_gate_c_tab_without_columns():
    text = remove_block("      columns:\n        - {name: TRANSACTION_TYPE, required: true, type: string, tbd: TBD-007}\n        - {name: BATCH_ID, required: true, type: string, tbd: TBD-007}\n        - {name: ORGANIZATION_CODE, required: true, type: string, tbd: TBD-003}",
                        "    - id: TAB-2")
    assert_fails(text, "C", "C-COLUMNS")


def test_gate_c_unknown_column_type_and_bad_key_column():
    assert_fails(mutate("type: flag, tbd: TBD-010}", "type: boolean, tbd: TBD-010}"), "C", "C-COLUMNS")
    assert_fails(mutate("key_columns: [ORGANIZATION_CODE, ITEM_NUMBER]\n      columns", "key_columns: [ORGANIZATION_CODE, NOPE]\n      columns"),
                 "C", "C-KEY")


def test_gate_c_file_name_mismatch():
    assert_fails(mutate("{tab: EgpItemCategoriesInterface, file: EgpItemCategoriesInterface.csv, required: false",
                        "{tab: EgpItemCategoriesInterface, file: Other.csv, required: false"), "C", "C-FILE")


def test_gate_c_no_required_tab():
    text = mutate("      required: true\n      required_tbd: TBD-004\n      in_scope: true\n      tbd: TBD-001",
                  "      required: false\n      required_tbd: TBD-004\n      in_scope: true\n      tbd: TBD-001")
    assert_fails(text, "C", "C-TABS")


# ----------------------------------------------------------------------------------- gate D
def test_gate_d_unmapped_required_field():
    lines = [l for l in BASE.splitlines() if not l.startswith("  - {id: M-007,")]
    res = assert_fails("\n".join(lines), "D", "D-REQUIRED-UNMAPPED")
    assert any("PRIMARY_UOM_NAME" in f.message for f in res.errors)


def test_gate_d_unknown_source_column():
    assert_fails(mutate("target: ITEM_NUMBER, source: SEGMENT1,", "target: ITEM_NUMBER, source: SEGMENT9,"),
                 "D", "D-SOURCE-COL")


def test_gate_d_unknown_rule_reference():
    assert_fails(mutate("target: ITEM_NUMBER, source: SEGMENT1, rules: [TR-001, TR-002]",
                        "target: ITEM_NUMBER, source: SEGMENT1, rules: [TR-001, TR-099]"), "D", "D-RULE-REF")


def test_gate_d_target_not_a_tab_column():
    assert_fails(mutate("target: ITEM_NUMBER, source: SEGMENT1,", "target: ITEM_NO, source: SEGMENT1,"),
                 "D", "D-TARGET")


def test_gate_d_source_and_constant_both_or_neither():
    assert_fails(mutate('target: TRANSACTION_TYPE, constant: "CREATE", notes: "Load as new items.',
                        'target: TRANSACTION_TYPE, source: SEGMENT1, constant: "CREATE", notes: "Load as new items.'),
                 "D", "D-SOURCE")
    assert_fails(mutate('target: TRANSACTION_TYPE, constant: "CREATE", notes: "Load as new items.',
                        'target: TRANSACTION_TYPE, notes: "Load as new items.'), "D", "D-SOURCE")


def test_gate_d_duplicate_target_and_undefined_parameter():
    assert_fails(mutate("{id: M-022, tab: EgpSystemItemsInterface, target: SOURCE_SYSTEM_CODE",
                        "{id: M-022, tab: EgpSystemItemsInterface, target: SOURCE_SYSTEM_REFERENCE"),
                 "D", "D-DUP-TARGET")
    assert_fails(mutate('constant: "${BATCH_ID}", notes: "Runtime parameter BATCH_ID."',
                        'constant: "${NOPE}", notes: "Runtime parameter BATCH_ID."'), "D", "D-PARAM")


def test_gate_d_multi_source_without_rule():
    assert_fails(mutate("source: [ORGANIZATION_CODE, INVENTORY_ITEM_ID], rules: [TR-014]",
                        "source: [ORGANIZATION_CODE, INVENTORY_ITEM_ID]"), "D", "D-DERIVED")


def test_gate_d_conditional_order():
    # Move M-006 (reads target DESCRIPTION) before M-005 (which computes DESCRIPTION).
    lines = BASE.splitlines()
    i5 = next(i for i, l in enumerate(lines) if l.startswith("  - {id: M-005,"))
    i6 = next(i for i, l in enumerate(lines) if l.startswith("  - {id: M-006,"))
    lines[i5], lines[i6] = lines[i6], lines[i5]
    assert_fails("\n".join(lines), "D", "D-ORDER")


def test_gate_d_unused_source_is_warning_only():
    res = lint_text(mutate("    - {field: LAST_UPDATE_DATE, reason: \"Audit column. Fusion sets its own update date.\"}\n", ""))
    assert any(f.code == "D-SOURCE-UNUSED" and f.severity == "WARNING" for f in res.findings)
    assert res.gate_status("D") == "WARN"


# ----------------------------------------------------------------------------------- gate E
def test_gate_e_rule_without_id():
    assert_fails(mutate("    - id: TR-004\n      type: lookup", "    - type: lookup"), "E", "E-ID")


def test_gate_e_duplicate_rule_id():
    assert_fails(mutate("    - id: TR-004\n", "    - id: TR-003\n"), "E", "E-DUP")


def test_gate_e_rule_without_expected():
    text = re.sub(r"(    - id: TR-002\n(?:      .*\n)*?)      expected:\n(?:        .*\n)+", r"\1", BASE, count=1)
    assert text != BASE
    assert_fails(text, "E", "E-EXPECTED")


def test_gate_e_rule_without_logic():
    text = re.sub(r"(    - id: TR-002\n      type: uppercase\n      params: \{\}\n)      logic: .*\n", r"\1", BASE, count=1)
    assert text != BASE
    assert_fails(text, "E", "E-LOGIC")


def test_gate_e_unknown_rule_type():
    assert_fails(mutate("    - id: TR-002\n      type: uppercase", "    - id: TR-002\n      type: shout"),
                 "E", "E-TYPE")


def test_gate_e_bad_params():
    assert_fails(mutate("params: {lookup: LK-UOM, on_unknown: blank}", "params: {lookup: LK-NOPE, on_unknown: blank}"),
                 "E", "E-PARAMS")
    assert_fails(mutate("params: {pattern: '\\s+', replacement: \" \", flags: \"\"}",
                        "params: {pattern: '(', replacement: \" \", flags: \"\"}"), "E", "E-PARAMS")
    assert_fails(mutate("params: {value: \"N\", when: blank}", "params: {when: blank}"), "E", "E-PARAMS")


def test_gate_e_expected_entry_without_output():
    assert_fails(mutate('- {input: "EA", output: "Ea"}', '- {input: "EA"}'), "E", "E-EXPECTED")


def test_gate_e_unused_rule_is_warning_only():
    text = mutate("rules: [TR-001, TR-003, TR-012]", "rules: [TR-001, TR-003]")
    res = lint_text(text)
    assert any(f.code == "E-UNUSED" and f.severity == "WARNING" for f in res.findings)


# ----------------------------------------------------------------------------------- gate F
def test_gate_f_rule_without_id():
    assert_fails(mutate("    - id: VAL-F-001\n      layer: format", "    - layer: format"), "F", "F-ID")


def test_gate_f_duplicate_rule_id():
    assert_fails(mutate("    - id: VAL-F-002\n", "    - id: VAL-F-001\n"), "F", "F-DUP")


def test_gate_f_bad_severity():
    assert_fails(mutate("    - id: VAL-F-001\n      layer: format\n      severity: ERROR",
                        "    - id: VAL-F-001\n      layer: format\n      severity: FATAL"), "F", "F-SEVERITY")


def test_gate_f_missing_severity():
    assert_fails(mutate("    - id: VAL-F-001\n      layer: format\n      severity: ERROR\n",
                        "    - id: VAL-F-001\n      layer: format\n"), "F", "F-SEVERITY")


def test_gate_f_id_letter_must_match_layer():
    assert_fails(mutate("    - id: VAL-F-001\n      layer: format", "    - id: VAL-F-001\n      layer: business"),
                 "F", "F-LAYER")


@pytest.mark.parametrize("letter,layer", [("F", "format"), ("B", "business"), ("C", "completeness"),
                                          ("U", "uniqueness"), ("R", "reconciliation")])
def test_gate_f_layer_without_rules(letter, layer):
    lines = BASE.splitlines()
    out, skip = [], False
    for line in lines:
        if line.startswith("    - id: VAL-"):
            skip = line.startswith(f"    - id: VAL-{letter}-")
        elif line.startswith("```") or line.startswith("## "):
            skip = False
        if not skip:
            out.append(line)
    res = lint_text("\n".join(out))
    assert any(f.code == "F-LAYER-COVERAGE" and layer in f.message for f in res.errors), \
        [(f.code, f.message) for f in res.errors]


def test_gate_f_missing_logic_and_unknown_check():
    assert_fails(mutate('      logic: "ITEM_NUMBER length must not exceed 40 characters."\n', ""), "F", "F-LOGIC")
    assert_fails(mutate("check: {type: max_length, field: ITEM_NUMBER, max: 40}\n      logic: \"ITEM_NUMBER length must",
                        "check: {type: telepathy, field: ITEM_NUMBER}\n      logic: \"ITEM_NUMBER length must"),
                 "F", "F-CHECK")


def test_gate_f_field_not_in_tab_and_bad_lookup():
    assert_fails(mutate("check: {type: numeric, field: UNIT_WEIGHT}", "check: {type: numeric, field: UNIT_WEIGTH}"),
                 "F", "F-FIELD")
    assert_fails(mutate("lookup: LK-ORG, allow_blank: true}\n      logic: \"ORGANIZATION_CODE is a Fusion",
                        "lookup: LK-NOPE, allow_blank: true}\n      logic: \"ORGANIZATION_CODE is a Fusion"),
                 "F", "F-CHECK")


def test_gate_f_required_column_without_required_check():
    lines = [l for l in BASE.splitlines() if "check: {type: required, fields: [DESCRIPTION]}" not in l]
    res = assert_fails("\n".join(lines), "F", "F-CHECK")

def test_gate_f_unknown_detects_issue_type():
    assert_fails(mutate("detects: [NEGATIVE_PRICE, BOUNDARY_ZERO_VALUES, BOUNDARY_MAX_VALUES]",
                        "detects: [NEGATIVE_PRICE, MADE_UP_ISSUE, BOUNDARY_MAX_VALUES]"), "F", "F-DETECTS")


def test_gate_f_undetected_injected_issue_is_warning():
    res = lint_text(mutate("detects: [CHILD_ITEM_VALID, ORPHAN_CHILD]", "detects: [CHILD_ITEM_VALID]"))
    assert any(f.code == "F-ISSUE-COVERAGE" and "ORPHAN_CHILD" in f.message for f in res.warnings)


# ----------------------------------------------------------------------------------- gate G
def test_gate_g_requirement_not_traced():
    lines = [l for l in BASE.splitlines() if not l.startswith("| REQ-016 |")]
    assert_fails("\n".join(lines), "G", "G-REQ")


def test_gate_g_requirement_without_test_case():
    assert_fails(mutate("| REQ-012 | VAL-B-010 | TC-T08, TC-V06 |", "| REQ-012 | VAL-B-010 |  |"), "G", "G-TESTS")


def test_gate_g_requirement_without_rule():
    assert_fails(mutate("| REQ-012 | VAL-B-010 | TC-T08, TC-V06 |", "| REQ-012 |  | TC-T08, TC-V06 |"), "G", "G-RULES")


def test_gate_g_unknown_rule_and_test_references():
    assert_fails(mutate("| REQ-012 | VAL-B-010 |", "| REQ-012 | VAL-B-099 |"), "G", "G-RULE-REF")
    assert_fails(mutate("| REQ-012 | VAL-B-010 | TC-T08, TC-V06 |", "| REQ-012 | VAL-B-010 | TC-T08, TC-V99 |"),
                 "G", "G-TEST-REF")


def test_gate_g_rule_not_traced():
    text = mutate("| REQ-012 | VAL-B-010 | TC-T08, TC-V06 |", "| REQ-012 | TR-001 | TC-T08, TC-V06 |")
    res = lint_text(text)
    assert any(f.code == "G-RULE-UNTRACED" and "VAL-B-010" in f.message for f in res.errors)

def test_gate_g_missing_test_matrix_category():
    lines = [l for l in BASE.splitlines() if not l.startswith("| TC-T08 |") and not l.startswith("| TC-V06 |")]
    text = "\n".join(lines).replace(", TC-T08", "").replace("TC-T08, ", "").replace(", TC-V06", "").replace("TC-V06, ", "")
    text = text.replace("| TC-T08 |", "").replace("| TC-V06 |", "")
    res = lint_text(text)
    assert any(f.code == "G-TEST-COVERAGE" and "parent_child" in f.message for f in res.errors), \
        [(f.code, f.message) for f in res.errors]


def test_gate_g_bad_test_stage():
    assert_fails(mutate("| TC-T01 | normal | transformation |", "| TC-T01 | normal | wizardry |"), "G", "G-TEST-STAGE")


# ----------------------------------------------------------------------------------- gate H
def test_gate_h_missing_zip_naming():
    assert_fails(mutate('    name_pattern: "InventoryItemImport_{RUN_ID}.zip"\n', ""), "H", "H-ZIP")


def test_gate_h_zip_pattern_with_unknown_placeholder_or_extension():
    assert_fails(mutate("InventoryItemImport_{RUN_ID}.zip", "InventoryItemImport_{NOPE}.zip"), "H", "H-ZIP")
    assert_fails(mutate("InventoryItemImport_{RUN_ID}.zip", "InventoryItemImport_{RUN_ID}.tar"), "H", "H-ZIP")


def test_gate_h_missing_manifest():
    lines = [l for l in BASE.splitlines() if not l.startswith("    file: manifest.xml")]
    assert_fails("\n".join(lines), "H", "H-MANIFEST")


def test_gate_h_manifest_without_row_count():
    assert_fails(mutate("file_entry_attributes: [name, tab, row_count, sha256]", "file_entry_attributes: [name, tab, sha256]"),
                 "H", "H-MANIFEST")


def test_gate_h_csv_conventions_missing_or_not_utf8():
    assert_fails(mutate("    encoding: utf-8\n    delimiter", "    delimiter"), "H", "H-CSV")
    assert_fails(mutate("    encoding: utf-8\n    delimiter", "    encoding: latin-1\n    delimiter"), "H", "H-CSV")
    assert_fails(mutate("    header_row_in_package: false\n", ""), "H", "H-CSV")


def test_gate_h_package_file_not_csv_and_required_flag():
    assert_fails(mutate("file: EgpItemCategoriesInterface.csv, required: false", "file: EgpItemCategoriesInterface.xlsx, required: false"),
                 "H", "H-FILES")
    assert_fails(mutate("{tab: EgpSystemItemsInterface, file: EgpSystemItemsInterface.csv, required: true",
                        "{tab: EgpSystemItemsInterface, file: EgpSystemItemsInterface.csv, required: false"),
                 "H", "H-FILES")


def test_gate_h_missing_signoff_or_error_precondition():
    lines = [l for l in BASE.splitlines() if not l.startswith("    - {id: PKG-008")]
    text = "\n".join(lines).replace(", PKG-008", "")
    assert_fails(text, "H", "H-PRECONDITION")


def test_gate_h_no_integrity_checks():
    text = remove_block("  checks:\n    - {id: PKG-001", "  optional_upload:")
    assert_fails(text, "H", "H-CHECK")


# ----------------------------------------------------------------------------------- gate T
def test_gate_t_column_not_marked_tbd():
    assert_fails(mutate("{name: DESCRIPTION, required: true, type: string, max_length: 240, tbd: TBD-005}",
                        "{name: DESCRIPTION, required: true, type: string, max_length: 240}"), "T", "T-UNMARKED")


def test_gate_t_unknown_tbd_reference():
    assert_fails(mutate("tbd: TBD-019}", "tbd: TBD-077}"), "T", "T-REF")


def test_gate_t_final_status_with_open_tbd():
    assert_fails(mutate("status: draft", "status: final"), "T", "T-FINAL")


def test_gate_t_missing_register():
    assert_fails(BASE.split("\n## TBD Register\n")[0], "T", "T-REGISTER")


# ----------------------------------------------------------------------------------- parser and API
def test_parser_ignores_headings_inside_code_fences():
    doc = parse_skill_text("---\nname: x\n---\n## Object\n```yaml\n# not a heading\nobject: {name: a}\n```\n```text\n## Fake\n```\n")
    assert list(doc.sections) == ["Object"]
    assert doc.data("Object") == {"object": {"name": "a"}}


def test_parser_reads_pipe_tables():
    doc = parse_skill_text("## Traceability\n\n| A | B |\n|---|---|\n| 1 | 2 |\n| 3 |  |\n")
    t = doc.section("Traceability").tables[0]
    assert t.header == ["A", "B"]
    assert t.rows == [{"A": "1", "B": "2"}, {"A": "3", "B": ""}]


def test_gate_selection_runs_only_requested_gates():
    res = lint_text(BASE, gates=["A", "H"])
    assert res.gates_run == ["A", "H"]
    assert {f.gate for f in res.findings} <= {"A", "H"}


def test_empty_file_fails_without_crashing():
    res = lint_text("")
    assert not res.passed()
    assert "A-FRONT" in res.codes() and "A-SECTION" in res.codes()


# ----------------------------------------------------------------------------------- CLI
def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(LINTER), *args], capture_output=True, text=True, encoding="utf-8")


def test_cli_exit_zero_on_valid_skill():
    p = run_cli(str(SKILL_PATH))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Result: PASS" in p.stdout


def test_cli_default_path_is_inventory_skill():
    p = run_cli()
    assert p.returncode == 0, p.stdout + p.stderr


def test_cli_exit_nonzero_on_broken_skill(tmp_path):
    broken = tmp_path / "SKILL.md"
    broken.write_text(remove_block("## Package\n", "## Traceability"), encoding="utf-8")
    p = run_cli(str(broken))
    assert p.returncode == 1, p.stdout + p.stderr
    assert "Result: FAIL" in p.stdout
    assert "A-SECTION" in p.stdout


def test_cli_strict_fails_on_warnings():
    assert run_cli(str(SKILL_PATH), "--strict").returncode == 1


def test_cli_json_output(tmp_path):
    p = run_cli(str(SKILL_PATH), "--json", "--gates", "A,C")
    assert p.returncode == 0
    data = json.loads(p.stdout)
    assert data["gates"] == {"A": "PASS", "C": "PASS"}
    assert data["errors"] == 0


def test_cli_missing_file_and_bad_gate(tmp_path):
    assert run_cli(str(tmp_path / "nope.md")).returncode == 2
    assert run_cli(str(SKILL_PATH), "--gates", "Z").returncode == 2
