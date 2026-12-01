"""Sub-Task 10: `docgen.py validate`. The real spec must pass; each check must fire on a deliberately broken copy."""
import copy
from pathlib import Path

import pytest
import yaml

import docgen

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "output" / "requirements_bundle.md"
SPEC = ROOT / "output" / "spec.yaml"
REPORT = ROOT / "output" / "validation_report.md"


@pytest.fixture(scope="module")
def toc():
    return docgen.load_toc()


@pytest.fixture(scope="module")
def info():
    return docgen.parse_bundle(BUNDLE)


@pytest.fixture(scope="module")
def bundle_text():
    return BUNDLE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def base_spec():
    return yaml.safe_load(SPEC.read_text(encoding="utf-8"))


@pytest.fixture
def spec(base_spec):
    return copy.deepcopy(base_spec)


@pytest.fixture
def run(toc, info, bundle_text):
    def _run(s, strict=False):
        return docgen.validate_spec(s, toc, info, bundle_text, SPEC, BUNDLE, strict=strict)
    return _run


def codes(report, severity=None):
    return {f.code for f in report.findings if severity is None or f.severity == severity}


def messages(report, code):
    return [f.message for f in report.findings if f.code == code]


def blocks_of(spec, kind):
    return [(k, b) for k, s in spec["sections"].items() for b in s["content"] if b["type"] == kind]


def strip_text(node, needle):
    """Remove `needle` from every string in a nested structure (diagram sources included)."""
    if isinstance(node, str):
        return node.replace(needle, "")
    if isinstance(node, list):
        return [strip_text(v, needle) for v in node]
    if isinstance(node, dict):
        return {k: strip_text(v, needle) for k, v in node.items()}
    return node


def diagram(spec, ident):
    return next(b for _, b in blocks_of(spec, "diagram") if b["id"] == ident)


def table(spec, ident):
    return next(b for _, b in blocks_of(spec, "table") if b["id"] == ident)


# =====================================================================================
# The authored spec
# =====================================================================================

class TestAuthoredSpec:
    def test_real_spec_passes_strict_with_no_errors_or_warnings(self, spec, run):
        report = run(spec, strict=True)
        assert [str(f) for f in report.errors + report.warnings] == []
        assert report.status == "PASS" and report.exit_code == 0

    def test_reporting_layer_shows_open_items_as_information(self, spec, run):
        report = run(spec)
        assert codes(report, "INFO") == {"RP-01", "RP-02", "RP-03"}
        s = report.stats
        assert (s["tbd_open"], s["tbd_total"]) == (40, 40)
        assert (s["conflicts_unresolved"], s["conflicts_total"]) == (4, 4)
        assert s["signoff_status"] == "PENDING"

    def test_every_requirement_id_is_traced_and_in_body(self, spec, run):
        s = run(spec).stats
        assert s["requirements_total"] == s["requirements_traced"] == s["requirements_in_body"] == 30
        assert {k: v["bundle"] for k, v in s["coverage_by_source"].items()} == {"S1": 11, "S2": 9, "S3": 10}

    def test_every_check_has_a_layer_and_description(self):
        assert {layer for layer, _ in docgen.CHECKS.values()} == set(docgen.LAYERS)
        assert len(docgen.CHECKS) == 35

    def test_diagrams_are_within_node_limit(self, spec):
        for _, b in blocks_of(spec, "diagram"):
            assert 0 < docgen.count_diagram_nodes(b["format"], b["source"]) <= docgen.DIAGRAM_NODE_LIMIT, b["id"]

    def test_signoff_gate_is_information_not_error(self, spec, run):
        report = run(spec)
        gate = [f for f in report.findings if f.code == "RP-03"]
        assert len(gate) == 1 and gate[0].severity == "INFO" and "PENDING" in gate[0].message


# =====================================================================================
# Layer 1: structure
# =====================================================================================

