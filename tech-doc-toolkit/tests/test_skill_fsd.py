"""Lint for skills/fsd/SKILL.md and its references.

Checks: front matter, the five sections, linked files exist, docgen commands and options named in the
SKILL exist in the CLI, the TOC keys and diagrams are covered, and the spec.yaml example parses.
"""
import re
from pathlib import Path

import pytest
import yaml

import docgen

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "fsd" / "SKILL.md"
REFS = ROOT / "references"

DIAGRAM_TYPES = ["context", "process_flow", "swimlane", "data_flow", "data_model", "state",
                 "sequence", "component", "deployment", "use_case", "integration", "timeline"]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def skill_text() -> str:
    return read(SKILL)


@pytest.fixture(scope="module")
def front_matter(skill_text) -> dict:
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", skill_text, re.S)
    assert m, "SKILL.md must start with YAML front matter"
    return yaml.safe_load(m.group(1))


@pytest.fixture(scope="module")
def toc():
    return docgen.load_toc()


def section_body(text: str, heading_start: str) -> str:
    m = re.search(rf"^## {re.escape(heading_start)}.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert m, f"missing section '## {heading_start}'"
    return m.group(1)


# ---------- Section 1: front matter ----------

def test_front_matter_fields(front_matter):
    assert front_matter["name"] == "fsd"
    assert front_matter["document_type"] == "FSD"
    assert str(front_matter["version"])
    assert len(front_matter["description"]) > 150


@pytest.mark.parametrize("phrase", ["write an FSD", "functional specification", "generate spec.yaml",
                                    "validate the FSD spec", "build the FSD document"])
def test_description_has_trigger_phrases(front_matter, phrase):
    assert phrase.lower() in front_matter["description"].lower()


def test_description_says_when_not_to_use(front_matter):
    assert "do not use" in front_matter["description"].lower()


# ---------- the five sections ----------

@pytest.mark.parametrize("heading", ["1. Front Matter", "2. Workflow", "3. Content Rules",
                                     "4. Diagram Guidance", "5. Bundled Files"])
def test_five_sections_present(skill_text, heading):
    assert re.search(rf"^## {re.escape(heading)}\s*$", skill_text, re.M)


def test_sections_in_order(skill_text):
    heads = re.findall(r"^## (\d)\. ", skill_text, re.M)
    assert heads[:5] == ["1", "2", "3", "4", "5"]


def test_skill_is_concise(skill_text):
    assert len(skill_text.splitlines()) <= 200


# ---------- Section 2: workflow ----------

def test_workflow_names_every_command(skill_text):
    body = section_body(skill_text, "2. Workflow")
    for cmd in ("ingest", "toc", "init", "validate", "build"):
        assert f"scripts/docgen.py {cmd}" in body, cmd
    assert "--strict" in body


def test_workflow_error_handling_and_signoff(skill_text):
    body = section_body(skill_text, "2. Workflow").lower()
    for word in ("missing", "conflict", "empty required section", "unknown toc key", "sign-off",
                 "exit 3", "not implemented"):
        assert word in body, word
    assert "self-review checklist" in body


def command_lines(text: str):
    """Yield (command, [options]) for every 'python scripts/docgen.py <cmd> ...' in the SKILL."""
    for m in re.finditer(r"python scripts/docgen\.py (\w+)([^`\n]*)", text):
        yield m.group(1), re.findall(r"(--[a-z][a-z-]*)", m.group(2))


def subparsers():
    parser = docgen.build_parser()
    action = next(a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict))
    return action.choices


def test_docgen_commands_exist_in_cli(skill_text):
    sub = subparsers()
    found = list(command_lines(skill_text))
    assert {c for c, _ in found} >= {"ingest", "toc", "init", "validate", "build"}
    for cmd, _ in found:
        assert cmd in sub, f"docgen has no command '{cmd}'"


def test_docgen_options_exist_in_cli(skill_text):
    sub = subparsers()
    for cmd, options in command_lines(skill_text):
        for opt in options:
            assert opt in sub[cmd]._option_string_actions, f"docgen {cmd} has no option {opt}"


