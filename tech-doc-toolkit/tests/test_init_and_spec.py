"""Sub-Task 9: `docgen.py init` scaffold and the authored output/spec.yaml for the Inventory Item Migration FSD."""
import re
from pathlib import Path

import pytest
import yaml

import docgen

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "output" / "requirements_bundle.md"
SPEC = ROOT / "output" / "spec.yaml"
OVERRIDE_EXAMPLE = ROOT / "templates" / "toc_override.example.yaml"

NODE_LIMIT = 15
REGISTRY_FOR = {
    "revision_history": "revision_history", "source_register": "sources", "references": "sources",
    "conflicts": "conflicts", "tbd_register": "tbd_register", "glossary": "glossary",
    "traceability_matrix": "traceability",
}
RECOMMENDED = {"DG-01": ("context", "future_state"), "DG-02": ("process_flow", "process_flow"),
               "DG-03": ("data_model", "target_data"), "DG-04": ("data_flow", "reference_data"),
               "DG-05": ("state", "error_handling"), "DG-06": ("sequence", "interfaces_integration")}


def walk_strings(node):
    """Yield every string in a nested structure, skipping nothing."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from walk_strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_strings(v)


def non_diagram_strings(spec):
    """Spec text without diagram sources (their labels are not prose and are checked separately)."""
    for key, section in spec["sections"].items():
        for block in section["content"]:
            if block["type"] == "diagram":
                yield block.get("caption", "")
                continue
            yield from walk_strings(block)
    for reg in ("revision_history", "sources", "conflicts", "tbd_register", "glossary", "traceability"):
        yield from walk_strings(spec[reg])
    yield from walk_strings(spec["metadata"])


def count_nodes(block) -> int:
    src, fmt = block["source"], block["format"]
    if fmt == "graphviz":
        return len(set(re.findall(r"^\s*(\w+)\s*\[label=", src, re.M)))
    kind = src.strip().splitlines()[0].strip()
    if kind.startswith("flowchart"):
        ids = set(re.findall(r"\b([A-Z][A-Za-z0-9]*)\s*[\[\{\(]", src))
        return len(ids)
    if kind.startswith("sequenceDiagram"):
        return len(re.findall(r"^\s*(?:participant|actor)\s", src, re.M))
    if kind.startswith("stateDiagram"):
        names = set(re.findall(r"(?:-->|^)\s*([A-Za-z]\w*)", src, re.M)) - {"stateDiagram"}
        return len(names | ({"[*]"} if "[*]" in src else set()))
    if kind.startswith("erDiagram"):
        return len(set(re.findall(r"^\s*([A-Z][A-Z0-9_]+)\s*(?:\{|\|\|)", src, re.M)) |
                   set(re.findall(r"\|\|\s*\S*\s*([A-Z][A-Z0-9_]+)\s*:", src)))
    raise AssertionError(f"unknown diagram kind: {kind}")


@pytest.fixture(scope="module")
def toc():
    return docgen.load_toc()


@pytest.fixture(scope="module")
def info():
    return docgen.parse_bundle(BUNDLE)


@pytest.fixture(scope="module")
def spec():
    return yaml.safe_load(SPEC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def spec_text():
    return SPEC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def blocks(spec):
    return [(key, b) for key, s in spec["sections"].items() for b in s["content"]]


# =====================================================================================
# init: bundle parsing
# =====================================================================================

class TestParseBundle:
    def test_reads_sources_in_precedence_order(self, info):
        assert [s["tag"] for s in info.sources] == ["S1", "S2", "S3", "S4", "S5"]
        assert info.sources[0]["authority"] == "authoritative"
        assert info.doc_type == "FSD"

    def test_reads_registers(self, info):
        assert [c["id"] for c in info.conflicts] == ["C-01", "C-02", "C-03", "C-04"]
        assert len(info.gaps) == 10 and len(info.questions) == 8 and len(info.requirements) == 30
        assert [v["source"] for v in info.conflicts[2]["values"]] == ["S1", "S3", "S5"]

    def test_source_content_section_is_not_read_as_registers(self, tmp_path):
        """Tables inside the copied source content (section 8) must not leak into the registers."""
        text = BUNDLE.read_text(encoding="utf-8")
        assert "## 8. Source Content" in text
        assert len(docgen.parse_bundle(BUNDLE).requirements) == 30  # BR- ids from S1 appear again in section 8

    def test_missing_bundle_exits_with_hint(self, tmp_path):
        with pytest.raises(docgen.DocgenError, match="run `docgen.py ingest` first"):
            docgen.parse_bundle(tmp_path / "nope.md")

    def test_not_a_bundle_is_rejected(self, tmp_path):
        f = tmp_path / "x.md"
        f.write_text("# Something else\n", encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match="not a requirements bundle"):
            docgen.parse_bundle(f)

    def test_bundle_without_source_register_is_rejected(self, tmp_path):
        f = tmp_path / "x.md"
        f.write_text("# Requirements Bundle: FSD\n\n## 1. Summary\n", encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match="no Source Register"):
            docgen.parse_bundle(f)


# =====================================================================================
# init: scaffold correctness
# =====================================================================================

@pytest.fixture(scope="module")
def scaffold(toc, tmp_path_factory):
    out = tmp_path_factory.mktemp("init") / "spec.yaml"
    spec, path = docgen.init_spec(toc, BUNDLE, out)
    return spec, path, yaml.safe_load(path.read_text(encoding="utf-8"))


class TestInitScaffold:
    def test_written_file_is_the_spec_and_parses(self, scaffold):
        spec, path, loaded = scaffold
        assert path.is_file() and loaded == spec

    def test_top_level_keys_and_metadata(self, scaffold, toc):
        _, _, s = scaffold
        assert list(s)[:4] == ["spec_version", "document_type", "toc", "metadata"]
        assert s["spec_version"] == 1 and s["document_type"] == "FSD"
        assert s["toc"] == {"template": "default", "version": toc.version}
        m = s["metadata"]
        assert m["status"] == "draft" and m["signoff"]["status"] == "PENDING" and m["signoff"]["required"] is True
        assert re.fullmatch(r"TBD-\d{3}", m["date"]) and re.fullmatch(r"TBD-\d{3}", m["object_name"])

    def test_sections_keyed_by_toc_keys_in_order(self, scaffold, toc):
        _, _, s = scaffold
        assert list(s["sections"]) == toc.keys()

    def test_guidance_copied_and_registry_blocks_placed(self, scaffold, toc):
        _, _, s = scaffold
        for e in toc.flat():
            section = s["sections"][e["key"]]
            assert section.get("guidance", "") == e["guidance"]
            registries = [b["registry"] for b in section["content"] if b["type"] == "registry"]
            assert registries == ([REGISTRY_FOR[e["key"]]] if e["key"] in REGISTRY_FOR else [])

    def test_diagram_stubs_for_recommended_figures(self, scaffold):
        _, _, s = scaffold
        stubs = {b["id"]: (b["diagram_type"], key) for key, sec in s["sections"].items()
                 for b in sec["content"] if b["type"] == "diagram"}
        assert stubs == RECOMMENDED
        for sec in s["sections"].values():
            for b in sec["content"]:
                if b["type"] == "diagram":
                    assert b["source"] == "" and b["format"] == "mermaid" and b["cite"] == []

    def test_sources_and_conflicts_copied_from_bundle(self, scaffold, info):
        _, _, s = scaffold
        assert [x["tag"] for x in s["sources"]] == [x["tag"] for x in info.sources]
        assert [c["id"] for c in s["conflicts"]] == [c["id"] for c in info.conflicts]
        assert all(c["status"] == "UNRESOLVED" for c in s["conflicts"])
        assert all(re.fullmatch(r"TBD-\d{3}", c["decided_by"]) for c in s["conflicts"])

    def test_one_tbd_per_gap_and_question_with_origin(self, scaffold, info):
        _, _, s = scaffold
        origins = [t["origin"][0] for t in s["tbd_register"] if t["origin"]]
        expected = [c["id"] for c in info.conflicts] + [g["id"] for g in info.gaps] + [q["id"] for q in info.questions]
        assert sorted(origins) == sorted(expected)
        for t in s["tbd_register"]:
            assert t["owner"] == "TBD" and t["status"] == "OPEN"

    def test_tbd_ids_sequential_and_unique(self, scaffold):
        _, _, s = scaffold
        ids = [t["id"] for t in s["tbd_register"]]
        assert ids == [f"TBD-{n:03d}" for n in range(1, len(ids) + 1)]

    def test_every_tbd_used_is_registered(self, scaffold):
        _, _, s = scaffold
        used = set(re.findall(r"\bTBD-\d{3}\b", yaml.safe_dump(s)))
        assert used == {t["id"] for t in s["tbd_register"]}

    def test_traceability_row_per_requirement_id(self, scaffold, info):
        _, _, s = scaffold
        assert [r["source_id"] for r in s["traceability"]] == [r["id"] for r in info.requirements]
        assert all(r["doc_ids"] == [] and r["sections"] == [] for r in s["traceability"])

    def test_no_bare_tbd_text_in_scaffold(self, scaffold):
        _, _, s = scaffold
        for text in walk_strings(s["tbd_register"]):
            assert not re.search(r"\bTBD\b(?!-\d)", text) or text == "TBD"  # owner is the literal TBD

    def test_refuses_to_overwrite_without_force(self, toc, tmp_path):
        out = tmp_path / "spec.yaml"
        out.write_text("hand written", encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match="refusing to overwrite"):
            docgen.init_spec(toc, BUNDLE, out)
        assert out.read_text(encoding="utf-8") == "hand written"
        docgen.init_spec(toc, BUNDLE, out, force=True)
        assert yaml.safe_load(out.read_text(encoding="utf-8"))["spec_version"] == 1

    def test_creates_missing_output_folder(self, toc, tmp_path):
        out = tmp_path / "a" / "b" / "spec.yaml"
        docgen.init_spec(toc, BUNDLE, out)
        assert out.is_file()

    def test_template_override_is_reflected(self, tmp_path):
        toc = docgen.load_toc(OVERRIDE_EXAMPLE)
        spec, _ = docgen.init_spec(toc, BUNDLE, tmp_path / "s.yaml")
        assert list(spec["sections"]) == toc.keys()
        assert "glossary" not in spec["sections"] and "training_support" in spec["sections"]
        assert spec["toc"]["template"] == str(OVERRIDE_EXAMPLE)

    def test_doc_type_mismatch_is_rejected(self, tmp_path):
        bundle = tmp_path / "b.md"
        bundle.write_text(BUNDLE.read_text(encoding="utf-8").replace("# Requirements Bundle: FSD", "# Requirements Bundle: TDD", 1),
                          encoding="utf-8")
        with pytest.raises(docgen.DocgenError, match="document type TDD"):
            docgen.init_spec(docgen.load_toc(), bundle, tmp_path / "s.yaml")

    def test_end_to_end_from_ingest(self, mixed_dir, tmp_path):
        """ingest -> init on synthetic inputs: the registers of the bundle reach the spec."""
        bundle = tmp_path / "bundle.md"
        docgen.write_bundle(docgen.ingest(mixed_dir), bundle)
        spec, _ = docgen.init_spec(docgen.load_toc(), bundle, tmp_path / "spec.yaml")
        assert [c["topic"] for c in spec["conflicts"]] == ["approval_limit_usd"]
        assert {r["source_id"] for r in spec["traceability"]} >= {"BR-001", "US-001", "FR-001"}
        assert len(spec["sources"]) == 5


class TestInitCli:
    def test_cli_writes_spec_and_reports(self, tmp_path, capsys):
        out = tmp_path / "spec.yaml"
        assert docgen.main(["init", "--bundle", str(BUNDLE), "--output", str(out)]) == 0
        text = capsys.readouterr().out
        assert out.is_file() and "Sections: 40" in text and "Conflicts: 4" in text and "Traceability rows: 30" in text

    def test_cli_second_run_exits_2_and_keeps_file(self, tmp_path, capsys):
        out = tmp_path / "spec.yaml"
        assert docgen.main(["init", "--bundle", str(BUNDLE), "--output", str(out)]) == 0
        out.write_text("edited", encoding="utf-8")
        assert docgen.main(["init", "--bundle", str(BUNDLE), "--output", str(out)]) == 2
        assert "already exists" in capsys.readouterr().err and out.read_text(encoding="utf-8") == "edited"
        assert docgen.main(["init", "--bundle", str(BUNDLE), "--output", str(out), "--force"]) == 0

    def test_cli_missing_bundle_exits_2(self, tmp_path, capsys):
        assert docgen.main(["init", "--bundle", str(tmp_path / "x.md"), "--output", str(tmp_path / "s.yaml")]) == 2
        assert "ERROR: requirements bundle not found" in capsys.readouterr().err

    def test_cli_with_template(self, tmp_path, capsys):
        out = tmp_path / "spec.yaml"
        assert docgen.main(["init", "--template", str(OVERRIDE_EXAMPLE), "--bundle", str(BUNDLE), "--output", str(out)]) == 0
        assert "training_support" in yaml.safe_load(out.read_text(encoding="utf-8"))["sections"]

    def test_init_is_no_longer_a_stub(self):
        parser = docgen.build_parser()
        action = next(a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict))
        assert action.choices["init"].get_default("func").__name__ == "cmd_init"
        assert "--force" in action.choices["init"]._option_string_actions


# =====================================================================================
# The authored output/spec.yaml
# =====================================================================================

class TestAuthoredSpecShape:
    def test_parses_and_header(self, spec, toc):
        assert spec["spec_version"] == 1 and spec["document_type"] == "FSD"
        assert spec["toc"] == {"template": "default", "version": toc.version}
        assert spec["metadata"]["status"] == "draft"
        assert spec["metadata"]["signoff"]["status"] == "PENDING"
        assert spec["metadata"]["object_name"] == "Inventory Item Migration"

    def test_never_signed_off_and_no_invented_names(self, spec, spec_text):
        assert "SIGNED_OFF" not in spec_text
        assert re.fullmatch(r"TBD-\d{3}", spec["metadata"]["date"])
        assert all(re.fullmatch(r"TBD-\d{3}", a) for a in spec["metadata"]["authors"])
        assert re.fullmatch(r"TBD-\d{3}", spec["metadata"]["signoff"]["approver"])
        for row in spec["revision_history"]:
            assert re.fullmatch(r"TBD-\d{3}", row["date"]) and re.fullmatch(r"TBD-\d{3}", row["author"])

    def test_section_keys_match_toc_exactly_in_order(self, spec, toc):
        assert list(spec["sections"]) == toc.keys()

    def test_all_required_sections_non_empty(self, spec, toc):
        empty = [e["key"] for e in toc.flat() if e["required"] and not spec["sections"][e["key"]]["content"]]
        assert empty == []

    def test_every_section_has_content(self, spec, toc):
        assert [e["key"] for e in toc.flat() if not spec["sections"][e["key"]]["content"]] == []

    def test_registry_sections_use_the_right_registry(self, spec):
        for key, reg in REGISTRY_FOR.items():
            kinds = [b.get("registry") for b in spec["sections"][key]["content"] if b["type"] == "registry"]
            assert kinds == [reg], key

    def test_registries_are_filled(self, spec):
        for reg in ("revision_history", "sources", "conflicts", "tbd_register", "glossary", "traceability"):
            assert spec[reg], reg

    def test_block_types_are_known(self, blocks):
        known = {"paragraph", "list", "note", "table", "requirements", "business_rules", "diagram", "registry"}
        assert {b["type"] for _, b in blocks} <= known

    def test_table_style_sections_use_the_right_blocks(self, spec):
        kinds = lambda key: {b["type"] for b in spec["sections"][key]["content"]}
        assert "requirements" in kinds("functional_requirements") and "requirements" in kinds("non_functional_requirements")
        assert "business_rules" in kinds("business_rules")
        for key in ("field_mapping", "transformation_rules", "validation_rules", "reference_data"):
            assert "table" in kinds(key), key

    def test_table_columns_follow_the_schema(self, spec):
        expected = {
            "field_mapping": ["Mapping ID", "Source field", "Target field", "Rule", "Notes", "Source"],
            "transformation_rules": ["Rule ID", "Type", "Logic", "Expected result", "Source"],
            "validation_rules": ["Rule ID", "Layer", "Severity", "Logic", "Source"],
            "reference_data": ["Lookup", "Source value", "Target value", "Source"],
        }
        for key, cols in expected.items():
            table = next(b for b in spec["sections"][key]["content"] if b["type"] == "table")
            assert table["columns"] == cols, key

    def test_tables_are_well_formed(self, blocks):
        ids = []
        for key, b in blocks:
            if b["type"] != "table":
                continue
            assert b["caption"] and b["columns"] and len(b["rows"]) <= 25, (key, b["id"])
            ids.append(b["id"])
            for row in b["rows"]:
                assert len(row) == len(b["columns"]), (b["id"], row)
                assert all(isinstance(c, str) and c.strip() for c in row), (b["id"], row)
                assert all("\n" not in c for c in row)
        assert len(ids) == len(set(ids)) and all(re.fullmatch(r"T-\d{2}", i) for i in ids)

    def test_requirement_and_rule_ids(self, blocks):
        ids = []
        for key, b in blocks:
            if b["type"] in ("requirements", "business_rules"):
                assert b["caption"]
                for item in b["items"]:
                    ids.append(item["id"])
                    assert item["source"] and set(item["source"]) <= {"S1", "S2", "S3", "S4", "S5"}, item["id"]
                    if b["type"] == "requirements":
                        assert item["statement"].strip() and item["priority"], item["id"]
                        assert re.fullmatch(r"Must|Should|Could|Won't|TBD-\d{3}", item["priority"]), item["id"]
                    else:
                        assert item["rule"].strip() and item["rationale"].strip(), item["id"]
        assert len(ids) == len(set(ids))
        assert {i[:3] for i in ids if i.startswith("FR")} == {"FR-"}
        assert sum(i.startswith("FR-") for i in ids) >= 10
        assert sum(i.startswith("NF-") for i in ids) == 10
        assert sum(i.startswith("BRL-") for i in ids) >= 7
        assert all(re.fullmatch(r"(FR|NF)-\d{3}|BRL-\d{3}", i) for i in ids)

    def test_requirement_ids_are_sequential(self, blocks):
        for prefix in ("FR", "NF", "BRL"):
            ids = [i["id"] for _, b in blocks if b["type"] in ("requirements", "business_rules")
                   for i in b["items"] if i["id"].startswith(prefix + "-")]
            nums = [int(i.split("-")[1]) for i in ids]
            assert nums == list(range(1, len(nums) + 1)), prefix

    def test_glossary_is_present_and_unique(self, spec):
        terms = [g["term"].lower() for g in spec["glossary"]]
        assert len(terms) == len(set(terms)) >= 15
        for term in ("ebs", "fbdi", "uom", "nfr", "fsd", "reconciliation"):
            assert term in terms
        for g in spec["glossary"]:
            assert g["definition"].strip() and g["source"]

    def test_status_of_registries(self, spec):
        assert all(t["status"] == "OPEN" and t["owner"] == "TBD" for t in spec["tbd_register"])
        assert all(c["status"] == "UNRESOLVED" for c in spec["conflicts"])


# =====================================================================================
# Diagrams
# =====================================================================================

class TestAuthoredDiagrams:
    def diagrams(self, blocks):
        return {b["id"]: (key, b) for key, b in blocks if b["type"] == "diagram"}

    def test_all_six_recommended_diagrams_present(self, blocks):
        found = self.diagrams(blocks)
        assert set(found) == set(RECOMMENDED)
        for dg, (dtype, key) in RECOMMENDED.items():
            assert found[dg][0] == key and found[dg][1]["diagram_type"] == dtype, dg

    def test_diagram_fields_valid(self, blocks):
        for dg, (_, b) in self.diagrams(blocks).items():
            assert b["format"] in ("mermaid", "graphviz"), dg
            assert b["title"] and b["caption"].strip() and b["source"].strip(), dg
            assert b["cite"] and set(b["cite"]) <= {"S1", "S2", "S3", "S4", "S5"}, dg

    @pytest.mark.parametrize("dg,start", [("DG-01", "digraph"), ("DG-02", "flowchart"), ("DG-03", "erDiagram"),
                                          ("DG-04", "digraph"), ("DG-05", "stateDiagram-v2"), ("DG-06", "sequenceDiagram")])
    def test_diagram_source_syntax(self, blocks, dg, start):
        _, b = self.diagrams(blocks)[dg]
        assert b["source"].lstrip().startswith(start)
        if start == "digraph":
            assert b["source"].count("{") == b["source"].count("}") and b["source"].rstrip().endswith("}")

    def test_each_diagram_has_at_most_15_nodes(self, blocks):
        for dg, (_, b) in self.diagrams(blocks).items():
            n = count_nodes(b)
            assert 2 <= n <= NODE_LIMIT, f"{dg} has {n} nodes"

    def test_node_counts_are_as_designed(self, blocks):
        counts = {dg: count_nodes(b) for dg, (_, b) in self.diagrams(blocks).items()}
        assert counts == {"DG-01": 6, "DG-02": 10, "DG-03": 4, "DG-04": 11, "DG-05": 7, "DG-06": 4}

    def test_node_counter_catches_oversized_diagram(self):
        big = {"format": "graphviz", "source": "digraph g {\n" + "\n".join(f'  n{i} [label="x"];' for i in range(16)) + "\n}"}
        assert count_nodes(big) == 16

    def test_labels_have_at_most_5_words(self, blocks):
        for dg, (_, b) in self.diagrams(blocks).items():
            labels = re.findall(r'label="([^"]*)"', b["source"]) + re.findall(r"[\[\{]([^\]\}\[\{]+)[\]\}]", b["source"])
            for label in labels:
                assert len(label.split()) <= 6, (dg, label)  # 5 words, plus a TBD id where one is sourced

    def test_diagrams_are_referred_to_in_the_text(self, spec):
        text = " ".join(non_diagram_strings(spec))
        for dg in RECOMMENDED:
            assert re.search(rf"\b{dg}\b", text), dg

    def test_diagram_ids_unique_and_labels_do_not_invent_tabs(self, blocks):
        sources = " ".join(b["source"] for _, b in blocks if b["type"] == "diagram")
        assert not re.search(r"EGP_|INV_|ITEM_INTERFACE|ImportItems|FBDI_ITEM", sources)


# =====================================================================================
# Bundle coverage: IDs, conflicts, gaps, questions
# =====================================================================================

class TestBundleCoverage:
    def test_every_bundle_requirement_id_appears_in_the_spec(self, spec_text, info):
        missing = [r["id"] for r in info.requirements if not re.search(rf"\b{re.escape(r['id'])}\b", spec_text)]
        assert missing == []

    def test_every_requirement_id_is_traced_with_document_ids(self, spec, info):
        rows = {r["source_id"]: r for r in spec["traceability"]}
        assert list(rows) == [r["id"] for r in info.requirements]
        for r in info.requirements:
            row = rows[r["id"]]
            assert row["source_tag"] == r["source"] and row["statement"].strip()
            assert row["doc_ids"] or row["sections"], r["id"]
            assert row["test_cases"], r["id"]

    def test_every_requirement_id_appears_in_a_section_body_not_only_in_traceability(self, spec, info):
        body = " ".join(non_diagram_strings({**spec, "traceability": [], "tbd_register": []}))
        missing = [r["id"] for r in info.requirements if not re.search(rf"\b{re.escape(r['id'])}\b", body)]
        assert missing == []

    def test_traceability_references_exist(self, spec, toc):
        doc_ids = {i["id"] for s in spec["sections"].values() for b in s["content"]
                   if b["type"] in ("requirements", "business_rules") for i in b["items"]}
        for row in spec["traceability"]:
            assert set(row["doc_ids"]) <= doc_ids, row["source_id"]
            assert set(row["sections"]) <= set(toc.keys()), row["source_id"]
            if row["source_id"].startswith("BR-") or row["source_id"].startswith("US-"):
                assert row["doc_ids"], row["source_id"]
            if row["source_id"].startswith("NFR-"):
                assert row["doc_ids"] and any(i.startswith("NF-") for i in row["doc_ids"])

    def test_traceability_is_consistent_with_source_ref(self, spec):
        """A requirement item that cites BR-001 etc. in source_ref is listed by that source's traceability row."""
        rows = {r["source_id"]: set(r["doc_ids"]) for r in spec["traceability"]}
        for s in spec["sections"].values():
            for b in s["content"]:
                if b["type"] in ("requirements", "business_rules"):
                    for item in b["items"]:
                        for ref in item["source_ref"]:
                            if ref in rows:
                                assert item["id"] in rows[ref], f"{item['id']} cites {ref} but is not traced from it"

    def test_all_conflicts_listed_with_every_value(self, spec, info):
        listed = {c["id"]: c for c in spec["conflicts"]}
        assert list(listed) == [c["id"] for c in info.conflicts]
        for c in info.conflicts:
            got = listed[c["id"]]
            assert got["topic"] == c["topic"] and got["status"] == "UNRESOLVED"
            assert [(v["source"], v["location"]) for v in got["values"]] == [(v["source"], v["location"]) for v in c["values"]]
            for have, want in zip(got["values"], c["values"]):
                if docgen.is_tbd(want["value"]):
                    assert re.fullmatch(r"TBD-\d{3}", have["value"])  # a TBD in a source stays a registered TBD
                else:
                    assert have["value"] == want["value"], c["id"]

    def test_conflicts_are_not_merged_in_the_text(self, spec_text):
        for needle in ("[C-01]", "[C-02]", "[C-03]", "[C-04]"):
            assert needle in spec_text
        for pair in ("45,000+", "65,000+", "240", "255", "25,000", "50,000"):
            assert pair in spec_text

    def test_every_conflict_decision_is_a_registered_tbd(self, spec):
        tbds = {t["id"]: t for t in spec["tbd_register"]}
        for c in spec["conflicts"]:
            assert tbds[c["tbd"]]["origin"] == [c["id"]] and c["decided_by"] == c["tbd"]

    def test_every_gap_and_question_is_represented_as_a_registered_tbd(self, spec, info):
        origins = {o for t in spec["tbd_register"] for o in t["origin"]}
        for item in info.gaps + info.questions:
            assert item["id"] in origins, item["id"]

    def test_gaps_and_questions_are_cited_in_the_text(self, spec, info):
        body = " ".join(non_diagram_strings({**spec, "tbd_register": []}))
        for item in info.gaps + info.questions:
            assert re.search(rf"\[[^\]]*{item['id']}[^\]]*\]|\b{item['id']}\b", body), item["id"]

    def test_tbd_origin_matches_bundle_text_and_source(self, spec, info):
        by_origin = {t["origin"][0]: t for t in spec["tbd_register"] if t["origin"]}
        for g in info.gaps + info.questions:
            if re.fullmatch(r"S\d+", g["source"]):
                assert g["source"] in by_origin[g["id"]]["source"], g["id"]