class TestStructure:
    def test_missing_and_unknown_top_level_key(self, spec, run):
        del spec["glossary"]
        spec["extra"] = 1
        found = messages(run(spec), "ST-01")
        assert any("missing top-level key 'glossary'" in m for m in found)
        assert any("unknown top-level key 'extra'" in m for m in found)

    def test_wrong_document_type_and_version(self, spec, run):
        spec["document_type"] = "TDD"
        spec["spec_version"] = 2
        assert len(messages(run(spec), "ST-02")) >= 2

    def test_toc_template_mismatch_is_a_warning(self, spec, run):
        spec["toc"]["template"] = "other.yaml"
        report = run(spec)
        assert "ST-02" in codes(report, "WARNING") and report.exit_code == 0
        assert run(spec, strict=True).exit_code == 1

    def test_section_missing_from_spec(self, spec, run):
        del spec["sections"]["scope"]
        assert any("scope" == f.section for f in run(spec).findings if f.code == "ST-03" and f.severity == "ERROR")

    def test_unmatched_section_key(self, spec, run):
        spec["sections"]["additional_information"] = {"content": []}
        assert any("not in the TOC" in m for m in messages(run(spec), "ST-03"))

    def test_sections_out_of_order_warns(self, spec, run):
        items = list(spec["sections"].items())
        spec["sections"] = dict(items[1:2] + items[:1] + items[2:])
        assert any("TOC order" in m for m in messages(run(spec), "ST-03"))

    def test_unknown_block_type(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "chart"})
        assert any("unknown block type 'chart'" in m for m in messages(run(spec), "ST-04"))

    def test_empty_paragraph_and_bad_note_kind(self, spec, run):
        spec["sections"]["scope"]["content"] += [{"type": "paragraph", "text": " "},
                                                 {"type": "note", "kind": "tip", "text": "x [S1]"}]
        found = messages(run(spec), "ST-04")
        assert any("paragraph needs" in m for m in found) and any("note 'kind'" in m for m in found)

    def test_duplicate_and_malformed_ids(self, spec, run):
        spec["sections"]["functional_requirements"]["content"][0]["items"][1]["id"] = "FR-001"
        spec["sections"]["business_rules"]["content"][0]["items"][0]["id"] = "BR-1"
        found = messages(run(spec), "ST-05")
        assert any("FR-001 is used 2 times" in m for m in found)
        assert any("'BR-1' does not match" in m for m in found)

    def test_registry_entry_missing_field(self, spec, run):
        del spec["tbd_register"][0]["owner"]
        assert any("missing 'owner'" in m for m in messages(run(spec), "ST-06"))

    def test_metadata_checks(self, spec, run):
        spec["metadata"]["status"] = "final"
        spec["metadata"]["date"] = "tomorrow"
        spec["metadata"]["version"] = "9.9"
        found = messages(run(spec), "ST-07")
        assert len(found) == 3

    def test_approved_status_requires_signoff(self, spec, run):
        spec["metadata"]["status"] = "approved"
        assert any("requires signoff.status SIGNED_OFF" in m for m in messages(run(spec), "ST-07"))

    def test_signed_off_requires_named_approver(self, spec, run):
        spec["metadata"]["signoff"]["status"] = "SIGNED_OFF"
        assert len([m for m in messages(run(spec), "ST-07") if "SIGNED_OFF requires" in m]) == 2
        spec["metadata"]["signoff"].update(approver="A. Person", date="2027-01-31")
        assert not [m for m in messages(run(spec), "ST-07") if "SIGNED_OFF requires" in m]


# =====================================================================================
# Layer 2: completeness
# =====================================================================================