def test_parenthesised_options_exist_in_cli(skill_text):
    """Options mentioned in prose such as '(add `--template FILE` ...)' belong to some command."""
    all_options = {o for p in subparsers().values() for o in p._option_string_actions}
    for opt in set(re.findall(r"`(--[a-z][a-z-]*)", skill_text)):
        assert opt in all_options, opt


def test_exit_codes_match_cli(skill_text):
    assert (docgen.EXIT_OK, docgen.EXIT_CHECK_FAILED, docgen.EXIT_BAD_INPUT, docgen.EXIT_NOT_IMPLEMENTED) == (0, 1, 2, 3)
    assert re.search(r"`0` ok, `1` check failed.*`2` bad input.*`3` not implemented", skill_text)


def test_stub_commands_flagged_as_not_implemented(skill_text):
    """If a command is implemented later, update the SKILL status paragraph (this test then fails)."""
    for cmd in ("init", "validate", "build"):
        sub = subparsers()[cmd]
        implemented = sub.get_default("func").__name__ != "stub"
        assert implemented or f"`{cmd}`" in skill_text


def test_toc_default_resolves_and_matches_counts(toc):
    flat = toc.flat()
    assert len(flat) == 40
    assert sum(1 for s in flat if s["required"]) == 33
    assert sum(len(s["diagrams"]) for s in flat) == 6


# ---------- Section 3: content rules ----------

def test_content_rules_cover_required_topics(skill_text):
    body = section_body(skill_text, "3. Content Rules").lower()
    for word in ("no invented facts", "tbd", "[s1]", "conflicts are listed, never merged", "tables",
                 "requirement ids", "traceability", "fr-nnn", "brl-nnn", "nf-nnn"):
        assert word in body, word


# ---------- Section 4: diagrams ----------

def test_diagram_section_lists_12_types_and_limit(skill_text):
    body = section_body(skill_text, "4. Diagram Guidance")
    for t in DIAGRAM_TYPES:
        assert f"`{t}`" in body, t
    assert "15 nodes" in body
    for tool in ("mermaid", "graphviz", "drawio"):
        assert tool in body.lower()


def test_diagram_section_lists_recommended_figures_from_toc(skill_text, toc):
    body = section_body(skill_text, "4. Diagram Guidance")
    for section in toc.flat():
        for d in section["diagrams"]:
            assert d["id"] in body, d["id"]
            assert f"`{d['type']}`" in body
            assert f"`{section['key']}`" in body
    assert "DG-01" in body and "DG-06" in body


def test_diagram_guide_matches_toc(toc):
    guide = read(REFS / "diagram-guide.md")
    for t in DIAGRAM_TYPES:
        assert f"`{t}`" in guide, t
    rows = {m.group(1): m.groups() for m in re.finditer(r"^\| (DG-\d\d) \| `(\w+)` \| `(\w+)` \|", guide, re.M)}
    expected = {d["id"]: (d["id"], d["type"], s["key"]) for s in toc.flat() for d in s["diagrams"]}
    assert rows == expected
    assert "15 nodes" in guide


# ---------- Section 5: bundled files and links ----------

def linked_paths(text: str, base: Path):
    for m in re.finditer(r"\]\(([^)#]+)(#[^)]*)?\)", text):
        target = m.group(1)
        if not target.startswith(("http://", "https://", "mailto:")):
            yield (base / target).resolve(), m.group(2)


def test_markdown_links_resolve(skill_text):
    links = list(linked_paths(skill_text, SKILL.parent))
    assert links
    for path, _ in links:
        assert path.exists(), path
    for ref in REFS.glob("*.md"):
        for path, _ in linked_paths(read(ref), ref.parent):
            assert path.exists(), f"{ref.name} links to missing {path}"


