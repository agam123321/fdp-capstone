"""Tests for `docgen.py toc` (default TOC, override mechanism) and the CLI shape (stubs, exit codes)."""
import json

import pytest
import yaml

import docgen
from conftest import ROOT

TEMPLATE = ROOT / "templates" / "fsd_toc.yaml"
OVERRIDE_EXAMPLE = ROOT / "templates" / "toc_override.example.yaml"


@pytest.fixture(autouse=True)
def no_env_template(monkeypatch):
    monkeypatch.delenv(docgen.TOC_ENV_VAR, raising=False)


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return p


# ---------- built-in default ----------

class TestDefaultToc:
    def test_default_is_loaded_from_templates(self):
        toc = docgen.load_toc()
        assert toc.doc_type == "FSD" and "built-in default" in toc.source
        assert len(toc.flat()) == 40

    def test_every_section_has_key_title_required_and_guidance(self):
        for e in docgen.load_toc().flat():
            assert docgen.KEY_RE.match(e["key"]) and e["title"] and isinstance(e["required"], bool) and e["guidance"]

    def test_keys_are_unique(self):
        keys = docgen.load_toc().keys()
        assert len(keys) == len(set(keys))

    def test_expected_top_level_sections_present(self):
        keys = set(docgen.load_toc().keys())
        assert {"document_control", "introduction", "business_context", "solution_overview", "functional_requirements",
                "business_rules", "data_requirements", "validation_reconciliation", "interfaces_integration",
                "non_functional_requirements", "testing_acceptance", "open_items", "traceability_matrix", "appendix"} <= keys

    def test_six_recommended_diagrams_with_unique_ids(self):
        diagrams = [d for e in docgen.load_toc().flat() for d in e["diagrams"]]
        assert [d["id"] for d in diagrams] == [f"DG-0{n}" for n in range(1, 7)]
        assert {"context", "process_flow", "data_flow"} <= {d["type"] for d in diagrams}

    def test_numbering_and_levels(self):
        flat = docgen.load_toc().flat()
        by_key = {e["key"]: e for e in flat}
        assert by_key["document_control"]["number"] == "1" and by_key["document_control"]["level"] == 1
        assert by_key["revision_history"]["number"] == "1.1" and by_key["revision_history"]["parent"] == "document_control"
        assert [e["number"] for e in flat][:4] == ["1", "1.1", "1.2", "2"]

    def test_required_flags(self):
        flat = {e["key"]: e for e in docgen.load_toc().flat()}
        assert flat["functional_requirements"]["required"] is True
        assert flat["security_access"]["required"] is False

    def test_unknown_doc_type_lists_available_types(self):
        with pytest.raises(docgen.TocError, match="available: FSD"):
            docgen.load_toc(doc_type="XYZ")

    def test_doc_type_is_case_insensitive(self):
        assert docgen.load_toc(doc_type="fsd").doc_type == "FSD"


# ---------- override mechanism ----------