class TestCompleteness:
    def test_required_section_without_content(self, spec, run):
        spec["sections"]["scope"]["content"] = []
        assert any("no content" in m for m in messages(run(spec), "CM-01"))

    def test_note_alone_does_not_fill_a_required_section(self, spec, run):
        spec["sections"]["scope"]["content"] = [{"type": "note", "kind": "note", "text": "x [S1]"}]
        assert any("no content" in m for m in messages(run(spec), "CM-01"))

    def test_required_section_cannot_be_not_applicable(self, spec, run):
        spec["sections"]["scope"]["not_applicable"] = "n"
        assert any("cannot be marked not_applicable" in m for m in messages(run(spec), "CM-01"))

    def test_empty_optional_section_needs_reason(self, run, toc, spec):
        optional = next(e["key"] for e in toc.flat() if not e["required"])
        spec["sections"][optional] = {"content": []}
        assert any(f.section == optional and f.severity == "WARNING" for f in run(spec).findings if f.code == "CM-02")
        spec["sections"][optional] = {"not_applicable": "No such topic in the sources.", "content": []}
        assert not [f for f in run(spec).findings if f.code == "CM-02" and f.section == optional]

    def test_registry_section_needs_registry_block(self, spec, run):
        spec["sections"]["glossary"]["content"] = [{"type": "paragraph", "text": "See elsewhere [S1]."}]
        assert any("'glossary' registry" in m for m in messages(run(spec), "CM-03"))

    def test_requirement_section_needs_requirements_block(self, spec, run):
        spec["sections"]["functional_requirements"]["content"] = [{"type": "paragraph", "text": "Text [S1]."}]
        assert any("'requirements' block" in m for m in messages(run(spec), "CM-04"))

    def test_item_prefix_must_match_section(self, spec, run):
        spec["sections"]["non_functional_requirements"]["content"][0]["items"][0]["id"] = "FR-099"
        assert any("use the NF- prefix" in m for m in messages(run(spec), "CM-04"))

    def test_table_style_section_columns(self, spec, run):
        table(spec, "T-14")["columns"] = ["Rule ID", "Layer", "Level", "Logic", "Source"]
        assert any("differ from the schema" in m for m in messages(run(spec), "CM-04"))

    def test_empty_metadata_field_and_empty_registers(self, spec, run):
        spec["metadata"]["programme"] = ""
        spec["revision_history"] = []
        found = messages(run(spec), "CM-05")
        assert any("metadata.programme" in m for m in found) and any("revision history" in m for m in found)


# =====================================================================================
# Layer 3: diagrams
# =====================================================================================

class TestDiagrams:
    def test_missing_recommended_diagram_warns(self, spec, run):
        spec["sections"]["future_state"]["content"] = [b for b in spec["sections"]["future_state"]["content"] if b["type"] != "diagram"]
        report = run(spec)
        assert any("DG-01" in m for m in messages(report, "DI-01"))
        assert any(f.severity == "WARNING" for f in report.findings if f.code == "DI-01")

    def test_empty_source_counts_as_missing(self, spec, run):
        diagram(spec, "DG-03")["source"] = ""
        assert any("DG-03 has an empty source" in m for m in messages(run(spec), "DI-01"))

    def test_wrong_diagram_type_for_recommendation(self, spec, run):
        diagram(spec, "DG-02")["diagram_type"] = "swimlane"
        assert any("recommended 'process_flow'" in m for m in messages(run(spec), "DI-01"))

    def test_invalid_type_format_and_missing_caption(self, spec, run):
        d = diagram(spec, "DG-02")
        d.update(diagram_type="mindmap", format="svg", caption="", title="")
        found = messages(run(spec), "DI-02")
        assert len(found) >= 4

    def test_unknown_cite_tag(self, spec, run):
        diagram(spec, "DG-02")["cite"] = ["S9"]
        assert any("S9" in m for m in messages(run(spec), "DI-02"))

    def test_graphviz_must_be_balanced(self, spec, run):
        diagram(spec, "DG-01")["source"] = "digraph x { a -> b;"
        assert any("balanced braces" in m for m in messages(run(spec), "DI-02"))

    def test_mermaid_must_start_with_known_keyword(self, spec, run):
        diagram(spec, "DG-02")["source"] = "chart LR\n A --> B"
        assert "DI-02" in codes(run(spec), "WARNING")

    def test_too_many_nodes_is_an_error(self, spec, run):
        edges = "\n".join(f"  N{i} --> N{i + 1}" for i in range(16))
        diagram(spec, "DG-02")["source"] = "flowchart LR\n" + edges
        report = run(spec)
        assert any("17 nodes exceeds the limit of 15" in m for m in messages(report, "DI-03"))
        assert report.exit_code == 1

    def test_drawio_needs_existing_source_file(self, spec, run):
        d = diagram(spec, "DG-02")
        d.update(format="drawio", source_file="missing.drawio")
        d.pop("source")
        assert any("does not exist" in m for m in messages(run(spec), "DI-02"))

    def test_diagram_must_be_referred_to_in_text(self, spec, run):
        for s in spec["sections"].values():
            for b in s["content"]:
                if b["type"] == "paragraph":
                    b["text"] = b["text"].replace("DG-05", "the lifecycle figure")
        assert any("DG-05 is not referred to" in m for m in messages(run(spec), "DI-04"))

    @pytest.mark.parametrize("fmt,source,count", [
        ("graphviz", 'digraph g { a [label="x -> y; z"]; a -> b; b -> c; }', 3),
        ("mermaid", "flowchart LR\n  A[One] -->|yes| B{Two}\n  B --> C[Three]\n  B --> A", 3),
        ("mermaid", "sequenceDiagram\n  participant A as Alpha\n  A->>B: hi\n  B-->>A: ok", 2),
        ("mermaid", "stateDiagram-v2\n  [*] --> A\n  A --> B: go\n  B --> [*]", 3),
        ("mermaid", "erDiagram\n  X ||--o{ Y : has\n  Y {\n    string id\n  }", 2),
    ])
    def test_node_counter(self, fmt, source, count):
        assert docgen.count_diagram_nodes(fmt, source) == count

    def test_node_counter_unsupported_kind_returns_none(self):
        assert docgen.count_diagram_nodes("mermaid", "gantt\n  title x") is None
        assert docgen.count_diagram_nodes("drawio", "") is None