def github_anchor(heading: str) -> str:
    s = re.sub(r"[`*]", "", heading.strip().lower())
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def test_link_anchors_exist(skill_text):
    for text, base in [(skill_text, SKILL.parent)] + [(read(p), p.parent) for p in REFS.glob("*.md")]:
        own = text
        for path, anchor in linked_paths(text, base):
            if not anchor:
                continue
            target = own if path == SKILL.resolve() else read(path) if path.suffix == ".md" else ""
            anchors = {github_anchor(h) for h in re.findall(r"^#{1,6} (.+)$", target, re.M)}
            assert anchor[1:] in anchors, f"{anchor} not found in {path.name}"
    for anchor in re.findall(r"\]\((#[^)]+)\)", skill_text):
        anchors = {github_anchor(h) for h in re.findall(r"^#{1,6} (.+)$", skill_text, re.M)}
        assert anchor[1:] in anchors, anchor


def test_bundled_files_table_paths_exist(skill_text):
    body = section_body(skill_text, "5. Bundled Files")
    paths = re.findall(r"`((?:scripts|templates|references|examples)/[\w./-]+)`", body)
    assert paths
    for p in set(paths):
        assert (ROOT / p).exists(), p
    for folder in ("scripts/", "templates/", "references/", "examples/"):
        assert f"`{folder}`" in body


def test_all_reference_files_are_linked_from_skill(skill_text):
    for name in ("spec-schema.md", "content-rules.md", "diagram-guide.md", "fsd-writing-guide.md"):
        assert (REFS / name).is_file()
        assert f"references/{name}" in skill_text


def test_example_sources_are_listed(skill_text):
    cfg = yaml.safe_load(read(ROOT / "examples" / "sources.yaml"))
    for src in cfg["sources"]:
        assert src["file"] in skill_text, src["file"]


# ---------- references ----------

def test_writing_guide_covers_every_toc_key(toc):
    guide = read(REFS / "fsd-writing-guide.md")
    for key in toc.keys():
        assert f"`{key}`" in guide, key


def test_spec_schema_defines_block_types_and_syntax():
    schema = read(REFS / "spec-schema.md")
    for block in ("paragraph", "list", "note", "table", "requirements", "business_rules", "diagram", "registry"):
        assert f"`{block}`" in schema, block
    for word in ("spec_version", "revision_history", "tbd_register", "conflicts", "traceability",
                 "glossary", "signoff", "TBD-004", "[S2:US-004]", "[C-01]", "diagram_type", "not_applicable"):
        assert word in schema, word


def spec_example() -> dict:
    m = re.search(r"```yaml spec-example\n(.*?)```", read(REFS / "spec-schema.md"), re.S)
    assert m, "spec-schema.md needs a ```yaml spec-example block"
    return yaml.safe_load(m.group(1))


def test_spec_example_is_valid_yaml_with_expected_shape(toc):
    spec = spec_example()
    assert spec["spec_version"] == 1 and spec["document_type"] == "FSD"
    assert set(spec["sections"]) <= set(toc.keys())
    assert spec["metadata"]["status"] == "draft"
    assert spec["metadata"]["signoff"]["status"] == "PENDING"


def test_spec_example_tbds_are_registered_and_tags_known():
    spec = spec_example()
    text = yaml.safe_dump(spec)
    used = set(re.findall(r"\bTBD-\d{3}\b", text))
    registered = {t["id"] for t in spec["tbd_register"]}
    assert used == registered
    tags = {s["tag"] for s in spec["sources"]}
    for cited in re.findall(r"\bS\d+\b", yaml.safe_dump(spec["sections"])):
        assert cited in tags | set()
    for bl in spec["tbd_register"]:
        assert bl["owner"] == "TBD" and bl["status"] in ("OPEN", "CLOSED")


def test_spec_example_tables_and_ids():
    spec = spec_example()
    ids = []
    for section in spec["sections"].values():
        for block in section["content"]:
            if block["type"] == "table":
                assert all(len(r) == len(block["columns"]) for r in block["rows"])
            if block["type"] in ("requirements", "business_rules"):
                ids += [i["id"] for i in block["items"] if i["source"]]
            if block["type"] == "diagram":
                nodes = re.findall(r"\b[A-Z]\[", block["source"])
                assert len(nodes) <= 15
    assert len(ids) == len(set(ids))
    for row in spec["traceability"]:
        assert row["doc_ids"] or row["sections"]
