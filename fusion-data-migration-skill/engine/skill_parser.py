"""Parse a migration SKILL.md into structured data.

Shared by the linter (Sub-Task 2) and by the transformer, validator, reconciler and packager
(Sub-Tasks 3 to 5), so every engine reads the same contract.

SKILL.md format
---------------
* Optional YAML front matter between two ``---`` lines at the top of the file.
* Sections are level-2 headings (``## Object``). Headings inside fenced code are ignored.
* Every fenced ``yaml`` block inside a section is parsed; the top-level keys of all blocks of
  one section are merged into ``Section.data``.
* Pipe tables inside a section are parsed into ``Section.tables``.

Usage::

    from skill_parser import load_skill
    skill = load_skill("skills/inventory-item/SKILL.md")
    rules = skill.data("Transform")["transform"]["rules"]
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

HEADING_RE = re.compile(r"^##\s+(?P<name>\S.*?)\s*$")
FENCE_RE = re.compile(r"^```(?P<lang>[A-Za-z0-9_-]*)\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass
class ParseIssue:
    message: str
    line: int = 0


@dataclass
class Table:
    line: int
    header: list[str]
    rows: list[dict[str, str]]


@dataclass
class Section:
    name: str
    line: int
    data: dict[str, Any] = field(default_factory=dict)
    block_count: int = 0
    tables: list[Table] = field(default_factory=list)


@dataclass
class SkillDoc:
    path: str
    front_matter: dict[str, Any] = field(default_factory=dict)
    has_front_matter: bool = False
    sections: dict[str, Section] = field(default_factory=dict)
    issues: list[ParseIssue] = field(default_factory=list)

    def section(self, name: str) -> Section | None:
        return self.sections.get(name)

    def data(self, name: str) -> dict[str, Any]:
        """Merged YAML data of a section, or an empty dict when the section is missing."""
        sec = self.sections.get(name)
        return sec.data if sec else {}


def _split_row(line: str) -> list[str]:
    cells = line.strip()
    if cells.startswith("|"):
        cells = cells[1:]
    if cells.endswith("|"):
        cells = cells[:-1]
    return [c.strip() for c in cells.split("|")]


def _parse_tables(lines: list[tuple[int, str]]) -> list[Table]:
    """Find pipe tables in prose lines (code fences already removed)."""
    tables: list[Table] = []
    i = 0
    while i < len(lines) - 1:
        n, line = lines[i]
        nxt = lines[i + 1][1]
        if "|" in line and TABLE_SEP_RE.match(nxt) and "|" in nxt:
            header = _split_row(line)
            rows: list[dict[str, str]] = []
            j = i + 2
            while j < len(lines) and "|" in lines[j][1] and lines[j][1].strip():
                cells = _split_row(lines[j][1])
                cells += [""] * (len(header) - len(cells))
                rows.append(dict(zip(header, cells)))
                j += 1
            tables.append(Table(line=n, header=header, rows=rows))
            i = j
        else:
            i += 1
    return tables


def parse_skill_text(text: str, path: str = "<text>") -> SkillDoc:
    doc = SkillDoc(path=path)
    raw_lines = text.splitlines()
    start = 0

    # ---- front matter
    if raw_lines and raw_lines[0].strip() == "---":
        end = next((i for i in range(1, len(raw_lines)) if raw_lines[i].strip() == "---"), None)
        if end is None:
            doc.issues.append(ParseIssue("Front matter opened with '---' but never closed", 1))
        else:
            doc.has_front_matter = True
            try:
                fm = yaml.safe_load("\n".join(raw_lines[1:end])) or {}
                if isinstance(fm, dict):
                    doc.front_matter = fm
                else:
                    doc.issues.append(ParseIssue("Front matter is not a YAML mapping", 1))
            except yaml.YAMLError as exc:
                doc.issues.append(ParseIssue(f"Front matter YAML error: {_short(exc)}", 1))
            start = end + 1

    # ---- sections, code fences and prose
    current: Section | None = None
    prose: list[tuple[int, str]] = []
    in_fence = False
    fence_lang = ""
    fence_start = 0
    fence_lines: list[str] = []

    def flush_prose() -> None:
        if current is not None and prose:
            current.tables.extend(_parse_tables(prose))
        prose.clear()

    for idx in range(start, len(raw_lines)):
        lineno = idx + 1
        line = raw_lines[idx]
        fence = FENCE_RE.match(line)
        if in_fence:
            if fence and not fence.group("lang"):
                in_fence = False
                if fence_lang == "yaml" and current is not None:
                    _add_block(doc, current, "\n".join(fence_lines), fence_start)
            else:
                fence_lines.append(line)
            continue
        if fence:
            in_fence, fence_lang, fence_start, fence_lines = True, fence.group("lang"), lineno, []
            continue
        heading = HEADING_RE.match(line)
        if heading:
            flush_prose()
            name = heading.group("name")
            if name in doc.sections:
                doc.issues.append(ParseIssue(f"Duplicate section heading '{name}'", lineno))
                current = doc.sections[name]
            else:
                current = Section(name=name, line=lineno)
                doc.sections[name] = current
            continue
        prose.append((lineno, line))
    flush_prose()
    if in_fence:
        doc.issues.append(ParseIssue("Unclosed code fence at end of file", fence_start))
    return doc


def _add_block(doc: SkillDoc, section: Section, body: str, line: int) -> None:
    section.block_count += 1
    try:
        data = yaml.safe_load(body)
    except yaml.YAMLError as exc:
        doc.issues.append(ParseIssue(f"YAML error in section '{section.name}': {_short(exc)}", line))
        return
    if data is None:
        return
    if not isinstance(data, dict):
        doc.issues.append(ParseIssue(f"YAML block in section '{section.name}' is not a mapping", line))
        return
    for key, value in data.items():
        if key in section.data:
            doc.issues.append(ParseIssue(f"Duplicate YAML key '{key}' in section '{section.name}'", line))
        section.data[key] = value


def _short(exc: Exception) -> str:
    return " ".join(str(exc).split())[:200]


def load_skill(path: str | Path) -> SkillDoc:
    p = Path(path)
    return parse_skill_text(p.read_text(encoding="utf-8"), str(p))