# =====================================================================================
# Layer 4: content
# =====================================================================================

class TestContent:
    def test_table_row_with_wrong_cell_count_and_empty_cell(self, spec, run):
        t = table(spec, "T-08")
        t["rows"][0] = t["rows"][0][:2]
        t["rows"][1][1] = ""
        found = messages(run(spec), "CT-01")
        assert any("2 cells for 3 columns" in m for m in found) and any("empty or non-string cell" in m for m in found)

    def test_table_without_caption_or_rows(self, spec, run):
        t = table(spec, "T-08")
        t["caption"], t["rows"] = "", []
        found = messages(run(spec), "CT-01")
        assert any("caption is missing" in m for m in found) and any("at least one row" in m for m in found)

    def test_requirement_item_fields(self, spec, run):
        item = spec["sections"]["functional_requirements"]["content"][0]["items"][0]
        item.update(statement="Extract the data.", priority="High", source=["S9"])
        found = messages(run(spec), "CT-02")
        assert any("'shall'" in m for m in found)
        assert any("priority must be" in m for m in found)
        assert any("S9" in m for m in found)

    def test_priority_tbd_marker_is_accepted(self, spec, run):
        item = spec["sections"]["functional_requirements"]["content"][0]["items"][0]
        item["priority"] = "TBD-036"
        assert not [m for m in messages(run(spec), "CT-02") if "priority" in m]

    def test_source_ref_must_exist_in_bundle(self, spec, run):
        spec["sections"]["functional_requirements"]["content"][0]["items"][0]["source_ref"] = ["US-999"]
        assert any("US-999" in m for m in messages(run(spec), "CT-02"))

    def test_source_ref_owner_must_be_in_source_list(self, spec, run):
        item = spec["sections"]["functional_requirements"]["content"][0]["items"][1]
        item["source"] = ["S1"]
        assert any("US-002" in m and "S2" in m for m in messages(run(spec), "CT-02"))

    def test_business_rule_needs_rationale(self, spec, run):
        spec["sections"]["business_rules"]["content"][0]["items"][0]["rationale"] = ""
        assert any("rationale is missing" in m for m in messages(run(spec), "CT-02"))

    def test_malformed_citation_and_unknown_tag(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "Bad [S1; S2] and [S9] and [C-77]."})
        found = messages(run(spec), "CT-03")
        assert any("malformed citation" in m for m in found)
        assert any("source tag S9" in m for m in found)
        assert any("[C-77] does not exist" in m for m in found)

    def test_unrecognised_bracket_text_warns(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "Odd [see above] text [S1]."})
        assert "CT-03" in codes(run(spec), "WARNING")

    def test_citation_with_wrong_source_for_id(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "Wrong source [S1:US-004]."})
        assert any("belongs to S2" in m for m in messages(run(spec), "CT-04"))

    def test_citation_locator_not_in_source(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "Not there [S1:BRU-99]."})
        assert any("BRU-99 is not found in the content of S1" in m for m in messages(run(spec), "CT-04"))

    def test_statement_without_citation_warns(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "An uncited claim about the system."})
        assert any("no citation" in m for m in messages(run(spec), "CT-05"))

    def test_tbd_used_but_not_registered(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "Unknown value TBD-777 [S1]."})
        assert any("TBD-777 is used but not registered" in m for m in messages(run(spec), "CT-06"))

    def test_tbd_registered_but_unused_warns(self, spec, run):
        spec["tbd_register"].append({"id": "TBD-900", "description": "x", "section": "scope", "owner": "TBD",
                                     "origin": [], "source": [], "status": "OPEN"})
        report = run(spec)
        assert any("TBD-900" in m for m in messages(report, "CT-06"))
        assert "CT-06" in codes(report, "WARNING")

    def test_tbd_register_entry_checks(self, spec, run):
        e = spec["tbd_register"][4]
        e.update(section="nowhere", owner="", status="CLOSED", origin=["C-99"], source=["S9"])
        found = messages(run(spec), "CT-06")
        assert any("not a TOC key" in m for m in found)
        assert any("owner is missing" in m for m in found)
        assert any("needs a resolution" in m for m in found)
        assert any("origin 'C-99'" in m for m in found)
        assert any("source tag 'S9'" in m for m in found)

    def test_bare_tbd_warns(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "The owner is TBD [S1]."})
        assert any("bare 'TBD'" in m for m in messages(run(spec), "CT-06"))

    def test_conflict_missing_from_spec(self, spec, run):
        spec["conflicts"] = spec["conflicts"][1:]
        assert any("C-01" in m and "not listed" in m for m in messages(run(spec), "CT-07"))

    def test_conflict_value_removed_or_changed(self, spec, run):
        spec["conflicts"][0]["values"] = spec["conflicts"][0]["values"][:2]
        spec["conflicts"][1]["values"][0]["value"] = "Maybe"
        found = messages(run(spec), "CT-07")
        assert any("C-01" in m and "missing; list every value" in m for m in found)
        assert any("C-02" in m and "differs from the bundle" in m for m in found)

    def test_conflict_unknown_value_must_be_tbd_marker(self, spec, run):
        spec["conflicts"][3]["values"][0]["value"] = "30,000"
        assert any("C-04" in m and "TBD-nnn marker" in m for m in messages(run(spec), "CT-07"))

    def test_resolved_conflict_needs_named_decider_and_decision(self, spec, run):
        spec["conflicts"][0]["status"] = "RESOLVED"
        found = messages(run(spec), "CT-07")
        assert any("needs a 'decision'" in m for m in found) and any("named 'decided_by'" in m for m in found)
        spec["conflicts"][0].update(decision="45,000+", decided_by="A. Person")
        assert not [m for m in messages(run(spec), "CT-07") if "RESOLVED conflict" in m]

    def test_conflict_must_be_cited_in_body(self, spec, run):
        spec["sections"] = strip_text(spec["sections"], "[C-03]")
        assert any("C-03 is never cited" in m for m in messages(run(spec), "CT-07"))

    def test_gap_without_tbd_is_error(self, spec, run):
        for e in spec["tbd_register"]:
            if "G-05" in e["origin"]:
                e["origin"] = []
        assert any("gap G-05" in m for m in messages(run(spec), "CT-08"))

    def test_open_question_without_tbd_is_error(self, spec, run):
        for e in spec["tbd_register"]:
            if "Q-03" in e["origin"]:
                e["origin"] = []
        assert any("open question Q-03" in m for m in messages(run(spec), "CT-08"))

    def test_invented_number_and_date_warn(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "The load is 77,777+ items on 2031-05-05 [S1]."})
        found = messages(run(spec), "CT-09")
        assert any("77,777+" in m for m in found) and any("2031-05-05" in m for m in found)

    def test_unknown_value_words_warn(self, spec, run):
        spec["sections"]["scope"]["content"].append({"type": "paragraph", "text": "The owner is N/A and the date TBC [S1]."})
        assert any("N/A" in m for m in messages(run(spec), "CT-10"))

    def test_glossary_entry_checks(self, spec, run):
        spec["glossary"].append({"term": "uom", "definition": "dup", "source": ["S1"]})
        spec["glossary"].append({"term": "X", "definition": "", "source": ["S1"]})
        found = messages(run(spec), "CT-11")
        assert any("duplicate term" in m for m in found) and any("required" in m for m in found)

    def test_source_register_must_match_bundle(self, spec, run):
        spec["sources"][0]["file"] = "other.md"
        assert any("differs from the bundle" in m for m in messages(run(spec), "CT-12"))

    def test_stale_bundle_timestamp_warns(self, spec, run):
        spec["metadata"]["bundle"]["generated"] = "2020-01-01 00:00:00Z"
        report = run(spec)
        assert "CT-12" in codes(report, "WARNING") and report.exit_code == 0
        assert run(spec, strict=True).exit_code == 1