class TestOverride:
    def test_shipped_example_applies(self):
        toc = docgen.load_toc(OVERRIDE_EXAMPLE)
        flat = {e["key"]: e for e in toc.flat()}
        assert "extends the built-in default" in toc.source
        assert flat["security_access"]["required"] is True
        assert flat["security_access"]["title"] == "Security, Roles and Access"
        assert "glossary" not in flat
        assert flat["training_support"]["parent"] is None
        keys = toc.keys()
        assert keys.index("training_support") == keys.index("testing_acceptance") + 1

    def test_override_does_not_change_the_default(self):
        docgen.load_toc(OVERRIDE_EXAMPLE)
        assert "glossary" in docgen.load_toc().keys()

    def test_env_var_selects_template(self, tmp_path, monkeypatch):
        p = write(tmp_path, "t.yaml", {"extends": "default", "remove": ["glossary"]})
        monkeypatch.setenv(docgen.TOC_ENV_VAR, str(p))
        toc = docgen.load_toc()
        assert "glossary" not in toc.keys() and docgen.TOC_ENV_VAR in toc.source

    def test_explicit_template_beats_env_var(self, tmp_path, monkeypatch):
        env = write(tmp_path, "env.yaml", {"extends": "default", "remove": ["glossary"]})
        arg = write(tmp_path, "arg.yaml", {"extends": "default", "remove": ["risks_issues"]})
        monkeypatch.setenv(docgen.TOC_ENV_VAR, str(env))
        keys = docgen.load_toc(arg).keys()
        assert "glossary" in keys and "risks_issues" not in keys

    def test_full_replacement(self, tmp_path):
        p = write(tmp_path, "full.yaml", {"title": "Mini FSD", "sections": [
            {"key": "intro", "title": "Intro", "required": True,
             "children": [{"key": "scope", "title": "Scope", "diagrams": [{"id": "D1", "type": "context", "title": "Ctx"}]}]},
            {"key": "rules", "title": "Rules"}]})
        toc = docgen.load_toc(p)
        assert toc.title == "Mini FSD" and toc.keys() == ["intro", "scope", "rules"]
        assert [e["number"] for e in toc.flat()] == ["1", "1.1", "2"]

    def test_add_as_child_of_parent(self, tmp_path):
        p = write(tmp_path, "t.yaml", {"extends": "default", "add": [
            {"parent": "scope", "section": {"key": "scope_detail", "title": "Scope Detail"}}]})
        flat = {e["key"]: e for e in docgen.load_toc(p).flat()}
        assert flat["scope_detail"]["parent"] == "scope" and flat["scope_detail"]["number"] == "2.2.1"

    def test_remove_drops_children_too(self, tmp_path):
        p = write(tmp_path, "t.yaml", {"extends": "default", "remove": ["document_control"]})
        keys = docgen.load_toc(p).keys()
        assert "document_control" not in keys and "revision_history" not in keys

    def test_override_diagrams(self, tmp_path):
        p = write(tmp_path, "t.yaml", {"extends": "default", "override": {
            "scope": {"diagrams": [{"id": "DG-90", "type": "context", "title": "Scope map"}]}}})
        assert {e["key"]: e for e in docgen.load_toc(p).flat()}["scope"]["diagrams"][0]["id"] == "DG-90"

    @pytest.mark.parametrize("data,match", [
        ({"extends": "default", "override": {"nope": {"title": "x"}}}, "unknown section key 'nope'"),
        ({"extends": "default", "override": {"scope": {"key": "x"}}}, "cannot change"),
        ({"extends": "default", "override": {"scope": "text"}}, "expected a mapping of fields"),
        ({"extends": "default", "remove": ["nope"]}, "remove: unknown section key"),
        ({"extends": "default", "add": [{"after": "nope", "section": {"key": "a", "title": "A"}}]}, "unknown 'after' key"),
        ({"extends": "default", "add": [{"parent": "nope", "section": {"key": "a", "title": "A"}}]}, "unknown 'parent' key"),
        ({"extends": "default", "add": [{"section": {"key": "a", "title": "A"}}]}, "exactly one of"),
        ({"extends": "default", "add": [{"after": "scope", "parent": "scope", "section": {"key": "a", "title": "A"}}]}, "exactly one of"),
        ({"extends": "default", "add": [{"after": "scope", "section": {"key": "purpose", "title": "Dup"}}]}, "duplicate section key 'purpose'"),
        ({"extends": "other"}, "'extends' must be 'default'"),
        ({"title": "no sections"}, "needs either 'sections'"),
        ({"sections": [{"key": "Bad Key", "title": "x"}]}, "snake_case"),
        ({"sections": [{"key": "a", "title": ""}]}, "'title' is required"),
        ({"sections": [{"key": "a", "title": "A", "required": "yes"}]}, "'required' must be true or false"),
        ({"sections": [{"key": "a", "title": "A", "diagrams": [{"id": "D"}]}]}, "each diagram needs id, type and title"),
        ({"sections": [{"key": "a", "title": "A"}, {"key": "a", "title": "B"}]}, "duplicate section key 'a'"),
        ({"sections": [{"key": "a", "title": "A", "diagrams": [{"id": "D", "type": "t", "title": "x"}]},
                       {"key": "b", "title": "B", "diagrams": [{"id": "D", "type": "t", "title": "y"}]}]}, "duplicate diagram id"),
        ({"sections": "text"}, "expected a list of sections"),
    ])
    def test_invalid_templates_are_rejected(self, tmp_path, data, match):
        with pytest.raises(docgen.TocError, match=match):
            docgen.load_toc(write(tmp_path, "bad.yaml", data))

    def test_missing_template_file(self, tmp_path):
        with pytest.raises(docgen.TocError, match="TOC template not found"):
            docgen.load_toc(tmp_path / "nope.yaml")

    def test_invalid_yaml(self, tmp_path):
        with pytest.raises(docgen.TocError, match="invalid YAML"):
            docgen.load_toc(write(tmp_path, "bad.yaml", "sections: [unclosed"))


# ---------- rendering ----------

