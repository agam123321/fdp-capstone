"""Tests for `docgen.py ingest`: all formats, source tagging, precedence, conflicts, gaps, bundle."""
import sys
from pathlib import Path

import pytest

import docgen
from conftest import EML, ROOT, make_docx, make_pdf, make_xlsx

EXAMPLES = ROOT / "examples"


def by_tag(bundle):
    return {s.tag: s for s in bundle.sources}


# ---------- input formats ----------

class TestFormats:
    def test_all_five_formats_are_read(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        assert {s.fmt for s in b.sources} == {"md", "xlsx", "docx", "pdf", "eml"}
        assert all(s.status == "READ" for s in b.sources)

    def test_md_tables_and_facts(self, mixed_dir):
        s = by_tag(docgen.ingest(mixed_dir))["S1"]
        assert s.tables and s.tables[0].header == ["ID", "Requirement"]
        assert {f.key for f in s.facts} == {"go_live_deadline", "approval_limit_usd"}

    def test_xlsx_sheets_requirements_facts_items(self, mixed_dir):
        s = by_tag(docgen.ingest(mixed_dir))["S2"]
        assert [t.title for t in s.tables] == ["Requirements", "Facts", "Open Items"]
        assert [r.req_id for r in s.requirements] == ["US-001", "US-002"]
        assert {f.key: f.value for f in s.facts}["go_live_deadline"] == "Q2 2027"
        assert [(i.kind, i.text) for i in s.items] == [("gap", "No SLA"), ("question", "Which sites?")]

    def test_docx_paragraphs_headings_tables(self, mixed_dir):
        s = by_tag(docgen.ingest(mixed_dir))["S3"]
        assert "# Design" in s.text
        assert "Plain paragraph." in s.text
        assert [r.req_id for r in s.requirements] == ["FR-001"]
        assert {f.key: f.value for f in s.facts} == {"item_limit": "40"}

    def test_pdf_text_extracted(self, mixed_dir):
        s = by_tag(docgen.ingest(mixed_dir))["S4"]
        assert "PDF line one" in s.text
        assert {f.key: f.value for f in s.facts} == {"pdf_fact": "7"}

    def test_eml_headers_body_and_facts(self, mixed_dir):
        s = by_tag(docgen.ingest(mixed_dir))["S5"]
        assert "Limit change" in s.text and "alice@example.test" in s.text
        assert {f.key: f.value for f in s.facts} == {"approval_limit_usd": "50,000"}
        assert [i.kind for i in s.items] == ["question"]

    def test_eml_attachment_listed_not_read(self, tmp_path):
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = "With file", "a@x.test", "b@x.test"
        msg.set_content("Body text")
        msg.add_attachment(b"data", maintype="application", subtype="octet-stream", filename="secret.bin")
        d = tmp_path / "in"
        d.mkdir()
        (d / "m.eml").write_bytes(bytes(msg))
        b = docgen.ingest(d)
        assert "secret.bin" in b.sources[0].text
        assert any("attachments are listed but not read" in w for w in b.warnings)

    def test_unsupported_format_is_skipped_with_warning(self, mixed_dir):
        (mixed_dir / "extra.txt").write_text("hello")
        # txt files are not auto-discovered; listing one explicitly reports it as skipped
        text = (mixed_dir / "sources.yaml").read_text(encoding="utf-8")
        text = text.replace("expected_facts:", "  - {file: extra.txt, role: Text, authority: low}\nexpected_facts:", 1)
        (mixed_dir / "sources.yaml").write_text(text, encoding="utf-8")
        b = docgen.ingest(mixed_dir)
        skipped = [s for s in b.sources if s.status == "SKIPPED"]
        assert [s.file for s in skipped] == ["extra.txt"]
        assert any("unsupported format" in w for w in b.warnings)
        assert len(b.read_sources) == 5

    def test_pdf_without_pypdf_warns_and_continues(self, mixed_dir, monkeypatch):
        monkeypatch.setitem(sys.modules, "pypdf", None)  # makes `import pypdf` raise ImportError
        b = docgen.ingest(mixed_dir)
        pdf = [s for s in b.sources if s.fmt == "pdf"][0]
        assert pdf.status == "SKIPPED" and "pypdf is not installed" in pdf.note
        assert any("pypdf" in w for w in b.warnings)
        assert len(b.read_sources) == 4

    def test_corrupt_file_is_skipped_not_fatal(self, mixed_dir):
        (mixed_dir / "stories.xlsx").write_bytes(b"not a zip")
        b = docgen.ingest(mixed_dir)
        s = by_tag(b)["S2"]
        assert s.status == "SKIPPED" and "could not be read" in s.note
        assert len(b.read_sources) == 4

    def test_non_utf8_md_decoded_with_warning(self, tmp_path):
        d = tmp_path / "in"
        d.mkdir()
        (d / "a.md").write_bytes("Caf\xe9 - FACT x = 1\n".encode("cp1252"))
        b = docgen.ingest(d)
        assert "Café" in b.sources[0].text
        assert any("not valid UTF-8" in w for w in b.warnings)


# ---------- tagging and precedence ----------

class TestTaggingAndPrecedence:
    def test_tags_follow_sources_yaml_order(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        assert [(s.tag, s.file) for s in b.sources] == [
            ("S1", "brd.md"), ("S2", "stories.xlsx"), ("S3", "design.docx"), ("S4", "notes.pdf"), ("S5", "mail.eml")]
        assert [s.authority for s in b.sources] == ["authoritative", "high", "medium", "low", "low"]

    def test_reordering_precedence_file_changes_tags(self, mixed_dir):
        (mixed_dir / "sources.yaml").write_text(
            "sources:\n  - {file: mail.eml}\n  - {file: brd.md}\n", encoding="utf-8")
        b = docgen.ingest(mixed_dir)
        assert [(s.tag, s.file) for s in b.sources[:2]] == [("S1", "mail.eml"), ("S2", "brd.md")]

    def test_unlisted_files_are_appended_last_as_unranked(self, mixed_dir):
        (mixed_dir / "sources.yaml").write_text("sources:\n  - {file: brd.md}\n", encoding="utf-8")
        b = docgen.ingest(mixed_dir)
        assert b.sources[0].file == "brd.md"
        assert [s.file for s in b.sources[1:]] == ["design.docx", "mail.eml", "notes.pdf", "stories.xlsx"]
        assert {s.authority for s in b.sources[1:]} == {"unranked"}
        assert any("not listed in sources.yaml" in w for w in b.warnings)

    def test_without_precedence_file_uses_name_order_and_warns(self, mixed_dir):
        (mixed_dir / "sources.yaml").unlink()
        b = docgen.ingest(mixed_dir)
        assert [s.file for s in b.sources] == sorted(s.file for s in b.sources)
        assert any("no precedence file" in w for w in b.warnings)

    def test_missing_listed_file_is_reported_but_keeps_its_tag(self, mixed_dir):
        (mixed_dir / "mail.eml").unlink()
        b = docgen.ingest(mixed_dir)
        s5 = by_tag(b)["S5"]
        assert s5.status == "MISSING"
        assert any("file not found" in w for w in b.warnings)
        assert "MISSING" in docgen.render_bundle(b)

    def test_sources_yaml_is_not_ingested_as_a_source(self, mixed_dir):
        assert "sources.yaml" not in {s.file for s in docgen.ingest(mixed_dir).sources}

    def test_explicit_sources_file(self, mixed_dir, tmp_path):
        other = tmp_path / "other.yaml"
        other.write_text("document_type: TDD\nsources:\n  - {file: mail.eml}\n", encoding="utf-8")
        b = docgen.ingest(mixed_dir, other)
        assert b.sources[0].file == "mail.eml" and b.doc_type == "TDD"

    def test_sha256_recorded(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        assert all(len(s.sha256) == 64 for s in b.sources)


# ---------- conflicts, gaps, open questions ----------

class TestConflictsAndGaps:
    def test_conflict_detected_and_not_merged(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        assert [c.key for c in b.conflicts] == ["approval_limit_usd"]
        c = b.conflicts[0]
        assert [(m.tag, m.value) for m in c.values] == [("S1", "25,000"), ("S5", "50,000")]
        assert c.preferred.tag == "S1"
        assert "approval_limit_usd" not in b.agreed

    def test_conflict_listing_in_bundle_shows_each_value_and_source(self, mixed_dir):
        text = docgen.render_bundle(docgen.ingest(mixed_dir))
        section = text.split("## 3. Conflicts")[1].split("## 4. Gaps")[0]
        assert "approval_limit_usd" in section
        assert "| S1 | 25,000 |" in section and "| S5 | 50,000 |" in section
        assert "UNRESOLVED" in section

    def test_same_value_written_differently_is_not_a_conflict(self, tmp_path):
        d = tmp_path / "in"
        d.mkdir()
        (d / "a.md").write_text("- FACT limit = 25,000\n", encoding="utf-8")
        (d / "b.md").write_text("- FACT limit = USD 25000\n", encoding="utf-8")
        (d / "c.md").write_text("- FACT limit = $25,000\n", encoding="utf-8")
        b = docgen.ingest(d)
        assert b.conflicts == [] and "limit" in b.agreed

    def test_tbd_value_is_not_a_conflict(self, tmp_path):
        d = tmp_path / "in"
        d.mkdir()
        (d / "a.md").write_text("- FACT owner = TBD\n", encoding="utf-8")
        (d / "b.md").write_text("- FACT owner = Jane\n", encoding="utf-8")
        b = docgen.ingest(d)
        assert b.conflicts == [] and b.agreed["owner"][1].value == "Jane"

    def test_three_way_conflict_lists_all_values(self, tmp_path):
        d = tmp_path / "in"
        d.mkdir()
        for name, value in (("a", "1"), ("b", "2"), ("c", "3")):
            (d / f"{name}.md").write_text(f"- FACT n = {value}\n", encoding="utf-8")
        assert [m.value for m in docgen.ingest(d).conflicts[0].values] == ["1", "2", "3"]

    def test_gaps_from_sources_and_expected_facts(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        texts = [g.text for g in b.gaps]
        assert "Rollback plan is missing" in texts and "No SLA" in texts
        assert any("'missing_fact' is not stated in any source" in t for t in texts)
        assert any("'owner' is TBD in every source" in t for t in texts)
        assert not any("go_live_deadline" in t for t in texts)  # stated, so not a gap

    def test_open_questions_collected_with_source_tags(self, mixed_dir):
        b = docgen.ingest(mixed_dir)
        assert {(q.tag, q.text) for q in b.questions} == {
            ("S1", "Who owns the load?"), ("S2", "Which sites?"), ("S5", "Who approves?")}

    def test_tbd_mentions_counted_per_source(self, tmp_path):
        d = tmp_path / "in"
        d.mkdir()
        (d / "a.md").write_text("Owner: TBD. Date: TBD. TBDX is not counted.\n", encoding="utf-8")
        s = docgen.ingest(d).sources[0]
        assert s.tbd_count == 2

    def test_requirement_ids_collected(self, mixed_dir):
        assert [(r.tag, r.req_id) for r in docgen.ingest(mixed_dir).requirements] == [
            ("S1", "BR-001"), ("S2", "US-001"), ("S2", "US-002"), ("S3", "FR-001")]


# ---------- errors ----------

class TestErrors:
    def test_missing_input_dir(self, tmp_path):
        with pytest.raises(docgen.DocgenError, match="input directory not found"):
            docgen.ingest(tmp_path / "nope")

    def test_empty_input_dir(self, tmp_path):
        with pytest.raises(docgen.DocgenError, match="no source could be read"):
            docgen.ingest(tmp_path)

    def test_missing_sources_file(self, mixed_dir):
        with pytest.raises(docgen.DocgenError, match="precedence file not found"):
            docgen.ingest(mixed_dir, mixed_dir / "nope.yaml")

    def test_invalid_sources_yaml(self, mixed_dir):
        (mixed_dir / "sources.yaml").write_text("sources: [unclosed", encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match="invalid YAML"):
            docgen.ingest(mixed_dir)

    @pytest.mark.parametrize("body,match", [
        ("sources: []\n", "non-empty list"),
        ("sources:\n  - {role: x}\n", "needs a 'file'"),
        ("sources:\n  - {file: a.md}\n  - {file: a.md}\n", "listed twice"),
        ("- just\n- a list\n", "expected a mapping"),
    ])
    def test_bad_sources_config(self, mixed_dir, body, match):
        (mixed_dir / "sources.yaml").write_text(body, encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match=match):
            docgen.ingest(mixed_dir)


# ---------- requirements_bundle.md ----------

class TestBundleFile:
    def test_bundle_sections_and_citation_tags(self, mixed_dir, tmp_path):
        out = docgen.write_bundle(docgen.ingest(mixed_dir, generated="2026-01-01 00:00:00Z"), tmp_path / "o" / "bundle.md")
        text = out.read_text(encoding="utf-8")
        for heading in ("## 1. Summary", "## 2. Source Register and Precedence", "## 3. Conflicts", "## 4. Gaps",
                        "## 5. Open Questions", "## 6. Fact Register", "## 7. Requirement Register", "## 8. Source Content"):
            assert heading in text
        for n in range(1, 6):
            assert f"### S{n}: " in text
        assert "2026-01-01 00:00:00Z" in text

    def test_source_headings_are_demoted_under_bundle_headings(self, mixed_dir):
        text = docgen.render_bundle(docgen.ingest(mixed_dir))
        assert "\n#### BRD\n" in text and "\n# BRD\n" not in text

    def test_bundle_is_deterministic_for_fixed_timestamp(self, mixed_dir):
        a = docgen.render_bundle(docgen.ingest(mixed_dir, generated="T"))
        b = docgen.render_bundle(docgen.ingest(mixed_dir, generated="T"))
        assert a == b

    def test_pipe_in_cell_is_escaped(self):
        assert docgen.md_table(["A"], [["x|y"]]).endswith("| x\\|y |")

    def test_warnings_section_only_when_needed(self, mixed_dir):
        assert "Ingest Warnings" not in docgen.render_bundle(docgen.ingest(mixed_dir))
        (mixed_dir / "stories.xlsx").write_bytes(b"bad")
        assert "## 9. Ingest Warnings" in docgen.render_bundle(docgen.ingest(mixed_dir))


# ---------- the shipped sample inputs ----------

class TestSampleExamples:
    @pytest.fixture
    def bundle(self):
        return docgen.ingest(EXAMPLES, generated="T")

    def test_five_sources_in_documented_precedence(self, bundle):
        assert [(s.tag, s.file) for s in bundle.sources] == [
            ("S1", "brd_inventory_item_migration.md"),
            ("S2", "user_stories_rice_requirements.xlsx"),
            ("S3", "nfr_sheet.xlsx"),
            ("S4", "meeting_notes_item_workshop.md"),
            ("S5", "email_item_description_and_approval.eml"),
        ]
        assert all(s.status == "READ" for s in bundle.sources)

    def test_at_least_two_conflicts_including_approval_limit(self, bundle):
        keys = {c.key: c for c in bundle.conflicts}
        assert len(keys) >= 2
        limit = keys["approval_limit_usd"]
        assert [(m.tag, m.value) for m in limit.values] == [("S4", "25,000"), ("S5", "50,000")]
        assert {"inventory_item_volume", "inactive_items_in_scope", "description_max_length"} <= set(keys)

    def test_gaps_and_open_questions_exist(self, bundle):
        assert len(bundle.gaps) >= 3 and len(bundle.questions) >= 3
        assert any("business_owner" in g.text for g in bundle.gaps)

    def test_deck_facts_present(self, bundle):
        assert bundle.agreed["go_live_deadline"][0].value == "Q2 2027"
        volume = {c.key: c for c in bundle.conflicts}["inventory_item_volume"]
        assert [(m.tag, m.value) for m in volume.values] == [("S1", "45,000+"), ("S2", "65,000+"), ("S4", "45,000+")]

    def test_requirement_registers(self, bundle):
        ids = {r.req_id for r in bundle.requirements}
        assert {"BR-001", "US-001", "US-009", "NFR-001", "NFR-010"} <= ids

    def test_sources_contain_tbd_markers(self, bundle):
        assert all(s.tbd_count > 0 for s in bundle.sources)