# =====================================================================================
# Coverage (reconciliation of source requirements to the document)
# =====================================================================================

class TestCoverage:
    def test_untraced_requirement_id(self, spec, run):
        spec["traceability"] = [r for r in spec["traceability"] if r["source_id"] != "US-004"]
        report = run(spec)
        assert any("US-004" in m for m in messages(report, "RC-01"))
        assert report.stats["requirements_traced"] == 29

    def test_trace_row_without_mapping(self, spec, run):
        spec["traceability"][0].update(doc_ids=[], sections=[])
        assert any("maps to no document ID" in m for m in messages(run(spec), "RC-01"))

    def test_trace_row_without_test_cases_warns(self, spec, run):
        spec["traceability"][0]["test_cases"] = []
        assert "RC-01" in codes(run(spec), "WARNING")

    def test_trace_row_wrong_source_tag(self, spec, run):
        spec["traceability"][0]["source_tag"] = "S2"
        assert any("should be 'S1'" in m for m in messages(run(spec), "RC-01"))

    def test_trace_to_unknown_doc_id_or_section(self, spec, run):
        spec["traceability"][0].update(doc_ids=["FR-777"], sections=["nowhere"])
        found = messages(run(spec), "RC-02")
        assert any("FR-777" in m for m in found) and any("'nowhere'" in m for m in found)

    def test_requirement_id_missing_from_body(self, spec, run):
        spec["sections"] = strip_text(spec["sections"], "NFR-010")
        report = run(spec)
        assert any("NFR-010 (S3) does not appear in the document body" in m for m in messages(report, "RC-03"))
        assert report.stats["requirements_in_body"] == 29

    def test_item_cites_requirement_but_is_not_traced(self, spec, run):
        row = next(r for r in spec["traceability"] if r["source_id"] == "US-001")
        row["doc_ids"] = ["FR-002"]
        assert any("FR-001 cites US-001" in m for m in messages(run(spec), "RC-04"))