class TestRender:
    def test_tree_shows_numbers_keys_required_marker_and_diagrams(self):
        text = docgen.render_toc(docgen.load_toc())
        assert "40 sections" in text and "6 recommended diagrams" in text
        assert "1  Document Control  [document_control] *" in text
        assert "  1.1  Revision History  [revision_history] *" in text
        assert "diagram DG-02: End-to-end process flow (process_flow)" in text
        assert "[security_access]\n" in text  # optional: no star

    def test_keys_format(self):
        lines = docgen.render_toc(docgen.load_toc(), "keys").splitlines()
        assert lines[0] == "document_control" and len(lines) == 40

    def test_json_format(self):
        data = json.loads(docgen.render_toc(docgen.load_toc(), "json"))
        assert data["document_type"] == "FSD" and data["summary"] == {
            "sections": 40, "required": data["summary"]["required"], "recommended_diagrams": 6}
        assert data["sections"][1]["key"] == "revision_history"

    def test_table_format(self):
        text = docgen.render_toc(docgen.load_toc(), "table")
        assert text.splitlines()[0] == "| No. | Key | Title | Required | Recommended diagrams |"
        assert "DG-01 (context)" in text

    def test_required_only(self):
        toc = docgen.load_toc()
        keys = docgen.render_toc(toc, "keys", required_only=True).splitlines()
        assert "security_access" not in keys and "scope" in keys
        assert len(keys) == sum(1 for e in toc.flat() if e["required"])


# ---------- CLI ----------

class TestCli:
    def test_toc_command(self, capsys):
        assert docgen.main(["toc"]) == 0
        assert "Functional Specification Document (FSD)" in capsys.readouterr().out

    def test_toc_with_template_and_format(self, capsys):
        assert docgen.main(["toc", "--template", str(OVERRIDE_EXAMPLE), "--format", "keys"]) == 0
        out = capsys.readouterr().out.splitlines()
        assert "training_support" in out and "glossary" not in out

    def test_toc_bad_template_exits_2(self, tmp_path, capsys):
        assert docgen.main(["toc", "--template", str(tmp_path / "nope.yaml")]) == 2
        assert "ERROR: TOC template not found" in capsys.readouterr().err

    def test_toc_unknown_doc_type_exits_2(self, capsys):
        assert docgen.main(["toc", "--doc-type", "XYZ"]) == 2

    def test_build_is_implemented_and_missing_spec_exits_2(self, tmp_path, capsys):
        assert docgen.main(["build", "--spec", str(tmp_path / "x.yaml")]) == 2
        assert "ERROR: spec not found" in capsys.readouterr().err

    def test_build_rejects_unknown_format(self, tmp_path, capsys):
        assert docgen.main(["build", "--format", "rtf", "--spec", str(tmp_path / "x.yaml")]) == 2

    def test_validate_missing_spec_exits_2(self, tmp_path, capsys):
        assert docgen.main(["validate", "--spec", str(tmp_path / "x.yaml")]) == 2
        assert "ERROR: spec not found" in capsys.readouterr().err

    def test_all_five_subcommands_registered(self, capsys):
        with pytest.raises(SystemExit):
            docgen.main(["--help"])
        out = capsys.readouterr().out
        for name in ("ingest", "toc", "init", "validate", "build"):
            assert name in out

    def test_no_command_is_an_error(self):
        with pytest.raises(SystemExit) as exc:
            docgen.main([])
        assert exc.value.code == 2

    def test_ingest_command_writes_bundle(self, mixed_dir, tmp_path, capsys):
        out = tmp_path / "out" / "bundle.md"
        assert docgen.main(["ingest", "--input-dir", str(mixed_dir), "--output", str(out)]) == 0
        text = capsys.readouterr().out
        assert out.is_file() and "CONFLICT C-01 approval_limit_usd" in text and "5 of 5 sources read" in text

    def test_ingest_command_bad_dir_exits_2(self, tmp_path, capsys):
        assert docgen.main(["ingest", "--input-dir", str(tmp_path / "nope")]) == 2
        assert "ERROR: input directory not found" in capsys.readouterr().err

    def test_ingest_prints_warnings_to_stderr(self, mixed_dir, tmp_path, capsys):
        (mixed_dir / "stories.xlsx").write_bytes(b"bad")
        assert docgen.main(["ingest", "--input-dir", str(mixed_dir), "--output", str(tmp_path / "b.md")]) == 0
        assert "WARNING:" in capsys.readouterr().err

    def test_run_as_script(self, mixed_dir, tmp_path):
        import subprocess, sys
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "docgen.py"), "ingest",
                            "--input-dir", str(mixed_dir), "--output", str(tmp_path / "b.md")],
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0 and (tmp_path / "b.md").is_file()