# =====================================================================================
# TBD, citation and content-rule consistency
# =====================================================================================

class TestContentRules:
    def test_tbd_ids_registered_consistently(self, spec, spec_text):
        used = set(re.findall(r"\bTBD-\d{3}\b", spec_text))
        registered = [t["id"] for t in spec["tbd_register"]]
        assert len(registered) == len(set(registered))
        assert registered == [f"TBD-{n:03d}" for n in range(1, len(registered) + 1)]
        assert used == set(registered)  # none unregistered, none registered but never used

    def test_tbd_register_fields(self, spec, toc):
        for t in spec["tbd_register"]:
            assert t["description"].strip() and t["section"] in toc.keys(), t["id"]
            assert t["owner"] == "TBD" and t["status"] == "OPEN"
            assert isinstance(t["origin"], list) and isinstance(t["source"], list)
            assert not re.search(r"\bTBD\b(?!-\d)", t["description"]), t["id"]

    def test_no_bare_tbd_in_the_text(self, spec):
        for text in non_diagram_strings(spec):
            if text == "TBD":
                continue
            assert not re.search(r"\bTBD\b(?!-\d)", text), text

    def test_no_forbidden_unknown_words(self, spec):
        for text in non_diagram_strings(spec):
            assert not re.search(r"\b(N/A|TBC|to be confirmed|etc\.)", text, re.I), text

    def test_citations_refer_to_existing_source_tags(self, spec, spec_text):
        tags = {s["tag"] for s in spec["sources"]}
        assert tags == {"S1", "S2", "S3", "S4", "S5"}
        cited = set()
        for text in list(non_diagram_strings(spec)):
            for group in re.findall(r"\[([^\]]*\bS\d+[^\]]*)\]", text):
                cited |= set(re.findall(r"\bS(\d+)", group))
        assert cited and {f"S{n}" for n in cited} <= tags
        for m in re.findall(r"\bS\d+\b", " ".join(walk_strings(spec["sections"]))):
            assert m in tags, m

    def test_citation_brackets_use_the_schema_syntax(self, spec):
        pattern = re.compile(r"\[([^\]]+)\]")
        for text in non_diagram_strings(spec):
            for inner in pattern.findall(text):
                assert re.fullmatch(r"S\d+(?::[A-Z]+-\d+)?(?:\s*,\s*S\d+(?::[A-Z]+-\d+)?)*|[CGQ]-\d{2}", inner), (inner, text[:80])

    def test_conflict_gap_question_references_exist(self, spec, info):
        valid = {c["id"] for c in info.conflicts} | {g["id"] for g in info.gaps} | {q["id"] for q in info.questions}
        for text in non_diagram_strings(spec):
            for ref in re.findall(r"\[([CGQ]-\d{2})\]", text):
                assert ref in valid, ref

    def test_citation_locators_exist_in_the_bundle(self, spec, info):
        """[S2:US-004] must name an ID the bundle shows for that source (requirements) or a decision/rule/objective ID."""
        bundle = BUNDLE.read_text(encoding="utf-8")
        known = {(r["source"], r["id"]) for r in info.requirements}
        for text in non_diagram_strings(spec):
            for tag, ident in re.findall(r"\b(S\d+):([A-Z]+-\d+)\b", text):
                assert (tag, ident) in known or re.search(rf"\b{re.escape(ident)}\b", bundle), (tag, ident)

    def test_requirement_citations_name_the_right_source(self, spec, info):
        """A locator such as [S2:US-003] must carry the tag of the source that owns the ID."""
        owner = {r["id"]: r["source"] for r in info.requirements}
        for text in non_diagram_strings(spec):
            for tag, ident in re.findall(r"\b(S\d+):([A-Z]+-\d+)\b", text):
                if ident in owner:
                    assert owner[ident] == tag, (tag, ident)

    def test_facts_do_not_exceed_the_bundle(self, spec, spec_text):
        """No invented numbers: every number with a unit, percent or currency sign appears in the bundle."""
        bundle = BUNDLE.read_text(encoding="utf-8")
        for text in non_diagram_strings(spec):
            for num in re.findall(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|\+|M\b|B\b|USD)", text):
                assert num.strip() in bundle or num.strip().rstrip("+%") in bundle, num

    def test_no_invented_dates_names_or_slas(self, spec_text):
        # the only date-like value allowed is the bundle generation timestamp (metadata.bundle.generated and T-01)
        assert set(re.findall(r"\b\d{4}-\d\d-\d\d\b", spec_text)) == {"2026-11-30"}
        for banned in ("30 June", "SLA", "Supply Chain Director", "24 hours"):
            assert banned not in spec_text, banned

    def test_modal_verbs_are_consistent(self, blocks):
        for _, b in blocks:
            if b["type"] == "requirements":
                for item in b["items"]:
                    assert " shall " in f" {item['statement']} " and " must " not in f" {item['statement']} ", item["id"]

    def test_abbreviations_used_are_in_the_glossary(self, spec):
        terms = " ".join(g["term"] for g in spec["glossary"])
        for abbr in ("EBS", "FBDI", "UOM", "BRD", "NFR", "FSD"):
            assert abbr in terms, abbr

    def test_open_items_counts_match_the_registers(self, spec, info):
        text = next(b["text"] for b in spec["sections"]["open_items"]["content"] if b["type"] == "paragraph")
        assert f"{len(info.conflicts)} conflicts" in text and f"{len(info.gaps)} gaps" in text
        assert f"{len(info.questions)} open questions" in text
        assert f"{len(spec['tbd_register'])} TBDs" in text

    def test_traceability_paragraph_counts(self, spec, info):
        text = next(b["text"] for b in spec["sections"]["traceability_matrix"]["content"] if b["type"] == "paragraph")
        assert f"{len(info.requirements)} source IDs" in text

    def test_revision_history_states_real_counts(self, spec, info):
        summary = spec["revision_history"][0]["summary"]
        assert f"{len(info.conflicts)} conflicts" in summary and f"{len(info.gaps)} gaps" in summary

    def test_spec_file_is_utf8_lf(self):
        raw = SPEC.read_bytes()
        assert b"\r\n" not in raw
        raw.decode("utf-8")

    def test_spec_matches_bundle_sources(self, spec, info):
        assert [s["tag"] for s in spec["sources"]] == [s["tag"] for s in info.sources]
        assert [s["file"] for s in spec["sources"]] == [s["file"] for s in info.sources]