# =====================================================================================
# Reporting, CLI and exit codes
# =====================================================================================

class TestReportAndCli:
    def test_status_and_exit_code_rules(self, spec, run):
        assert run(spec).exit_code == 0
        spec["metadata"]["bundle"]["generated"] = "old"
        warn = run(spec)
        assert (warn.status, warn.exit_code) == ("PASS_WITH_WARNINGS", 0)
        strict = run(spec, strict=True)
        assert (strict.status, strict.exit_code) == ("FAIL", 1)

    def test_errors_fail_without_strict(self, spec, run):
        del spec["sections"]["scope"]
        report = run(spec)
        assert report.status == "FAIL" and report.exit_code == 1

    def test_console_output_summarises_gate_and_counts(self, spec, run):
        text = run(spec).render_console()
        assert "Open TBDs: 40 of 40" in text and "Unresolved conflicts: 4 of 4" in text
        assert "Sign-off gate: PENDING" in text and "Result: PASS" in text

    def test_markdown_report_structure(self, spec, run, toc):
        md = run(spec, strict=True).render_markdown([e["key"] for e in toc.flat()])
        for heading in ("# Spec Validation Report: FSD", "## 1. Result", "## 2. Findings by layer", "## 3. Reporting",
                        "## 4. Checks", "## 5. Requirement coverage", "## 6. Findings by section", "## 7. Findings",
                        "## 8. How to read this report"):
            assert heading in md
        assert "**PASS**" in md and "Sign-off gate" in md and "PENDING" in md
        assert md.count("| ST-01 |") == 1 and "| RP-03 |" in md
        assert "| Total | 30 | 30 | 30 |" in md

    def test_markdown_report_lists_findings(self, spec, run, toc):
        del spec["glossary"][0]["definition"]
        md = run(spec).render_markdown([e["key"] for e in toc.flat()])
        assert "**FAIL**" in md and "| ERROR | ST-06 | registry:glossary |" in md

    def test_cli_pass_writes_report(self, tmp_path, capsys):
        report = tmp_path / "sub" / "report.md"
        code = docgen.main(["validate", "--spec", str(SPEC), "--bundle", str(BUNDLE), "--strict", "--report", str(report)])
        out = capsys.readouterr().out
        assert code == 0 and "Result: PASS" in out and report.is_file()
        assert report.read_text(encoding="utf-8").startswith("# Spec Validation Report")

    def test_cli_verbose_lists_information(self, capsys):
        docgen.main(["validate", "--spec", str(SPEC), "--bundle", str(BUNDLE), "--verbose"])
        assert "INFO    [RP-03]" in capsys.readouterr().out

    def test_cli_broken_spec_exits_1(self, spec, tmp_path, capsys):
        del spec["sections"]["scope"]
        broken = tmp_path / "spec.yaml"
        broken.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
        assert docgen.main(["validate", "--spec", str(broken), "--bundle", str(BUNDLE)]) == 1
        assert "ERROR   [ST-03] scope" in capsys.readouterr().out

    def test_cli_invalid_yaml_exits_2(self, tmp_path, capsys):
        bad = tmp_path / "spec.yaml"
        bad.write_text("a: [unclosed", encoding="utf-8")
        assert docgen.main(["validate", "--spec", str(bad), "--bundle", str(BUNDLE)]) == 2
        assert "invalid YAML" in capsys.readouterr().err

    def test_cli_non_mapping_yaml_exits_2(self, tmp_path, capsys):
        bad = tmp_path / "spec.yaml"
        bad.write_text("- a\n- b\n", encoding="utf-8")
        assert docgen.main(["validate", "--spec", str(bad), "--bundle", str(BUNDLE)]) == 2
        assert "must be a YAML mapping" in capsys.readouterr().err

    def test_cli_missing_bundle_exits_2(self, tmp_path, capsys):
        assert docgen.main(["validate", "--spec", str(SPEC), "--bundle", str(tmp_path / "none.md")]) == 2
        assert "requirements bundle not found" in capsys.readouterr().err

    def test_cli_with_template_override(self, spec, tmp_path, capsys):
        template = ROOT / "templates" / "toc_override.example.yaml"
        out = tmp_path / "spec.yaml"
        assert docgen.main(["init", "--template", str(template), "--bundle", str(BUNDLE), "--output", str(out)]) == 0
        capsys.readouterr()
        code = docgen.main(["validate", "--spec", str(out), "--bundle", str(BUNDLE)])
        text = capsys.readouterr().out
        assert code == 1 and "TOC:" in text and "training_support" not in text.split("Result:")[0].split("ERROR")[0]

    def test_validate_is_no_longer_a_stub(self):
        parser = docgen.build_parser()
        action = next(a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict))
        sub = action.choices["validate"]
        assert sub.get_default("func").__name__ == "cmd_validate"
        assert {"--strict", "--report", "--spec", "--bundle", "--template"} <= set(sub._option_string_actions)


class TestSavedReport:
    def test_saved_validation_report_matches_current_spec(self, spec, run, toc):
        assert REPORT.is_file(), "run: python scripts/docgen.py validate --strict --report output/validation_report.md"
        text = REPORT.read_text(encoding="utf-8")
        assert "**PASS**" in text and "Mode | strict (warnings fail)" in text
        assert "| Total | 30 | 30 | 30 |" in text
        assert "| Open TBDs | 40 of 40 registered |" in text
        assert "PENDING" in text and "never as an error" in text
        report = run(spec, strict=True)
        assert report.stats["tbd_open"] == 40 and report.status == "PASS"
