"""Sub-Task 11: `docgen.py build`. Pure helpers, the document model, the written files, the verify checks and the CLI.

Most tests build with --skip-diagrams so they need no renderer. One test uses the real Graphviz, Mermaid CLI and
browser and is skipped when any of them is missing.
"""
import copy
import json
import struct
import zlib
from pathlib import Path

import pytest
import yaml

import docgen

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "output" / "requirements_bundle.md"
SPEC = ROOT / "output" / "spec.yaml"


def tiny_png(path: Path, width: int = 3, height: int = 2) -> Path:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    path.write_bytes(docgen.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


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


@pytest.fixture(scope="module")
def validation(base_spec, toc, info, bundle_text):
    return docgen.validate_spec(base_spec, toc, info, bundle_text, SPEC, BUNDLE, strict=True)


NO_TOOLS = docgen.Tools()


@pytest.fixture(scope="module")
def built(tmp_path_factory, base_spec, toc, info, bundle_text, validation):
    """One build of the real spec without rendering diagrams: docx, md and html."""
    out = tmp_path_factory.mktemp("build")
    result = docgen.build_document(base_spec, toc, info, bundle_text, validation, out, ["docx", "md", "html"], SPEC, BUNDLE,
                                   render=False, generated="2026-01-01 00:00:00Z", tools=NO_TOOLS)
    return result


def diagram_blocks(spec):
    return [b for s in spec["sections"].values() for b in s["content"] if b["type"] == "diagram"]


# ---------- pure helpers ----------

class TestHelpers:
    def test_split_runs_styles(self):
        assert docgen.split_runs("a **b** `c` *d* e") == [("a ", ""), ("b", "b"), (" ", ""), ("c", "c"), (" ", ""), ("d", "i"), (" e", "")]

    def test_split_runs_plain_and_empty(self):
        assert docgen.split_runs("plain text") == [("plain text", "")]
        assert docgen.split_runs("") == [("", "")]

    def test_strip_markup(self):
        assert docgen.strip_markup("**Bold** and `code`") == "Bold and code"

    @pytest.mark.parametrize("caption,label,expected", [
        ("Figure 3: Process flow", "Figure", "Process flow"),
        ("Table 2 - Rules", "Table", "Rules"),
        ("figure: Lower case", "Figure", "Lower case"),
        ("Process flow", "Figure", "Process flow"),
        ("Figure 4", "Figure", "Figure 4"),
    ])
    def test_strip_label(self, caption, label, expected):
        assert docgen.strip_label(caption, label) == expected

    def test_png_size_reads_header(self, tmp_path):
        assert docgen.png_size(tiny_png(tmp_path / "a.png", 7, 5)) == (7, 5)

    def test_png_size_rejects_other_files(self, tmp_path):
        bad = tmp_path / "bad.png"
        bad.write_bytes(b"not a png at all, just text")
        with pytest.raises(ValueError):
            docgen.png_size(bad)

    def test_png_size_rejects_zero_pixels(self, tmp_path):
        with pytest.raises(ValueError):
            docgen.png_size(tiny_png(tmp_path / "z.png", 0, 0))

    def test_diagram_scale_never_enlarges(self):
        r = docgen.DiagramResult("DG-1", "flow", "mermaid", "t", "RENDERED", natural_w_pt=100, natural_h_pt=50, base_font_pt=12)
        assert r.scale() == 1.0 and r.effective_font_pt() == 12.0

    def test_diagram_scale_shrinks_wide_images(self):
        r = docgen.DiagramResult("DG-1", "flow", "mermaid", "t", "RENDERED", natural_w_pt=940, natural_h_pt=100, base_font_pt=12)
        assert r.scale() == pytest.approx(0.5)
        assert r.effective_font_pt() == 6.0
        assert r.display_pt() == pytest.approx((470.0, 50.0))

    def test_diagram_scale_limits_height(self):
        r = docgen.DiagramResult("DG-1", "flow", "graphviz", "t", "RENDERED", natural_w_pt=100, natural_h_pt=1120, base_font_pt=14)
        assert r.scale() == pytest.approx(0.5)

    def test_unrendered_diagram_has_no_font_size(self):
        r = docgen.DiagramResult("DG-1", "flow", "mermaid", "t", "NOT_RENDERED", base_font_pt=12)
        assert r.effective_font_pt() == 0.0 and r.scale() == 1.0

    def test_parse_formats(self):
        assert docgen.parse_formats("docx, MD,docx") == ["docx", "md"]

    @pytest.mark.parametrize("value", ["rtf", "docx,rtf", ""])
    def test_parse_formats_rejects_unknown_or_empty(self, value):
        with pytest.raises(docgen.DocgenError):
            docgen.parse_formats(value)


class TestTools:
    def test_env_override_wins(self, tmp_path, monkeypatch):
        fake = tmp_path / "dot.exe"
        fake.write_text("x")
        monkeypatch.setenv("DOCGEN_DOT", str(fake))
        assert docgen.Tools.discover().dot == str(fake)

    def test_env_override_ignored_when_file_missing(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DOCGEN_MMDC", str(tmp_path / "missing"))
        assert docgen.Tools.discover().mmdc != str(tmp_path / "missing")

    def test_versions_for_empty_tools(self):
        assert NO_TOOLS.versions() == {}


# ---------- diagram rendering ----------

class TestRenderDiagram:
    def test_skip_writes_source_only(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "mermaid")
        r = docgen.render_diagram(block, tmp_path, NO_TOOLS, SPEC.parent, render=False)
        assert r.status == "NOT_RENDERED" and "skipped" in r.message
        assert (tmp_path / r.source_file).read_text(encoding="utf-8").strip() == block["source"].strip()
        assert r.source_file.endswith(".mmd") and not r.image_file

    def test_graphviz_source_suffix(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "graphviz")
        r = docgen.render_diagram(block, tmp_path, NO_TOOLS, SPEC.parent, render=False)
        assert r.source_file.endswith(".dot")

    def test_missing_graphviz_is_reported_not_faked(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "graphviz")
        r = docgen.render_diagram(block, tmp_path, NO_TOOLS, SPEC.parent)
        assert r.status == "NOT_RENDERED" and "Graphviz" in r.message and r.image_path is None

    def test_missing_mermaid_is_reported(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "mermaid")
        r = docgen.render_diagram(block, tmp_path, NO_TOOLS, SPEC.parent)
        assert r.status == "NOT_RENDERED" and "Mermaid" in r.message

    def test_missing_browser_is_reported(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "mermaid")
        r = docgen.render_diagram(block, tmp_path, docgen.Tools(mmdc="mmdc"), SPEC.parent)
        assert r.status == "NOT_RENDERED" and "browser" in r.message

    def test_unrunnable_renderer_fails(self, spec, tmp_path):
        block = next(b for b in diagram_blocks(spec) if b["format"] == "graphviz")
        r = docgen.render_diagram(block, tmp_path, docgen.Tools(dot=str(tmp_path / "no-such-dot")), SPEC.parent)
        assert r.status == "FAILED" and r.message

    def test_drawio_source_is_copied_not_rendered(self, tmp_path):
        (tmp_path / "x.drawio").write_text("<mxfile/>", encoding="utf-8")
        block = {"id": "DG-9", "type": "diagram", "diagram_type": "architecture", "format": "drawio", "title": "t", "source_file": "x.drawio"}
        r = docgen.render_diagram(block, tmp_path / "out", NO_TOOLS, tmp_path)
        assert r.status == "NOT_RENDERED" and (tmp_path / "out" / r.source_file).read_text() == "<mxfile/>"


# ---------- document model ----------

class TestAssemble:
    @pytest.fixture
    def doc(self, base_spec, toc, info):
        return docgen.assemble_document(base_spec, toc, {}, "2026-01-01 00:00:00Z", info)

    def test_counts_match_the_toc_and_spec(self, doc, toc):
        assert len(doc.toc) == len(toc.flat()) == 40
        assert len(doc.figures) == 6
        assert len(doc.tables) >= 20
        assert sum(1 for e in doc.elements if e["kind"] == "heading") == 40

    def test_tables_and_figures_are_numbered_in_order(self, doc):
        assert [t["number"] for t in doc.tables] == list(range(1, len(doc.tables) + 1))
        assert [f["number"] for f in doc.figures] == list(range(1, 7))
        assert doc.figures[0]["label"].startswith("Figure 1 (DG-")

    def test_captions_have_no_hand_written_prefix(self, doc):
        for item in doc.tables + doc.figures:
            assert not item["caption"].lower().startswith(("table ", "figure "))

    def test_ids_cover_requirements_tbds_and_diagrams(self, doc, info):
        assert all(r["id"] in doc.ids for r in info.requirements)
        assert {"DG-01", "DG-06"} <= set(doc.ids)
        assert len(doc.ids) == len(set(doc.ids))

    def test_draft_banner_while_signoff_pending(self, doc):
        assert not doc.signed_off
        assert "DRAFT" in doc.banner and "PENDING" in doc.banner and "sign-off" in doc.banner.lower()

    def test_cover_lists_status_and_signoff(self, doc):
        cover = dict(doc.cover)
        assert cover["Status"] == "draft" and cover["Sign-off"].startswith("PENDING")

    def test_signed_off_banner_only_when_the_spec_says_so(self, spec, toc, info):
        spec["metadata"]["signoff"].update(status="SIGNED_OFF", approver="A. Approver", date="2026-02-02")
        doc = docgen.assemble_document(spec, toc, {}, "now", info)
        assert doc.signed_off and doc.banner.startswith("Signed off by A. Approver on 2026-02-02")

    def test_stem_names_type_object_and_version(self, doc):
        assert doc.stem == "FSD_Inventory_Item_Migration_v0.1"

    def test_missing_diagram_result_becomes_not_rendered(self, doc):
        assert all(f["result"].status == "NOT_RENDERED" for f in doc.figures)


# ---------- the written files ----------

class TestBuiltFiles:
    def test_status_and_exit_code(self, built):
        assert built.status == "BUILT_WITH_WARNINGS" and built.exit_code == 0 and not built.errors

    def test_expected_files_exist(self, built):
        out = built.out_dir
        for name in ("FSD_Inventory_Item_Migration_v0.1.docx", "FSD_Inventory_Item_Migration_v0.1.md", "FSD_Inventory_Item_Migration_v0.1.html",
                     "build_manifest.json", "build_report.md", "validation_report.md"):
            assert (out / name).is_file() and (out / name).stat().st_size > 0, name

    def test_diagram_sources_are_delivered(self, built):
        names = {p.name for p in (built.out_dir / "diagrams").iterdir()}
        assert {f"DG-0{i}" for i in range(1, 7)} <= {n.split(".")[0] for n in names}
        assert not any(n.endswith(".png") for n in names)

    def test_no_check_failed(self, built):
        assert [c for c in built.checks if c["result"] == "FAIL"] == []
        assert {c["id"] for c in built.checks} >= {f"BV-0{i}" for i in (1, 2, 3, 4, 6, 7, 8, 9)}

    def test_unrendered_diagrams_are_a_warning_not_a_pass(self, built):
        bv07 = next(c for c in built.checks if c["id"] == "BV-07")
        assert bv07["result"] == "WARN" and "0 of 6" in bv07["message"]
        assert len(built.warnings) == 6

    def test_markdown_content(self, built):
        text = (built.out_dir / "FSD_Inventory_Item_Migration_v0.1.md").read_text(encoding="utf-8")
        assert "sign-off" in text.lower() and "PENDING" in text
        assert "Figure 1 (DG-01)" in text and "Table 1" in text
        assert "TBD-" in text

    def test_html_content(self, built):
        text = (built.out_dir / "FSD_Inventory_Item_Migration_v0.1.html").read_text(encoding="utf-8")
        assert text.lstrip().lower().startswith("<!doctype html") and "PENDING" in text
        assert "<table" in text and "<script" not in text.lower()

    def test_docx_opens_with_headings_tables_and_banner(self, built):
        from docx import Document
        d = Document(str(built.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx"))
        assert sum(1 for p in d.paragraphs if p.style.name.startswith("Heading")) == 40
        assert len(d.tables) == len(built.document.tables) + 1
        text = docgen.docx_text(built.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx")
        assert "PENDING" in text and "Contents" in text and "List of figures" in text and "List of tables" in text

    def test_docx_table_header_rows_repeat(self, built):
        from docx import Document
        from docx.oxml.ns import qn
        d = Document(str(built.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx"))
        assert all(t.rows[0]._tr.trPr is not None and t.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None for t in d.tables)

    def test_docx_shading_follows_the_schema_order(self, built):
        """Regression: w:shd after w:vAlign / duplicate w:shd made Word report a corrupt file."""
        from docx import Document
        from docx.oxml.ns import qn
        d = Document(str(built.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx"))
        for table in d.tables:
            for row in table.rows:
                for cell in row.cells:
                    pr = cell._tc.tcPr
                    if pr is None:
                        continue
                    assert len(pr.findall(qn("w:shd"))) <= 1
                    names = [c.tag for c in pr]
                    if qn("w:shd") in names and qn("w:vAlign") in names:
                        assert names.index(qn("w:shd")) < names.index(qn("w:vAlign"))

    def test_docx_row_flags_have_no_invalid_value(self, built):
        from docx import Document
        from docx.oxml.ns import qn
        d = Document(str(built.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx"))
        for table in d.tables:
            for row in table.rows:
                for tag in ("w:tblHeader", "w:cantSplit"):
                    for node in row._tr.trPr.findall(qn(tag)) if row._tr.trPr is not None else []:
                        assert node.get(qn("w:val")) in (None, "1", "0")

    def test_manifest(self, built):
        manifest = json.loads((built.out_dir / "build_manifest.json").read_text(encoding="utf-8"))
        assert manifest["status"] == "BUILT_WITH_WARNINGS"
        assert manifest["document"]["signoff"]["status"] == "PENDING" and manifest["document"]["status"] == "draft"
        assert manifest["counts"] == {"sections": 40, "tables": len(built.document.tables), "figures": 6, "ids_checked": len(built.document.ids)}
        assert [f["format"] for f in manifest["files"]] == ["docx", "md", "html"]
        assert all(len(f["sha256"]) == 64 for f in manifest["files"])
        assert len(manifest["inputs"]["spec_sha256"]) == 64 and len(manifest["diagrams"]) == 6

    def test_build_report(self, built):
        text = (built.out_dir / "build_report.md").read_text(encoding="utf-8")
        assert "# Build Report:" in text and "## 3. Checks on the written files" in text and "Revision history" in text
        assert "only a named person sets" in text

    def test_validation_report_is_copied(self, built):
        assert "Validation Report" in (built.out_dir / "validation_report.md").read_text(encoding="utf-8")


# ---------- verification catches problems ----------

class TestVerify:
    @pytest.fixture
    def md_build(self, tmp_path, base_spec, toc, info, bundle_text, validation):
        return docgen.build_document(base_spec, toc, info, bundle_text, validation, tmp_path, ["docx", "md"], SPEC, BUNDLE,
                                     render=False, tools=NO_TOOLS)

    def recheck(self, result, formats):
        again = copy.copy(result)
        again.checks = []
        docgen.verify_build(again, formats, None)
        return {c["id"]: c for c in again.checks}

    def test_missing_banner_is_a_failure(self, md_build):
        path = md_build.out_dir / "FSD_Inventory_Item_Migration_v0.1.md"
        path.write_text(path.read_text(encoding="utf-8").replace("sign-off", "x").replace("Sign-off", "x"), encoding="utf-8")
        checks = self.recheck(md_build, ["docx", "md"])
        assert checks["BV-09"]["result"] == "FAIL" and "md" in checks["BV-09"]["message"]

    def test_missing_id_is_a_failure(self, md_build):
        path = md_build.out_dir / "FSD_Inventory_Item_Migration_v0.1.md"
        path.write_text(path.read_text(encoding="utf-8").replace("DG-03", "DG--"), encoding="utf-8")
        checks = self.recheck(md_build, ["docx", "md"])
        assert checks["BV-06"]["result"] == "FAIL" and "DG-03" in checks["BV-06"]["message"]

    def test_corrupt_docx_is_a_failure(self, md_build):
        (md_build.out_dir / "FSD_Inventory_Item_Migration_v0.1.docx").write_bytes(b"PK not really a zip")
        assert self.recheck(md_build, ["docx", "md"])["BV-02"]["result"] == "FAIL"

    def test_deleted_file_is_a_failure(self, md_build):
        (md_build.out_dir / "FSD_Inventory_Item_Migration_v0.1.md").unlink()
        assert self.recheck(md_build, ["docx", "md"])["BV-01"]["result"] == "FAIL"

    def test_broken_image_link_is_a_failure(self, md_build):
        path = md_build.out_dir / "FSD_Inventory_Item_Migration_v0.1.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n![x](diagrams/missing.png)\n", encoding="utf-8")
        assert self.recheck(md_build, ["docx", "md"])["BV-03"]["result"] == "FAIL"

    def test_small_diagram_text_warns(self, md_build):
        figure = md_build.document.figures[0]["result"]
        figure.status, figure.natural_w_pt, figure.natural_h_pt, figure.base_font_pt = "RENDERED", 4700.0, 100.0, 12.0
        figure.image_path = tiny_png(md_build.out_dir / "x.png")
        assert self.recheck(md_build, ["docx", "md"])["BV-08"]["result"] == "WARN"


# ---------- build gates ----------

class TestGates:
    def test_strict_fails_when_a_diagram_is_not_rendered(self, tmp_path, base_spec, toc, info, bundle_text, validation):
        result = docgen.build_document(base_spec, toc, info, bundle_text, validation, tmp_path, ["md"], SPEC, BUNDLE,
                                       strict=True, render=True, tools=NO_TOOLS)
        assert result.document is None and result.status == "FAILED" and result.exit_code == 1
        assert any("strict mode" in e for e in result.errors)
        assert not list(tmp_path.glob("*.md"))

    def test_renderer_failure_stops_before_any_document(self, tmp_path, base_spec, toc, info, bundle_text, validation):
        tools = docgen.Tools(dot=str(tmp_path / "no-such-dot"), mmdc="mmdc", browser="browser")
        result = docgen.build_document(base_spec, toc, info, bundle_text, validation, tmp_path, ["md"], SPEC, BUNDLE, tools=tools)
        assert result.status == "FAILED" and result.document is None
        assert any("could not be rendered" in e for e in result.errors)

    def test_pdf_without_a_browser_is_best_effort(self, tmp_path, base_spec, toc, info, bundle_text, validation):
        result = docgen.build_document(base_spec, toc, info, bundle_text, validation, tmp_path, ["md", "pdf"], SPEC, BUNDLE,
                                       render=False, tools=NO_TOOLS)
        by = {f["format"]: f for f in result.files}
        assert by["md"]["status"] == "WRITTEN" and by["pdf"]["status"] == "NOT_WRITTEN"
        assert "browser" in by["pdf"]["note"] and result.exit_code == 0 and not result.errors

    def test_required_format_failure_is_an_error(self, tmp_path, monkeypatch, base_spec, toc, info, bundle_text, validation):
        def boom(doc, path):
            raise OSError("disk full")
        monkeypatch.setattr(docgen, "write_docx", boom)
        result = docgen.build_document(base_spec, toc, info, bundle_text, validation, tmp_path, ["docx"], SPEC, BUNDLE,
                                       render=False, tools=NO_TOOLS)
        assert result.status == "FAILED" and any("docx could not be written" in e for e in result.errors)


# ---------- CLI ----------

class TestCli:
    def test_build_default_formats_and_exit_code(self, tmp_path, capsys):
        out = tmp_path / "b"
        assert docgen.main(["build", "--skip-diagrams", "--output-dir", str(out)]) == 0
        text = capsys.readouterr().out
        assert "BV-02" in text and "Sign-off gate: PENDING" in text and "Result: BUILT_WITH_WARNINGS" in text
        assert sorted(p.suffix for p in out.glob("FSD_*")) == [".docx", ".md"]

    def test_strict_with_skipped_diagrams_exits_1(self, tmp_path, capsys):
        assert docgen.main(["build", "--strict", "--skip-diagrams", "--output-dir", str(tmp_path / "b")]) == 1
        captured = capsys.readouterr()
        assert "No document was written" in captured.err and not list((tmp_path / "b").glob("FSD_*"))

    def test_invalid_spec_is_refused_and_nothing_is_written(self, tmp_path, spec, toc, capsys):
        spec["sections"].pop(next(e["key"] for e in toc.flat() if e["required"]))
        bad = tmp_path / "spec.yaml"
        bad.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
        out = tmp_path / "b"
        assert docgen.main(["build", "--spec", str(bad), "--output-dir", str(out), "--skip-diagrams"]) == 1
        assert "Build refused" in capsys.readouterr().err
        assert not out.exists() or not any(out.iterdir())

    def test_missing_bundle_exits_2(self, tmp_path, capsys):
        assert docgen.main(["build", "--bundle", str(tmp_path / "none.md")]) == 2
        assert "requirements bundle not found" in capsys.readouterr().err

    def test_build_parser_options(self):
        parser = docgen.build_parser()
        action = next(a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict))
        sub = action.choices["build"]
        assert sub.get_default("func").__name__ == "cmd_build"
        assert {"--spec", "--template", "--bundle", "--format", "--output-dir", "--strict", "--skip-diagrams"} <= set(sub._option_string_actions)


# ---------- real renderers ----------

REAL = docgen.Tools.discover()


@pytest.mark.skipif(not (REAL.dot and REAL.mmdc and REAL.browser), reason="Graphviz, Mermaid CLI and a Chromium browser are required")
def test_real_build_renders_every_diagram_and_passes_strict(tmp_path, capsys):
    out = tmp_path / "b"
    assert docgen.main(["build", "--format", "docx,md,html", "--strict", "--output-dir", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Result: BUILT" in text and "Result: BUILT_WITH" not in text
    pngs = sorted(p.name for p in (out / "diagrams").glob("*.png"))
    assert pngs == [f"DG-0{i}.png" for i in range(1, 7)]
    for png in (out / "diagrams").glob("*.png"):
        assert docgen.png_size(png)[0] > 200
    manifest = json.loads((out / "build_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "BUILT" and all(c["result"] == "PASS" for c in manifest["checks"])
    assert all(d["text_pt_on_a4"] >= docgen.MIN_LEGIBLE_FONT_PT for d in manifest["diagrams"])
