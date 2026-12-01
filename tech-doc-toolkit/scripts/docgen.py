#!/usr/bin/env python3
"""docgen.py: command line toolkit for the AI-assisted FSD workflow.

Workflow (documentation capstone, deck slides 7 to 12):

    ingest    Step 1  merge the raw requirement files into one source-tagged bundle   (implemented)
    toc       Step 3  print / resolve the table of contents for the document type     (implemented)
    init      Step 3  scaffold spec.yaml from the TOC and the bundle                  (implemented)
    validate  Step 4  check spec.yaml against the TOC and the sources                 (implemented)
    build     Step 5  render DOCX / MD / HTML / PDF with diagrams                     (implemented)

Exit codes: 0 = success, 1 = a check failed (validate, or the validation gate of build), 2 = bad input or
configuration (missing file, invalid YAML, invalid TOC), 3 = subcommand not implemented (none at present).

Run `python scripts/docgen.py <command> --help` for the options of each command.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT_DIR = ROOT / "examples"
DEFAULT_OUTPUT_DIR = ROOT / "output"
TEMPLATES_DIR = ROOT / "templates"
TOC_ENV_VAR = "DOCGEN_TOC_TEMPLATE"

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_BAD_INPUT = 2
EXIT_NOT_IMPLEMENTED = 3


class DocgenError(Exception):
    """Bad input or configuration. The CLI prints the message and exits with code 2."""


# ---------------------------------------------------------------------------
# Ingest: data model
# ---------------------------------------------------------------------------

SUPPORTED_FORMATS = {".md": "md", ".docx": "docx", ".pdf": "pdf", ".xlsx": "xlsx", ".eml": "eml"}
TBD_VALUES = {"", "TBD", "TBC", "N/A", "NA", "UNKNOWN"}
ID_RE = re.compile(r"^[A-Z]{2,6}-\d{1,4}$")
FACT_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?FACT\s+([A-Za-z][A-Za-z0-9_]*)\s*[=:]\s*(.*?)\s*$")
ITEM_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?(OPEN QUESTION|OPEN ITEM|GAP)\s*:\s*(.+?)\s*$", re.IGNORECASE)
TBD_RE = re.compile(r"\bTBD\b")
REQ_TEXT_COLUMNS = ("requirement", "title", "user story", "statement", "description")


@dataclass
class Table:
    title: str
    header: list[str]
    rows: list[list[str]]


@dataclass
class Fact:
    key: str
    value: str
    tag: str
    where: str

    @property
    def is_tbd(self) -> bool:
        return is_tbd(self.value)


@dataclass
class Item:
    """A gap or an open question written in a source."""

    kind: str  # "gap" or "question"
    text: str
    tag: str
    where: str


@dataclass
class Requirement:
    tag: str
    req_id: str
    text: str
    where: str


@dataclass
class Source:
    tag: str
    file: str
    path: Path
    role: str
    authority: str
    fmt: str
    status: str = "READ"  # READ, SKIPPED, MISSING
    note: str = ""
    sha256: str = ""
    text: str = ""
    tables: list[Table] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    requirements: list[Requirement] = field(default_factory=list)
    tbd_count: int = 0


@dataclass
class Conflict:
    key: str
    mentions: list[Fact]  # every mention (including TBD ones), in precedence order

    @property
    def values(self) -> list[Fact]:
        return [m for m in self.mentions if not m.is_tbd]

    @property
    def preferred(self) -> Fact:
        return self.values[0]


@dataclass
class Gap:
    text: str
    tag: str  # source tag, or "-" for a gap found by comparing the sources to the expected facts
    where: str


@dataclass
class Bundle:
    doc_type: str
    generated: str
    input_dir: Path
    sources_file: Path | None
    sources: list[Source]
    conflicts: list[Conflict]
    agreed: dict[str, list[Fact]]
    gaps: list[Gap]
    questions: list[Item]
    requirements: list[Requirement]
    warnings: list[str]

    @property
    def read_sources(self) -> list[Source]:
        return [s for s in self.sources if s.status == "READ"]

    @property
    def tbd_total(self) -> int:
        return sum(s.tbd_count for s in self.sources)


# ---------------------------------------------------------------------------
# Ingest: helpers
# ---------------------------------------------------------------------------

def is_tbd(value: str) -> bool:
    v = str(value).strip().upper()
    return v in TBD_VALUES or v.startswith("TBD")


def normalize_value(value: str) -> str:
    """Comparable form of a fact value: 25,000 / USD 25000 / $25,000 all compare equal."""
    v = str(value).strip().lower()
    v = re.sub(r"(?<=\d),(?=\d)", "", v)
    v = re.sub(r"\busd\b|\$", "", v)
    return re.sub(r"\s+", "", v)


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def esc(value: Any) -> str:
    """Escape a value for a markdown table cell."""
    return re.sub(r"\s*\n\s*", " ", str(value)).replace("|", "\\|").strip()


def md_table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(esc(h) for h in header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for row in rows:
        padded = list(row) + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(esc(c) for c in padded[: len(header)]) + " |")
    return "\n".join(lines)


def parse_md_tables(text: str) -> list[Table]:
    """Find pipe tables in markdown text (header row, separator row, body rows)."""
    lines = text.splitlines()
    tables: list[Table] = []
    i = 0
    sep = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")

    def split_row(line: str) -> list[str]:
        body = line.strip()
        body = body[1:] if body.startswith("|") else body
        body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", body)]

    while i < len(lines) - 1:
        if lines[i].strip().startswith("|") and sep.match(lines[i + 1]):
            header = split_row(lines[i])
            j = i + 2
            rows = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(split_row(lines[j]))
                j += 1
            tables.append(Table(title=f"table at line {i + 1}", header=header, rows=rows))
            i = j
        else:
            i += 1
    return tables


def shift_headings(text: str, by: int = 3) -> str:
    """Demote markdown headings so source content nests under the bundle headings."""
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = re.match(r"^(#{1,6})(\s.*)$", line)
        if m and not in_fence:
            line = "#" * min(6, len(m.group(1)) + by) + m.group(2)
        out.append(line)
    return "\n".join(out)


def decode_text(data: bytes, warnings: list[str], name: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        warnings.append(f"{name}: not valid UTF-8, decoded as cp1252 with replacement characters")
        return data.decode("cp1252", errors="replace")


# ---------------------------------------------------------------------------
# Ingest: readers (one per format). Each returns (markdown text, tables).
# ---------------------------------------------------------------------------

class ReaderUnavailable(Exception):
    """A reader dependency is missing: the source is skipped with a warning."""


def read_md(path: Path, warnings: list[str]) -> tuple[str, list[Table]]:
    text = decode_text(path.read_bytes(), warnings, path.name).replace("\r\n", "\n").replace("\r", "\n")
    return text, parse_md_tables(text)


def read_eml(path: Path, warnings: list[str]) -> tuple[str, list[Table]]:
    from email import policy
    from email.parser import BytesParser

    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    subject = str(msg["subject"] or "TBD")
    header_rows = [[name, str(msg[name] or "TBD")] for name in ("From", "To", "Cc", "Date", "Subject")]
    body = msg.get_body(preferencelist=("plain", "html"))
    content = ""
    if body is not None:
        content = body.get_content()
        if body.get_content_type() == "text/html":
            content = html.unescape(re.sub(r"<[^>]+>", " ", content))
    else:
        warnings.append(f"{path.name}: e-mail has no text body")
    attachments = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    parts = [f"# E-mail: {subject}", "", md_table(["Header", "Value"], header_rows), "", "## Body", "", content.strip()]
    if attachments:
        parts += ["", "## Attachments (listed, not read)", ""] + [f"- {a}" for a in attachments]
        warnings.append(f"{path.name}: attachments are listed but not read: {', '.join(attachments)}")
    text = "\n".join(parts).replace("\r\n", "\n")
    return text, [Table("headers", ["Header", "Value"], header_rows)]


def read_xlsx(path: Path, warnings: list[str]) -> tuple[str, list[Table]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    tables: list[Table] = []
    parts = [f"# Workbook: {path.name}"]
    try:
        for ws in wb.worksheets:
            rows = [[cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
            while rows and not any(rows[-1]):
                rows.pop()
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            header = [h or f"Col {n}" for n, h in enumerate(rows[0], start=1)]
            table = Table(title=ws.title, header=header, rows=rows[1:])
            tables.append(table)
            parts += ["", f"## Sheet: {ws.title}", "", md_table(table.header, table.rows)]
    finally:
        wb.close()
    return "\n".join(parts), tables


def read_docx(path: Path, warnings: list[str]) -> tuple[str, list[Table]]:
    try:
        from docx import Document
        from docx.table import Table as DocxTable
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ReaderUnavailable("python-docx is not installed (pip install python-docx)") from exc

    doc = Document(str(path))
    parts: list[str] = []
    tables: list[Table] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            m = re.match(r"Heading (\d)", style)
            if m:
                parts.append("#" * min(6, int(m.group(1))) + " " + text)
            elif style == "Title":
                parts.append("# " + text)
            elif style.startswith("List"):
                parts.append("- " + text)
            else:
                parts.append(text)
            parts.append("")
        elif tag == "tbl":
            tbl = DocxTable(child, doc)
            rows = [[c.text.strip() for c in row.cells] for row in tbl.rows]
            if not rows:
                continue
            header = [h or f"Col {n}" for n, h in enumerate(rows[0], start=1)]
            table = Table(f"table {len(tables) + 1}", header, rows[1:])
            tables.append(table)
            parts += [md_table(table.header, table.rows), ""]
    return "\n".join(parts).strip(), tables


def read_pdf(path: Path, warnings: list[str]) -> tuple[str, list[Table]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ReaderUnavailable("pypdf is not installed (pip install pypdf)") from exc

    reader = PdfReader(str(path))
    parts = [f"# PDF: {path.name}"]
    empty_pages = 0
    for number, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if not page_text:
            empty_pages += 1
        parts += ["", f"## Page {number}", "", page_text]
    if empty_pages:
        warnings.append(f"{path.name}: {empty_pages} page(s) have no extractable text (scanned image?)")
    return "\n".join(parts), []


READERS = {"md": read_md, "eml": read_eml, "xlsx": read_xlsx, "docx": read_docx, "pdf": read_pdf}


# ---------------------------------------------------------------------------
# Ingest: analysis of one source (facts, gaps, open questions, requirement IDs)
# ---------------------------------------------------------------------------

def analyse(source: Source) -> None:
    source.tbd_count = len(TBD_RE.findall(source.text))

    for number, line in enumerate(source.text.splitlines(), start=1):
        m = FACT_RE.match(line)
        if m:
            source.facts.append(Fact(m.group(1), m.group(2), source.tag, f"line {number}"))
            continue
        m = ITEM_RE.match(line)
        if m:
            kind = "gap" if m.group(1).upper() == "GAP" else "question"
            source.items.append(Item(kind, m.group(2), source.tag, f"line {number}"))

    for table in source.tables:
        header = [h.strip().lower() for h in table.header]
        if source.fmt in ("xlsx", "docx") or table.title.startswith("table"):
            if table.title.strip().lower() == "facts" and "key" in header and "value" in header:
                k, v = header.index("key"), header.index("value")
                for n, row in enumerate(table.rows, start=2):
                    if len(row) > max(k, v) and row[k]:
                        source.facts.append(Fact(row[k].strip(), row[v].strip(), source.tag, f"sheet '{table.title}' row {n}"))
            elif table.title.strip().lower() == "open items" and "type" in header and "text" in header:
                t, x = header.index("type"), header.index("text")
                for n, row in enumerate(table.rows, start=2):
                    if len(row) > max(t, x) and row[x]:
                        kind = "gap" if "GAP" in row[t].upper() else "question"
                        source.items.append(Item(kind, row[x].strip(), source.tag, f"sheet '{table.title}' row {n}"))
        if "id" in header:
            id_col = header.index("id")
            text_col = next((header.index(c) for c in REQ_TEXT_COLUMNS if c in header), min(id_col + 1, len(header) - 1))
            for n, row in enumerate(table.rows, start=2):
                if len(row) > id_col and ID_RE.match(row[id_col].strip()):
                    text = row[text_col].strip() if len(row) > text_col else ""
                    where = f"{table.title} row {n}"
                    source.requirements.append(Requirement(source.tag, row[id_col].strip(), text, where))


# ---------------------------------------------------------------------------
# Ingest: precedence configuration and source loading
# ---------------------------------------------------------------------------

def load_sources_config(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise DocgenError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise DocgenError(f"{path}: expected a mapping with a 'sources' list")
    entries = data.get("sources")
    if not isinstance(entries, list) or not entries:
        raise DocgenError(f"{path}: 'sources' must be a non-empty list (most authoritative first)")
    seen: set[str] = set()
    for n, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or not entry.get("file"):
            raise DocgenError(f"{path}: sources[{n}] needs a 'file' entry")
        if entry["file"] in seen:
            raise DocgenError(f"{path}: file listed twice: {entry['file']}")
        seen.add(entry["file"])
    expected = data.get("expected_facts") or []
    if not isinstance(expected, list):
        raise DocgenError(f"{path}: 'expected_facts' must be a list of fact keys")
    return data


def discover_unlisted(input_dir: Path, listed: set[str], skip: set[str]) -> list[Path]:
    found = []
    for p in sorted(input_dir.iterdir(), key=lambda x: x.name.lower()):
        if p.is_file() and p.suffix.lower() in SUPPORTED_FORMATS and p.name not in listed and p.name not in skip \
                and not p.name.startswith((".", "~$")):
            found.append(p)
    return found


def load_source(tag: str, path: Path, role: str, authority: str, warnings: list[str]) -> Source:
    fmt = SUPPORTED_FORMATS.get(path.suffix.lower(), "")
    src = Source(tag=tag, file=path.name, path=path, role=role, authority=authority, fmt=fmt or path.suffix.lstrip(".") or "?")
    if not path.is_file():
        src.status, src.note = "MISSING", "file not found"
        warnings.append(f"{tag} {path.name}: file not found, not read")
        return src
    if not fmt:
        src.status, src.note = "SKIPPED", f"unsupported format '{path.suffix}' (supported: docx, pdf, xlsx, eml, md)"
        warnings.append(f"{tag} {path.name}: {src.note}")
        return src
    src.sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    local_warnings: list[str] = []
    try:
        src.text, src.tables = READERS[fmt](path, local_warnings)
    except ReaderUnavailable as exc:
        src.status, src.note = "SKIPPED", str(exc)
        warnings.append(f"{tag} {path.name}: skipped, {exc}")
        return src
    except Exception as exc:  # corrupt file etc.: report, keep going with the other sources
        src.status, src.note = "SKIPPED", f"could not be read: {type(exc).__name__}: {exc}"
        warnings.append(f"{tag} {path.name}: {src.note}")
        return src
    warnings.extend(f"{tag} {w}" for w in local_warnings)
    analyse(src)
    return src


def find_conflicts(sources: list[Source]) -> tuple[list[Conflict], dict[str, list[Fact]]]:
    by_key: dict[str, list[Fact]] = {}
    for src in sources:  # sources are already in precedence order
        for fact in src.facts:
            by_key.setdefault(fact.key, []).append(fact)
    conflicts: list[Conflict] = []
    agreed: dict[str, list[Fact]] = {}
    for key, mentions in by_key.items():
        values = [m for m in mentions if not m.is_tbd]
        if len({normalize_value(m.value) for m in values}) > 1:
            conflicts.append(Conflict(key, mentions))
        elif values:
            agreed[key] = mentions
    return conflicts, agreed


def find_gaps(sources: list[Source], expected: list[str]) -> list[Gap]:
    gaps = [Gap(i.text, i.tag, i.where) for s in sources for i in s.items if i.kind == "gap"]
    mentions: dict[str, list[Fact]] = {}
    for s in sources:
        for f in s.facts:
            mentions.setdefault(f.key, []).append(f)
    for key in expected:
        found = mentions.get(key, [])
        if any(not f.is_tbd for f in found):
            continue
        if found:
            tags = ", ".join(dict.fromkeys(f.tag for f in found))
            gaps.append(Gap(f"Expected fact '{key}' is TBD in every source that mentions it ({tags}).", "-", "fact check"))
        else:
            gaps.append(Gap(f"Expected fact '{key}' is not stated in any source.", "-", "fact check"))
    return gaps


def ingest(input_dir: Path, sources_file: Path | None = None, doc_type: str | None = None,
           generated: str | None = None) -> Bundle:
    """Read every input file, tag it S1, S2 ... in precedence order and collect conflicts and gaps."""
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        raise DocgenError(f"input directory not found: {input_dir}")
    warnings: list[str] = []

    config: dict[str, Any] = {}
    if sources_file is None and (input_dir / "sources.yaml").is_file():
        sources_file = input_dir / "sources.yaml"
    if sources_file is not None:
        sources_file = Path(sources_file)
        if not sources_file.is_file():
            raise DocgenError(f"precedence file not found: {sources_file}")
        config = load_sources_config(sources_file)
    else:
        warnings.append("no precedence file (sources.yaml): sources are tagged in file name order and ranked 'unranked'")

    entries: list[dict[str, Any]] = [dict(e) for e in config.get("sources", [])]
    listed = {e["file"] for e in entries}
    skip = {sources_file.name} if sources_file is not None else set()
    for extra in discover_unlisted(input_dir, listed, skip):
        entries.append({"file": extra.name, "role": "", "authority": "unranked"})
        if config:
            warnings.append(f"{extra.name}: not listed in {sources_file.name}, appended last as 'unranked'")

    sources = [
        load_source(f"S{n}", input_dir / e["file"], str(e.get("role") or ""), str(e.get("authority") or "unranked"), warnings)
        for n, e in enumerate(entries, start=1)
    ]
    if not any(s.status == "READ" for s in sources):
        raise DocgenError(f"no source could be read from {input_dir} (supported: docx, pdf, xlsx, eml, md)")

    readable = [s for s in sources if s.status == "READ"]
    conflicts, agreed = find_conflicts(readable)
    expected = [str(k) for k in config.get("expected_facts", [])]
    return Bundle(
        doc_type=str(doc_type or config.get("document_type") or "FSD").upper(),
        generated=generated or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        input_dir=input_dir,
        sources_file=sources_file,
        sources=sources,
        conflicts=conflicts,
        agreed=agreed,
        gaps=find_gaps(readable, expected),
        questions=[i for s in readable for i in s.items if i.kind == "question"],
        requirements=[r for s in readable for r in s.requirements],
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Ingest: requirements_bundle.md
# ---------------------------------------------------------------------------

def render_bundle(b: Bundle) -> str:
    out: list[str] = []
    add = out.append
    add(f"# Requirements Bundle: {b.doc_type}")
    add("")
    add(md_table(["Attribute", "Value"], [
        ["Document type", b.doc_type],
        ["Generated (UTC)", b.generated],
        ["Generated by", "docgen.py ingest"],
        ["Input folder", b.input_dir.name],
        ["Precedence file", b.sources_file.name if b.sources_file else "none"],
    ]))
    add("")
    add("Cite statements in the specification as [S1], [S2] and so on. Anything not stated in a source is TBD. "
        "Conflicts are listed below and are never merged silently.")
    add("")

    add("## 1. Summary")
    add("")
    skipped = [s for s in b.sources if s.status != "READ"]
    add(md_table(["Item", "Count"], [
        ["Sources read", len(b.read_sources)],
        ["Sources skipped or missing", len(skipped)],
        ["Requirement IDs found", len(b.requirements)],
        ["Conflicts", len(b.conflicts)],
        ["Gaps", len(b.gaps)],
        ["Open questions", len(b.questions)],
        ["TBD mentions in sources", b.tbd_total],
    ]))
    add("")

    add("## 2. Source Register and Precedence")
    add("")
    add("Sources are tagged in precedence order: S1 is the most authoritative. "
        "When sources disagree, the higher-precedence value is shown first, but a conflict stays open until the business confirms it.")
    add("")
    add(md_table(
        ["Tag", "File", "Role", "Authority", "Format", "Status", "TBD mentions", "SHA-256 (first 12)"],
        [[s.tag, s.file, s.role or "TBD", s.authority, s.fmt, s.status + (f": {s.note}" if s.note else ""),
          s.tbd_count if s.status == "READ" else "-", s.sha256[:12] or "-"] for s in b.sources],
    ))
    add("")

    add("## 3. Conflicts")
    add("")
    if not b.conflicts:
        add("No conflicts found.")
        add("")
    for n, c in enumerate(b.conflicts, start=1):
        add(f"### C-{n:02d}: {c.key}")
        add("")
        add(md_table(["Source", "Value", "Location"], [[m.tag, m.value or "TBD", m.where] for m in c.mentions]))
        add("")
        add(f"- Highest-precedence value: **{c.preferred.value}** ({c.preferred.tag}). It is not applied automatically.")
        add("- Status: UNRESOLVED. Carry into the FSD conflict section and confirm with the business owner (TBD).")
        add("")

    add("## 4. Gaps")
    add("")
    if not b.gaps:
        add("No gaps found.")
    else:
        add(md_table(["ID", "Source", "Gap", "Location"], [[f"G-{n:02d}", g.tag, g.text, g.where] for n, g in enumerate(b.gaps, start=1)]))
    add("")

    add("## 5. Open Questions")
    add("")
    if not b.questions:
        add("No open questions found.")
    else:
        add(md_table(["ID", "Source", "Question", "Location"], [[f"Q-{n:02d}", q.tag, q.text, q.where] for n, q in enumerate(b.questions, start=1)]))
    add("")

    add("## 6. Fact Register (consistent facts)")
    add("")
    if not b.agreed:
        add("No facts recorded.")
    else:
        rows = []
        for key, mentions in b.agreed.items():
            values = [m for m in mentions if not m.is_tbd]
            tags = ", ".join(dict.fromkeys(m.tag for m in values))
            also_tbd = [m.tag for m in mentions if m.is_tbd]
            rows.append([key, values[0].value, tags + (f" (TBD in {', '.join(dict.fromkeys(also_tbd))})" if also_tbd else "")])
        add(md_table(["Fact", "Value", "Sources"], rows))
    add("")

    add("## 7. Requirement Register")
    add("")
    if not b.requirements:
        add("No requirement IDs found.")
    else:
        add(md_table(["Source", "ID", "Requirement", "Location"],
                     [[r.tag, r.req_id, r.text[:200] + ("..." if len(r.text) > 200 else ""), r.where] for r in b.requirements]))
    add("")

    add("## 8. Source Content")
    add("")
    for s in b.sources:
        add(f"### {s.tag}: {s.file}")
        add("")
        add(f"Role: {s.role or 'TBD'}. Authority: {s.authority}. Format: {s.fmt}.")
        add("")
        if s.status != "READ":
            add(f"Not read ({s.status}): {s.note}")
        else:
            add(shift_headings(s.text, 3).strip())
        add("")

    if b.warnings:
        add("## 9. Ingest Warnings")
        add("")
        add("\n".join(f"- {w}" for w in b.warnings))
        add("")
    return "\n".join(out).rstrip() + "\n"


def write_bundle(bundle: Bundle, output: Path) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_bundle(bundle), encoding="utf-8", newline="\n")
    return output


# ---------------------------------------------------------------------------
# TOC: loading, override and resolution
# ---------------------------------------------------------------------------

KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
OVERRIDABLE = {"title", "required", "guidance", "diagrams"}


class TocError(DocgenError):
    """The TOC template is invalid."""


@dataclass
class Toc:
    doc_type: str
    title: str
    source: str
    roots: list[dict[str, Any]]
    template: str = "default"  # "default" or the path of the template that was used
    version: int = 1  # TOC version from the TOC file

    def flat(self) -> list[dict[str, Any]]:
        """Sections in document order with number, level and parent key."""
        entries: list[dict[str, Any]] = []

        def walk(nodes: list[dict[str, Any]], prefix: str, parent: str | None, level: int) -> None:
            for n, node in enumerate(nodes, start=1):
                number = f"{prefix}{n}"
                entries.append({
                    "number": number,
                    "key": node["key"],
                    "title": node["title"],
                    "level": level,
                    "parent": parent,
                    "required": bool(node.get("required", False)),
                    "guidance": node.get("guidance", ""),
                    "diagrams": [dict(d) for d in node.get("diagrams", [])],
                })
                walk(node.get("children", []), number + ".", node["key"], level + 1)

        walk(self.roots, "", None, 1)
        return entries

    def keys(self) -> list[str]:
        return [e["key"] for e in self.flat()]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise TocError(f"TOC template not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise TocError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise TocError(f"{path}: expected a mapping")
    return data


def validate_tree(roots: Any, where: str) -> None:
    errors: list[str] = []
    keys: set[str] = set()
    diagram_ids: set[str] = set()

    def walk(nodes: Any, path: str) -> None:
        if not isinstance(nodes, list):
            errors.append(f"{path}: expected a list of sections")
            return
        for i, node in enumerate(nodes, start=1):
            label = f"{path}[{i}]"
            if not isinstance(node, dict):
                errors.append(f"{label}: section must be a mapping")
                continue
            key = node.get("key")
            if not isinstance(key, str) or not KEY_RE.match(key):
                errors.append(f"{label}: 'key' must be snake_case text (got {key!r})")
            elif key in keys:
                errors.append(f"{label}: duplicate section key '{key}'")
            else:
                keys.add(key)
                label = f"section '{key}'"
            if not isinstance(node.get("title"), str) or not node["title"].strip():
                errors.append(f"{label}: 'title' is required")
            if "required" in node and not isinstance(node["required"], bool):
                errors.append(f"{label}: 'required' must be true or false")
            diagrams = node.get("diagrams", [])
            if not isinstance(diagrams, list):
                errors.append(f"{label}: 'diagrams' must be a list")
            else:
                for d in diagrams:
                    if not isinstance(d, dict) or not all(isinstance(d.get(f), str) and d.get(f) for f in ("id", "type", "title")):
                        errors.append(f"{label}: each diagram needs id, type and title")
                    elif d["id"] in diagram_ids:
                        errors.append(f"{label}: duplicate diagram id '{d['id']}'")
                    else:
                        diagram_ids.add(d["id"])
            if "children" in node:
                walk(node["children"], f"{label}/children")

    walk(roots, "sections")
    if errors:
        raise TocError(f"invalid TOC ({where}):\n  - " + "\n  - ".join(errors))


def _find(nodes: list[dict[str, Any]], key: str) -> tuple[list[dict[str, Any]], int] | None:
    for i, node in enumerate(nodes):
        if node.get("key") == key:
            return nodes, i
        hit = _find(node.get("children", []), key)
        if hit:
            return hit
    return None


def apply_override(base: list[dict[str, Any]], override: dict[str, Any], where: str) -> list[dict[str, Any]]:
    roots = copy.deepcopy(base)
    errors: list[str] = []

    for key, fields in (override.get("override") or {}).items():
        hit = _find(roots, key)
        if not hit:
            errors.append(f"override: unknown section key '{key}'")
            continue
        if not isinstance(fields, dict):
            errors.append(f"override.{key}: expected a mapping of fields")
            continue
        bad = set(fields) - OVERRIDABLE
        if bad:
            errors.append(f"override.{key}: cannot change {sorted(bad)} (allowed: {sorted(OVERRIDABLE)})")
            continue
        hit[0][hit[1]].update(copy.deepcopy(fields))

    for key in override.get("remove") or []:
        hit = _find(roots, key)
        if not hit:
            errors.append(f"remove: unknown section key '{key}'")
        else:
            del hit[0][hit[1]]

    for n, item in enumerate(override.get("add") or [], start=1):
        if not isinstance(item, dict) or not isinstance(item.get("section"), dict) or ("after" in item) == ("parent" in item):
            errors.append(f"add[{n}]: needs 'section' and exactly one of 'after' or 'parent'")
            continue
        new = copy.deepcopy(item["section"])
        if "after" in item:
            hit = _find(roots, item["after"])
            if not hit:
                errors.append(f"add[{n}]: unknown 'after' key '{item['after']}'")
                continue
            hit[0].insert(hit[1] + 1, new)
        else:
            hit = _find(roots, item["parent"])
            if not hit:
                errors.append(f"add[{n}]: unknown 'parent' key '{item['parent']}'")
                continue
            hit[0][hit[1]].setdefault("children", []).append(new)

    if errors:
        raise TocError(f"invalid TOC override ({where}):\n  - " + "\n  - ".join(errors))
    return roots


def builtin_toc_path(doc_type: str) -> Path:
    return TEMPLATES_DIR / f"{doc_type.lower()}_toc.yaml"


def load_toc(template: Path | str | None = None, doc_type: str = "FSD") -> Toc:
    """Resolve the TOC: --template, then $DOCGEN_TOC_TEMPLATE, then the built-in default for the type."""
    doc_type = doc_type.upper()
    builtin = builtin_toc_path(doc_type)
    if not builtin.is_file():
        available = sorted(p.name.replace("_toc.yaml", "").upper() for p in TEMPLATES_DIR.glob("*_toc.yaml"))
        raise TocError(f"no built-in TOC for document type '{doc_type}' (available: {', '.join(available) or 'none'})")

    chosen: Path | None = None
    origin = f"built-in default ({builtin.relative_to(ROOT).as_posix()})"
    if template:
        chosen, origin = Path(template), f"template {template}"
    elif os.environ.get(TOC_ENV_VAR):
        chosen, origin = Path(os.environ[TOC_ENV_VAR]), f"template {os.environ[TOC_ENV_VAR]} (from ${TOC_ENV_VAR})"

    base = _load_yaml(builtin)
    validate_tree(base.get("sections"), str(builtin.name))
    base_version = int(base.get("version") or 1)
    if chosen is None:
        return Toc(doc_type, str(base.get("title") or f"{doc_type} TOC"), origin, base["sections"], "default", base_version)

    data = _load_yaml(chosen)
    extends = data.get("extends")
    if extends is not None and extends != "default":
        raise TocError(f"{chosen}: 'extends' must be 'default' (got {extends!r})")
    if extends == "default":
        roots = apply_override(base["sections"], data, chosen.name)
        origin += " (extends the built-in default)"
    elif "sections" in data:
        roots = data["sections"]
    else:
        raise TocError(f"{chosen}: needs either 'sections' (full replacement) or 'extends: default' with override, remove or add")
    validate_tree(roots, chosen.name)
    return Toc(doc_type, str(data.get("title") or base.get("title") or f"{doc_type} TOC"), origin, roots,
               str(chosen), int(data.get("version") or base_version))


def render_toc(toc: Toc, fmt: str = "tree", required_only: bool = False) -> str:
    entries = toc.flat()
    if required_only:
        entries = [e for e in entries if e["required"]]
    all_entries = toc.flat()
    req = sum(1 for e in all_entries if e["required"])
    dgs = sum(len(e["diagrams"]) for e in all_entries)
    summary = {"sections": len(all_entries), "required": req, "recommended_diagrams": dgs}

    if fmt == "json":
        return json.dumps({"document_type": toc.doc_type, "title": toc.title, "source": toc.source,
                           "summary": summary, "sections": entries}, indent=2)
    if fmt == "keys":
        return "\n".join(e["key"] for e in entries)
    if fmt == "table":
        rows = [[e["number"], e["key"], e["title"], "yes" if e["required"] else "no",
                 ", ".join(f"{d['id']} ({d['type']})" for d in e["diagrams"]) or "-"] for e in entries]
        return md_table(["No.", "Key", "Title", "Required", "Recommended diagrams"], rows)

    lines = [f"{toc.title} ({toc.doc_type}): {len(all_entries)} sections, {req} required, {dgs} recommended diagrams",
             f"TOC source: {toc.source}", "(* = required)", ""]
    for e in entries:
        indent = "  " * (e["level"] - 1)
        mark = " *" if e["required"] else ""
        lines.append(f"{indent}{e['number']}  {e['title']}  [{e['key']}]{mark}")
        for d in e["diagrams"]:
            lines.append(f"{indent}      diagram {d['id']}: {d['title']} ({d['type']})")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Init: scaffold spec.yaml from the TOC and the requirements bundle
# ---------------------------------------------------------------------------

SPEC_VERSION = 1
REGISTRY_SECTIONS = {
    "revision_history": "revision_history",
    "source_register": "sources",
    "references": "sources",
    "conflicts": "conflicts",
    "tbd_register": "tbd_register",
    "glossary": "glossary",
    "traceability_matrix": "traceability",
}


@dataclass
class BundleInfo:
    """What `init` needs from a rendered requirements_bundle.md (read back from the file)."""

    doc_type: str
    generated: str
    sources: list[dict[str, str]]
    conflicts: list[dict[str, Any]]
    gaps: list[dict[str, str]]
    questions: list[dict[str, str]]
    requirements: list[dict[str, str]]


def _bundle_sections(text: str) -> dict[str, str]:
    """Split the bundle at its '## n. Title' headings. Source Content (section 8) is left out on purpose."""
    parts = re.split(r"^## (\d+)\. .*$", text, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2) if parts[i] != "8"}


def _rows(section: str, first_header: str) -> list[dict[str, str]]:
    for table in parse_md_tables(section):
        if table.header and table.header[0] == first_header:
            return [dict(zip(table.header, row)) for row in table.rows]
    return []


def parse_bundle(path: Path) -> BundleInfo:
    """Read the registers back from requirements_bundle.md (sources, conflicts, gaps, questions, requirement IDs)."""
    path = Path(path)
    if not path.is_file():
        raise DocgenError(f"requirements bundle not found: {path} (run `docgen.py ingest` first)")
    text = path.read_text(encoding="utf-8")
    if not text.lstrip().startswith("# Requirements Bundle"):
        raise DocgenError(f"{path}: not a requirements bundle (expected the title '# Requirements Bundle: <type>')")
    sections = _bundle_sections(text)

    head = re.search(r"^# Requirements Bundle: (.+)$", text, re.M)
    gen = re.search(r"^\| Generated \(UTC\) \| (.+?) \|$", text, re.M)

    sources = [{"tag": r["Tag"], "file": r["File"], "role": r["Role"], "authority": r["Authority"]}
               for r in _rows(sections.get("2", ""), "Tag")]
    if not sources:
        raise DocgenError(f"{path}: no Source Register found (section '2. Source Register and Precedence')")

    conflicts: list[dict[str, Any]] = []
    chunks = re.split(r"^### (C-\d{2}): (.+)$", sections.get("3", ""), flags=re.M)
    for i in range(1, len(chunks) - 2, 3):
        mentions = _rows(chunks[i + 2], "Source")
        conflicts.append({"id": chunks[i], "topic": chunks[i + 1].strip(),
                          "values": [{"source": m["Source"], "value": m["Value"], "location": m["Location"]} for m in mentions]})

    return BundleInfo(
        doc_type=(head.group(1).strip().upper() if head else "FSD"),
        generated=(gen.group(1).strip() if gen else "TBD"),
        sources=sources,
        conflicts=conflicts,
        gaps=[{"id": r["ID"], "source": r["Source"], "text": r["Gap"], "location": r["Location"]}
              for r in _rows(sections.get("4", ""), "ID")],
        questions=[{"id": r["ID"], "source": r["Source"], "text": r["Question"], "location": r["Location"]}
                   for r in _rows(sections.get("5", ""), "ID")],
        requirements=[{"source": r["Source"], "id": r["ID"], "text": r["Requirement"], "location": r["Location"]}
                      for r in _rows(sections.get("7", ""), "Source")],
    )


def _no_bare_tbd(text: str) -> str:
    """Gap and question texts are copied into the register; a bare 'TBD' there would be flagged by validate."""
    return re.sub(r"\bTBD\b(?!-\d)", "unknown", text)


def build_spec(toc: Toc, info: BundleInfo, bundle_file: str) -> dict[str, Any]:
    """Scaffold the spec: registers filled from the bundle, one section per TOC key, no invented content."""
    tbd: list[dict[str, Any]] = []

    def new_tbd(description: str, section: str, origin: list[str] | None = None, source: list[str] | None = None) -> str:
        tid = f"TBD-{len(tbd) + 1:03d}"
        tbd.append({"id": tid, "description": description, "section": section, "owner": "TBD",
                    "origin": origin or [], "source": source or [], "status": "OPEN"})
        return tid

    programme = new_tbd("Programme or client name for the document header", "document_control")
    object_name = new_tbd("RICE object name for the document header", "document_control")
    date = new_tbd("Document date (no date is sourced)", "revision_history")
    author = new_tbd("Document author (no name is sourced)", "revision_history")
    approver = new_tbd("Sign-off approver and date", "approvals")
    test_case = new_tbd("Test case IDs (no source names any)", "traceability_matrix")

    conflicts = []
    for c in info.conflicts:
        decision = new_tbd(f"Decision owner and decision for {c['topic']}", "conflicts", [c["id"]],
                           list(dict.fromkeys(v["source"] for v in c["values"])))
        conflicts.append({
            "id": c["id"], "topic": c["topic"],
            # a value a source states as TBD stays listed, pointing at the decision TBD (never a bare TBD)
            "values": [dict(v, value=decision) if is_tbd(v["value"]) else v for v in c["values"]],
            "status": "UNRESOLVED", "decided_by": decision, "tbd": decision,
        })
    for g in info.gaps:
        new_tbd(_no_bare_tbd(g["text"]), "open_items", [g["id"]], [g["source"]] if re.fullmatch(r"S\d+", g["source"]) else [])
    for q in info.questions:
        new_tbd(_no_bare_tbd(q["text"]), "open_items", [q["id"]], [q["source"]] if re.fullmatch(r"S\d+", q["source"]) else [])

    registries = {
        "revision_history": [{"version": "0.1", "date": date, "author": author,
                              "summary": "First draft scaffolded by docgen init from the requirements bundle"}],
        "sources": [dict(s) for s in info.sources],
        "conflicts": conflicts,
        "tbd_register": tbd,
        "glossary": [],
        "traceability": [{"source_tag": r["source"], "source_id": r["id"], "statement": r["text"],
                          "doc_ids": [], "sections": [], "test_cases": [test_case]} for r in info.requirements],
    }

    sections: dict[str, Any] = {}
    for e in toc.flat():
        content: list[dict[str, Any]] = []
        if e["key"] in REGISTRY_SECTIONS:
            content.append({"type": "registry", "registry": REGISTRY_SECTIONS[e["key"]]})
        for d in e["diagrams"]:
            content.append({"type": "diagram", "id": d["id"], "diagram_type": d["type"], "format": "mermaid",
                            "title": d["title"], "caption": "", "source": "", "cite": []})
        entry: dict[str, Any] = {}
        if e["guidance"]:
            entry["guidance"] = e["guidance"]
        entry["content"] = content
        sections[e["key"]] = entry

    return {
        "spec_version": SPEC_VERSION,
        "document_type": toc.doc_type,
        "toc": {"template": toc.template, "version": toc.version},
        "metadata": {
            "title": toc.title,
            "object_name": object_name,
            "programme": programme,
            "version": "0.1",
            "status": "draft",
            "date": date,
            "authors": [author],
            "bundle": {"file": bundle_file, "generated": info.generated},
            "signoff": {"required": True, "status": "PENDING", "approver": approver, "date": approver},
        },
        **registries,
        "sections": sections,
    }


def render_spec(spec: dict[str, Any]) -> str:
    header = ("# spec.yaml scaffold written by `docgen.py init` (schema: references/spec-schema.md).\n"
              "# Fill every section from the requirements bundle only. Unknown = TBD-nnn (registered in tbd_register).\n")
    return header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


def init_spec(toc: Toc, bundle_path: Path, output: Path, force: bool = False) -> tuple[dict[str, Any], Path]:
    output = Path(output)
    if output.exists() and not force:
        raise DocgenError(f"{output} already exists; refusing to overwrite hand-written content (use --force to replace it)")
    info = parse_bundle(bundle_path)
    if info.doc_type != toc.doc_type:
        raise DocgenError(f"bundle is for document type {info.doc_type} but the TOC is {toc.doc_type}")
    bundle_path = Path(bundle_path)
    try:
        bundle_file = bundle_path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        bundle_file = bundle_path.as_posix()
    spec = build_spec(toc, info, bundle_file)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_spec(spec), encoding="utf-8", newline="\n")
    return spec, output


# ---------------------------------------------------------------------------
# Validate: check spec.yaml against the TOC, the schema and the requirements bundle
# ---------------------------------------------------------------------------

DIAGRAM_TYPES = ("context", "process_flow", "swimlane", "data_flow", "data_model", "state", "sequence",
                 "component", "deployment", "use_case", "integration", "timeline")
DIAGRAM_FORMATS = ("mermaid", "graphviz", "drawio")
DIAGRAM_NODE_LIMIT = 15
BLOCK_TYPES = ("paragraph", "list", "note", "table", "requirements", "business_rules", "diagram", "registry")
REGISTRY_NAMES = ("revision_history", "sources", "conflicts", "tbd_register", "glossary", "traceability")
TOP_LEVEL_KEYS = ("spec_version", "document_type", "toc", "metadata", *REGISTRY_NAMES, "sections")
NOTE_KINDS = ("assumption", "constraint", "note", "warning")
PRIORITIES = ("Must", "Should", "Could", "Won't")
DOC_STATUS = ("draft", "in_review", "approved", "published")
METADATA_FIELDS = ("title", "object_name", "programme", "version", "status", "date", "authors", "bundle", "signoff")
SECTION_ITEM_BLOCKS = {  # section key -> (block type, ID prefix)
    "functional_requirements": ("requirements", "FR"),
    "non_functional_requirements": ("requirements", "NF"),
    "business_rules": ("business_rules", "BRL"),
}
TABLE_STYLE_COLUMNS = {
    "field_mapping": ["Mapping ID", "Source field", "Target field", "Rule", "Notes", "Source"],
    "transformation_rules": ["Rule ID", "Type", "Logic", "Expected result", "Source"],
    "validation_rules": ["Rule ID", "Layer", "Severity", "Logic", "Source"],
    "reference_data": ["Lookup", "Source value", "Target value", "Source"],
}
ID_PATTERNS = {"FR": r"FR-\d{3}", "NF": r"NF-\d{3}", "BRL": r"BRL-\d{3}", "DG": r"DG-\d{2}", "T": r"T-\d{2}",
               "TBD": r"TBD-\d{3}", "C": r"C-\d{2}"}
MERMAID_KINDS = ("flowchart", "graph", "sequenceDiagram", "stateDiagram", "erDiagram", "classDiagram", "timeline",
                 "journey", "gantt", "mindmap", "pie", "gitGraph", "quadrantChart", "requirementDiagram")

LAYERS = ("structure", "completeness", "diagrams", "content", "coverage", "reporting")
CHECKS: dict[str, tuple[str, str]] = {
    "ST-01": ("structure", "Top-level keys are valid and complete"),
    "ST-02": ("structure", "Spec version, document type and TOC block match"),
    "ST-03": ("structure", "Section keys match the TOC (none missing, none unmatched)"),
    "ST-04": ("structure", "Section entries and block types are valid"),
    "ST-05": ("structure", "IDs (FR, NF, BRL, DG, T, TBD, C) are well formed and unique"),
    "ST-06": ("structure", "Registry entries have the required fields"),
    "ST-07": ("structure", "Metadata and sign-off block are valid"),
    "CM-01": ("completeness", "Required sections have content"),
    "CM-02": ("completeness", "Empty optional sections are explained (not_applicable)"),
    "CM-03": ("completeness", "Registry sections show their registry"),
    "CM-04": ("completeness", "Table-style sections use the schema blocks and columns"),
    "CM-05": ("completeness", "Metadata filled; revision history and sources present"),
    "DI-01": ("diagrams", "Recommended diagrams are present with a source"),
    "DI-02": ("diagrams", "Diagram type, format, title, caption and citations are valid"),
    "DI-03": ("diagrams", f"At most {DIAGRAM_NODE_LIMIT} nodes per diagram"),
    "DI-04": ("diagrams", "Every diagram is referred to in the text"),
    "CT-01": ("content", "Tables are well formed (cells per row, no empty cells)"),
    "CT-02": ("content", "Requirement and business-rule items are complete"),
    "CT-03": ("content", "Citation syntax and source tags are valid"),
    "CT-04": ("content", "Citation locators exist in the cited source"),
    "CT-05": ("content", "Statements carry a citation or a registered TBD"),
    "CT-06": ("content", "TBD markers are registered, used and never bare"),
    "CT-07": ("content", "All bundle conflicts are listed with every value"),
    "CT-08": ("content", "All bundle gaps and open questions are carried as TBDs"),
    "CT-09": ("content", "Numbers and dates come from the bundle"),
    "CT-10": ("content", "No unknown-value words (N/A, TBC)"),
    "CT-11": ("content", "Glossary entries are complete and unique"),
    "CT-12": ("content", "Spec sources and bundle timestamp match the bundle"),
    "RC-01": ("coverage", "Every bundle requirement ID is traced"),
    "RC-02": ("coverage", "Traceability references exist in the document"),
    "RC-03": ("coverage", "Every bundle requirement ID appears in the document body"),
    "RC-04": ("coverage", "Items that cite a requirement are traced from it"),
    "RP-01": ("reporting", "Open TBD count"),
    "RP-02": ("reporting", "Unresolved conflict count"),
    "RP-03": ("reporting", "Sign-off gate"),
}

_CITE_INNER = re.compile(r"S\d+(?::[A-Z]+-\d+)?(?:\s*,\s*S\d+(?::[A-Z]+-\d+)?)*")
_REF_INNER = re.compile(r"[CGQ]-\d{2}")
_BRACKET = re.compile(r"\[([^\]]+)\]")
_TBD_ID = re.compile(r"\bTBD-\d{3}\b")
_BARE_TBD = re.compile(r"\bTBD\b(?!-\d)")
_FACT_CITED = re.compile(r"\[(?:S\d|[CGQ]-\d{2})")
_NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|\+|M\b|B\b|USD)")
_UNKNOWN_WORD = re.compile(r"\bN/A\b|\bTBC\b|to be confirmed", re.I)
_DATE = re.compile(r"\b\d{4}-\d\d-\d\d\b")


@dataclass
class Finding:
    code: str
    severity: str  # ERROR | WARNING | INFO
    section: str
    message: str

    @property
    def layer(self) -> str:
        return CHECKS[self.code][0]


def _text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _walk(node: Any, skip: frozenset[str] = frozenset()):
    """Yield every string value in a nested structure (dict keys listed in `skip` are left out)."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            if key not in skip:
                yield from _walk(value, skip)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value, skip)


def source_chunks(bundle_text: str) -> dict[str, str]:
    """The copied content of each source (bundle section 8, one chunk per '### S<n>: file' heading)."""
    start = re.search(r"^## 8\. .*$", bundle_text, re.M)
    if not start:
        return {}
    rest = bundle_text[start.end():]
    end = re.search(r"^## \d+\. ", rest, re.M)
    if end:
        rest = rest[:end.start()]
    parts = re.split(r"^### (S\d+): .*$", rest, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def _first_line(source: str) -> str:
    for line in source.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("%%") and stripped != "---":
            return stripped
    return ""


def _count_dot_nodes(source: str) -> int:
    body = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    body = re.sub(r"//[^\n]*|#[^\n]*", "", body)
    start, end = body.find("{"), body.rfind("}")
    inner = body[start + 1:end] if start >= 0 and end > start else body
    inner = re.sub(r"\[[^\]]*\]", "", inner)  # attribute lists: labels may hold ';' or '->'
    ids: set[str] = set()
    keywords = {"node", "edge", "graph", "subgraph", "digraph", "strict"}
    for statement in re.split(r"[;\n]", inner):
        statement = statement.strip()
        if not statement or "=" in statement:
            continue
        for part in re.split(r"\s*(?:->|--)\s*", statement):
            part = part.strip()
            if re.fullmatch(r'"[^"]+"|[A-Za-z_]\w*', part) and part not in keywords:
                ids.add(part)
    return len(ids)


def _count_flowchart_nodes(source: str) -> int:
    ids: set[str] = set()
    skip = ("%%", "subgraph", "end", "classDef", "class ", "style", "linkStyle", "direction", "click")
    for line in source.splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith(skip):
            continue
        line = re.sub(r"\|[^|]*\|", "", line)
        line = re.sub(r"--\s[^->]*?\s-->", "-->", line)
        for part in re.split(r"\s*(?:<?-{2,}>?|<?={2,}>?|-\.+-?>?|~~~|&)\s*", line):
            found = re.match(r"([A-Za-z_]\w*)", part.strip())
            if found:
                ids.add(found.group(1))
    return len(ids)


def _count_state_nodes(source: str) -> int:
    names: set[str] = set()
    for line in source.splitlines()[1:]:
        line = line.strip()
        if line.startswith("state "):
            found = re.match(r"state\s+(?:\"[^\"]*\"\s+as\s+)?([A-Za-z_]\w*)", line)
            if found:
                names.add(found.group(1))
            continue
        if "-->" not in line:
            continue
        for side in line.split("-->", 1):
            side = side.split(":", 1)[0].strip()
            if side.startswith("[*]"):
                names.add("[*]")
            else:
                found = re.match(r"([A-Za-z_]\w*)", side)
                if found:
                    names.add(found.group(1))
    return len(names)


def _count_sequence_nodes(source: str) -> int:
    ids = set(re.findall(r"^\s*(?:participant|actor)\s+([A-Za-z_]\w*)", source, re.M))
    message = re.compile(r"^\s*([A-Za-z_]\w*)\s*(?:-{1,2}>>|-{1,2}>|-{1,2}x|-{1,2}\))[+-]?\s*([A-Za-z_]\w*)\s*:", re.M)
    for left, right in message.findall(source):
        ids.update((left, right))
    return len(ids)


def _count_er_nodes(source: str) -> int:
    ids = set(re.findall(r"^\s*([A-Za-z_]\w*)\s*\{", source, re.M))
    relation = re.compile(r"^\s*([A-Za-z_]\w*)\s+[|o}{][|o}{.\-]*[|o}{]\s+([A-Za-z_]\w*)\s*:", re.M)
    for left, right in relation.findall(source):
        ids.update((left, right))
    return len(ids)


def count_diagram_nodes(fmt: str, source: str) -> int | None:
    """Count the nodes of a diagram source (heuristic, not a parser). None when the diagram kind is not counted."""
    source = source or ""
    if fmt == "graphviz":
        return _count_dot_nodes(source)
    if fmt != "mermaid":
        return None
    kind = _first_line(source)
    if kind.startswith(("flowchart", "graph")):
        return _count_flowchart_nodes(source)
    if kind.startswith("stateDiagram"):
        return _count_state_nodes(source)
    if kind.startswith("sequenceDiagram"):
        return _count_sequence_nodes(source)
    if kind.startswith("erDiagram"):
        return _count_er_nodes(source)
    return None


@dataclass
class ValidationReport:
    findings: list[Finding]
    stats: dict[str, Any]
    spec_path: str = "spec.yaml"
    bundle_path: str = "requirements_bundle.md"
    doc_type: str = "FSD"
    toc_source: str = ""
    strict: bool = False
    generated: str = ""

    def of(self, severity: str) -> list[Finding]:
        return [f for f in self.findings if f.severity == severity]

    @property
    def errors(self) -> list[Finding]:
        return self.of("ERROR")

    @property
    def warnings(self) -> list[Finding]:
        return self.of("WARNING")

    @property
    def infos(self) -> list[Finding]:
        return self.of("INFO")

    def passed(self) -> bool:
        return not self.errors and not (self.strict and self.warnings)

    @property
    def status(self) -> str:
        if not self.passed():
            return "FAIL"
        return "PASS_WITH_WARNINGS" if self.warnings else "PASS"

    @property
    def exit_code(self) -> int:
        return EXIT_OK if self.passed() else EXIT_CHECK_FAILED

    def check_results(self) -> list[dict[str, Any]]:
        rows = []
        for code, (layer, title) in CHECKS.items():
            mine = [f for f in self.findings if f.code == code]
            errors = sum(f.severity == "ERROR" for f in mine)
            warnings = sum(f.severity == "WARNING" for f in mine)
            infos = sum(f.severity == "INFO" for f in mine)
            result = "FAIL" if errors else "WARN" if warnings else "INFO" if layer == "reporting" else "PASS"
            rows.append({"code": code, "layer": layer, "title": title, "errors": errors, "warnings": warnings,
                         "infos": infos, "result": result})
        return rows

    def by_layer(self) -> list[dict[str, Any]]:
        rows = []
        for layer in LAYERS:
            mine = [f for f in self.findings if f.layer == layer]
            rows.append({"layer": layer, "checks": sum(1 for v in CHECKS.values() if v[0] == layer),
                         "errors": sum(f.severity == "ERROR" for f in mine),
                         "warnings": sum(f.severity == "WARNING" for f in mine),
                         "infos": sum(f.severity == "INFO" for f in mine)})
        return rows

    def by_section(self, toc_keys: list[str] | None = None) -> list[dict[str, Any]]:
        order = list(toc_keys or [])
        labels = order + sorted({f.section for f in self.findings if f.section not in order})
        rows = []
        for label in labels:
            mine = [f for f in self.findings if f.section == label]
            if mine:
                rows.append({"section": label, "errors": sum(f.severity == "ERROR" for f in mine),
                             "warnings": sum(f.severity == "WARNING" for f in mine),
                             "infos": sum(f.severity == "INFO" for f in mine)})
        return rows

    def render_console(self, show_info: bool = False) -> str:
        s = self.stats
        lines = [f"Validate ({self.doc_type}): {self.spec_path} against {self.bundle_path}",
                 f"  TOC: {self.toc_source}",
                 f"  Checks: {len(CHECKS)}   Errors: {len(self.errors)}   Warnings: {len(self.warnings)}"
                 f"   Info: {len(self.infos)}   Mode: {'strict' if self.strict else 'standard'}"]
        for row in self.by_layer():
            lines.append(f"    {row['layer']:<13} errors {row['errors']:<3} warnings {row['warnings']:<3}")
        for f in self.errors + self.warnings + (self.infos if show_info else []):
            lines.append(f"  {f.severity:<7} [{f.code}] {f.section}: {f.message}")
        lines.append(f"  Open TBDs: {s['tbd_open']} of {s['tbd_total']}   Unresolved conflicts: {s['conflicts_unresolved']} of {s['conflicts_total']}"
                     f"   Requirement IDs traced: {s['requirements_traced']} of {s['requirements_total']}")
        lines.append(f"  Sign-off gate: {s['signoff_status']} (stakeholder sign-off is required before the document is final; "
                     "this is a gate, not an error)")
        lines.append(f"  Result: {self.status}" + (" (strict: warnings fail)" if self.strict else ""))
        return "\n".join(lines)

    def render_markdown(self, toc_keys: list[str] | None = None) -> str:
        s = self.stats
        out = [f"# Spec Validation Report: {self.doc_type}", "",
               md_table(["Field", "Value"], [
                   ["Spec", f"`{self.spec_path}`"], ["Requirements bundle", f"`{self.bundle_path}`"],
                   ["Document type", self.doc_type], ["TOC", self.toc_source],
                   ["Mode", "strict (warnings fail)" if self.strict else "standard"],
                   ["Generated (UTC)", self.generated], ["Tool", "`python scripts/docgen.py validate`"]]), ""]

        out += ["## 1. Result", "",
                f"**{self.status}**: {len(self.errors)} errors, {len(self.warnings)} warnings, {len(self.infos)} information items "
                f"from {len(CHECKS)} checks.", ""]
        if self.status == "PASS":
            out += ["The spec is structurally complete and consistent with the requirements bundle. Open TBDs, unresolved "
                    "conflicts and the sign-off gate (section 3) are reported, not hidden.", ""]

        out += ["## 2. Findings by layer", "", md_table(
            ["Layer", "Checks", "Errors", "Warnings", "Info"],
            [[r["layer"], str(r["checks"]), str(r["errors"]), str(r["warnings"]), str(r["infos"])] for r in self.by_layer()]), ""]

        out += ["## 3. Reporting: open items and sign-off gate", "", md_table(["Measure", "Value"], [
            ["Open TBDs", f"{s['tbd_open']} of {s['tbd_total']} registered"],
            ["Unresolved conflicts", f"{s['conflicts_unresolved']} of {s['conflicts_total']} (all values listed, no winner chosen)"],
            ["Items with a TBD priority", f"{s['priority_tbd']} of {s['items_total']} requirement items"],
            ["Sections", f"{s['sections_populated']} of {s['sections_total']} populated ({s['sections_required']} required)"],
            ["Requirements", f"{s['fr']} functional, {s['nf']} non-functional, {s['brl']} business rules"],
            ["Tables and diagrams", f"{s['tables']} tables, {s['diagrams']} diagrams (limit {DIAGRAM_NODE_LIMIT} nodes each)"],
            ["Requirement IDs traced", f"{s['requirements_traced']} of {s['requirements_total']} bundle IDs"],
            ["Sign-off gate", f"{s['signoff_status']}"]]), "",
            "**Sign-off gate.** Business stakeholder sign-off is required before this document is treated as final. "
            "The gate is shown as information and never as an error: validation cannot grant approval. "
            f"The spec records `metadata.signoff.status = {s['signoff_status']}` and `metadata.status = {s['doc_status']}`. "
            "Only a named person sets `SIGNED_OFF`.", ""]

        out += ["## 4. Checks", "", md_table(["Check", "Layer", "Description", "Result", "Errors", "Warnings"], [
            [r["code"], r["layer"], r["title"], r["result"], str(r["errors"]), str(r["warnings"])] for r in self.check_results()]), ""]

        out += ["## 5. Requirement coverage (reconciliation)", "",
                "Every requirement ID of the bundle must be traced and must appear in the document body.", "",
                md_table(["Source", "IDs in bundle", "Traced", "In document body"], [
                    [tag, str(v["bundle"]), str(v["traced"]), str(v["body"])] for tag, v in s["coverage_by_source"].items()]
                    + [["Total", str(s["requirements_total"]), str(s["requirements_traced"]), str(s["requirements_in_body"])]]), ""]

        sections = self.by_section(toc_keys)
        out += ["## 6. Findings by section", ""]
        out += [md_table(["Section", "Errors", "Warnings", "Info"],
                         [[r["section"], str(r["errors"]), str(r["warnings"]), str(r["infos"])] for r in sections]) if sections
                else "No findings.", ""]

        out += ["## 7. Findings", ""]
        listed = self.errors + self.warnings
        out += [md_table(["Severity", "Check", "Section", "Message"],
                         [[f.severity, f.code, f.section, f.message] for f in listed]) if listed
                else "No errors and no warnings.", ""]
        if self.infos:
            out += ["### Information", "", md_table(["Check", "Section", "Message"],
                                                    [[f.code, f.section, f.message] for f in self.infos]), ""]

        out += ["## 8. How to read this report", "",
                "- **ERROR** blocks the build: fix the spec (never the report) and run `validate` again.",
                "- **WARNING** is a quality issue; `--strict` turns warnings into a failing exit code.",
                "- **INFO** reports open TBDs, unresolved conflicts and the sign-off gate; it never fails a run.",
                "- Exit codes: `0` clean, `1` errors (or warnings with `--strict`), `2` unreadable input.", ""]
        return "\n".join(out)


class SpecValidator:
    """Runs every check of references/spec-schema.md section 8 against one spec, TOC and requirements bundle."""

    def __init__(self, spec: dict[str, Any], toc: Toc, info: BundleInfo, bundle_text: str, spec_dir: Path | None = None):
        self.spec = spec
        self.toc = toc
        self.info = info
        self.bundle = bundle_text
        self.spec_dir = Path(spec_dir) if spec_dir else None
        self.findings: list[Finding] = []
        self.entries = toc.flat()
        self.toc_keys = [e["key"] for e in self.entries]
        sections = spec.get("sections")
        self.sections: dict[str, Any] = sections if isinstance(sections, dict) else {}
        sources = spec.get("sources")
        self.tags = {s["tag"] for s in sources if isinstance(s, dict) and _text(s.get("tag"))} if isinstance(sources, list) else set()
        self.req_owner: dict[str, str] = {}
        for r in info.requirements:
            self.req_owner.setdefault(r["id"], r["source"])
        self.chunks = source_chunks(bundle_text)
        self.doc_ids: set[str] = set()
        self.stats: dict[str, Any] = {}

    # ----- helpers -----

    def add(self, code: str, severity: str, section: str, message: str) -> None:
        item = Finding(code, severity, section, message)
        if item not in self.findings:
            self.findings.append(item)

    def blocks(self):
        for key, section in self.sections.items():
            content = section.get("content") if isinstance(section, dict) else None
            if isinstance(content, list):
                for index, block in enumerate(content):
                    if isinstance(block, dict):
                        yield key, index, block

    def texts(self, diagram_source: bool = False):
        """(section label, string) for all prose in the spec; diagram sources only on request."""
        for key, _, block in self.blocks():
            skip = frozenset({"source"}) if block.get("type") == "diagram" and not diagram_source else frozenset()
            for s in _walk(block, skip):
                yield key, s
        for name in REGISTRY_NAMES:
            for s in _walk(self.spec.get(name)):
                yield f"registry:{name}", s
        for s in _walk(self.spec.get("metadata")):
            yield "metadata", s

    def registry(self, name: str) -> list[dict[str, Any]]:
        value = self.spec.get(name)
        return [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []

    def items(self):
        """(section, block, item) for requirement and business-rule items."""
        for key, _, block in self.blocks():
            if block.get("type") in ("requirements", "business_rules") and isinstance(block.get("items"), list):
                for item in block["items"]:
                    if isinstance(item, dict):
                        yield key, block, item

    def known_tags(self, tags: Any, section: str, label: str, code: str = "CT-02") -> None:
        if not isinstance(tags, list) or not tags:
            self.add(code, "ERROR", section, f"{label}: 'source' must be a non-empty list of source tags")
            return
        for tag in tags:
            if tag not in self.tags:
                self.add(code, "ERROR", section, f"{label}: source tag {tag!r} is not in the source register")

    # ----- run -----

    def run(self) -> ValidationReport:
        self.doc_ids = {i["id"] for _, _, i in self.items() if _text(i.get("id"))}
        self.structure()
        self.completeness()
        self.diagrams()
        self.content()
        self.coverage()
        self.reporting()
        return ValidationReport(findings=self.findings, stats=self.stats, doc_type=self.toc.doc_type, toc_source=self.toc.source)

    # ----- layer 1: structure -----

    def structure(self) -> None:
        spec = self.spec
        for key in spec:
            if key not in TOP_LEVEL_KEYS:
                self.add("ST-01", "ERROR", "(spec)", f"unknown top-level key {key!r} (allowed: {', '.join(TOP_LEVEL_KEYS)})")
        for key in TOP_LEVEL_KEYS:
            if key not in spec:
                self.add("ST-01", "ERROR", "(spec)", f"missing top-level key {key!r}")
        if "sections" in spec and not isinstance(spec["sections"], dict):
            self.add("ST-01", "ERROR", "(spec)", "'sections' must be a mapping of TOC key to section entry")
        for name in REGISTRY_NAMES:
            if name in spec and not isinstance(spec[name], list):
                self.add("ST-01", "ERROR", f"registry:{name}", f"'{name}' must be a list")

        if spec.get("spec_version") != SPEC_VERSION:
            self.add("ST-02", "ERROR", "(spec)", f"spec_version must be {SPEC_VERSION} (got {spec.get('spec_version')!r})")
        if spec.get("document_type") != self.toc.doc_type:
            self.add("ST-02", "ERROR", "(spec)", f"document_type {spec.get('document_type')!r} does not match the TOC ({self.toc.doc_type})")
        if self.info.doc_type != self.toc.doc_type:
            self.add("ST-02", "ERROR", "(spec)", f"the bundle is for {self.info.doc_type} but the TOC is {self.toc.doc_type}")
        toc_block = spec.get("toc")
        if not isinstance(toc_block, dict):
            self.add("ST-02", "ERROR", "(spec)", "'toc' must be a mapping with 'template' and 'version'")
        else:
            if toc_block.get("template") != self.toc.template:
                self.add("ST-02", "WARNING", "(spec)", f"toc.template is {toc_block.get('template')!r} but this run used {self.toc.template!r}"
                                                       " (pass the same --template that init used)")
            if toc_block.get("version") != self.toc.version:
                self.add("ST-02", "WARNING", "(spec)", f"toc.version is {toc_block.get('version')!r}; the TOC is version {self.toc.version}")

        for key in self.toc_keys:
            if key not in self.sections:
                self.add("ST-03", "ERROR", key, "TOC section has no entry in the spec")
        for key in self.sections:
            if key not in self.toc_keys:
                self.add("ST-03", "ERROR", str(key), "section key is not in the TOC (unmatched key; do not add free-form sections)")
        present = [k for k in self.sections if k in self.toc_keys]
        if present != [k for k in self.toc_keys if k in self.sections]:
            self.add("ST-03", "WARNING", "(spec)", "sections are not in TOC order")

        for key, section in self.sections.items():
            if not isinstance(section, dict):
                self.add("ST-04", "ERROR", str(key), "section entry must be a mapping with 'content'")
                continue
            for extra in section:
                if extra not in ("guidance", "not_applicable", "content"):
                    self.add("ST-04", "WARNING", str(key), f"unknown field {extra!r} in the section entry")
            content = section.get("content")
            if not isinstance(content, list):
                self.add("ST-04", "ERROR", str(key), "'content' must be a list of blocks")
                continue
            for index, block in enumerate(content, start=1):
                self.check_block(str(key), index, block)

        self.check_ids()
        self.check_registries()
        self.check_metadata()

    def check_block(self, key: str, index: int, block: Any) -> None:
        where = f"block {index}"
        if not isinstance(block, dict):
            self.add("ST-04", "ERROR", key, f"{where}: a block must be a mapping")
            return
        kind = block.get("type")
        if kind not in BLOCK_TYPES:
            self.add("ST-04", "ERROR", key, f"{where}: unknown block type {kind!r} (allowed: {', '.join(BLOCK_TYPES)})")
            return
        if kind == "paragraph" and not _text(block.get("text")):
            self.add("ST-04", "ERROR", key, f"{where}: paragraph needs non-empty 'text'")
        elif kind == "list":
            items = block.get("items")
            if not isinstance(items, list) or not items or not all(_text(i) for i in items):
                self.add("ST-04", "ERROR", key, f"{where}: list needs 'items', a non-empty list of non-empty strings")
        elif kind == "note":
            if block.get("kind") not in NOTE_KINDS:
                self.add("ST-04", "ERROR", key, f"{where}: note 'kind' must be one of {', '.join(NOTE_KINDS)}")
            if not _text(block.get("text")):
                self.add("ST-04", "ERROR", key, f"{where}: note needs non-empty 'text'")
        elif kind == "table":
            if not isinstance(block.get("columns"), list) or not isinstance(block.get("rows"), list):
                self.add("ST-04", "ERROR", key, f"{where}: table needs 'columns' and 'rows' lists")
        elif kind in ("requirements", "business_rules"):
            if not isinstance(block.get("items"), list) or not block["items"]:
                self.add("ST-04", "ERROR", key, f"{where}: {kind} needs a non-empty 'items' list")
        elif kind == "registry":
            if block.get("registry") not in REGISTRY_NAMES:
                self.add("ST-04", "ERROR", key, f"{where}: registry must be one of {', '.join(REGISTRY_NAMES)}")

    def check_ids(self) -> None:
        seen: dict[str, list[str]] = {}

        def record(prefix: str, value: Any, section: str, expect: str | None = None) -> None:
            if not _text(value):
                self.add("ST-05", "ERROR", section, f"{prefix} ID is missing or empty")
                return
            pattern = expect or ID_PATTERNS[prefix]
            if not re.fullmatch(pattern, value):
                self.add("ST-05", "ERROR", section, f"ID {value!r} does not match the format {pattern}")
            seen.setdefault(value, []).append(section)

        for key, _, block in self.blocks():
            kind = block.get("type")
            if kind in ("table", "requirements", "business_rules"):
                record("T", block.get("id"), key)
            if kind == "diagram":
                record("DG", block.get("id"), key)
            if kind in ("requirements", "business_rules") and isinstance(block.get("items"), list):
                for item in block["items"]:
                    if isinstance(item, dict):
                        record("BRL" if kind == "business_rules" else "FR", item.get("id"), key,
                               ID_PATTERNS["BRL"] if kind == "business_rules" else r"(?:FR|NF)-\d{3}")
        for entry in self.registry("tbd_register"):
            record("TBD", entry.get("id"), "registry:tbd_register")
        for entry in self.registry("conflicts"):
            record("C", entry.get("id"), "registry:conflicts")
        for value, places in seen.items():
            if len(places) > 1:
                self.add("ST-05", "ERROR", places[0], f"ID {value} is used {len(places)} times (IDs are unique across the spec)")

    def check_registries(self) -> None:
        required = {
            "revision_history": ("version", "date", "author", "summary"),
            "sources": ("tag", "file", "role", "authority"),
            "conflicts": ("id", "topic", "values", "status", "decided_by", "tbd"),
            "tbd_register": ("id", "description", "section", "owner", "origin", "source", "status"),
            "glossary": ("term", "definition", "source"),
            "traceability": ("source_tag", "source_id", "statement", "doc_ids", "sections", "test_cases"),
        }
        for name, fields in required.items():
            value = self.spec.get(name)
            if not isinstance(value, list):
                continue
            for n, entry in enumerate(value, start=1):
                if not isinstance(entry, dict):
                    self.add("ST-06", "ERROR", f"registry:{name}", f"entry {n} must be a mapping")
                    continue
                for field_name in fields:
                    if field_name not in entry:
                        self.add("ST-06", "ERROR", f"registry:{name}", f"entry {n} is missing '{field_name}'")

    def check_metadata(self) -> None:
        meta = self.spec.get("metadata")
        if not isinstance(meta, dict):
            self.add("ST-07", "ERROR", "metadata", "'metadata' must be a mapping")
            return
        status = meta.get("status")
        if status not in DOC_STATUS:
            self.add("ST-07", "ERROR", "metadata", f"status must be one of {', '.join(DOC_STATUS)} (got {status!r})")
        date = meta.get("date")
        if _text(date) and not (re.fullmatch(r"\d{4}-\d\d-\d\d", date) or _TBD_ID.fullmatch(date)):
            self.add("ST-07", "ERROR", "metadata", f"date must be YYYY-MM-DD or a TBD-nnn marker (got {date!r})")
        history = [h for h in self.registry("revision_history") if _text(h.get("version"))]
        if history and meta.get("version") != history[-1]["version"]:
            self.add("ST-07", "ERROR", "metadata", f"metadata.version {meta.get('version')!r} differs from the last revision "
                                                   f"history row ({history[-1]['version']!r})")
        sign = meta.get("signoff")
        if not isinstance(sign, dict):
            self.add("ST-07", "ERROR", "metadata", "'signoff' must be a mapping with required, status, approver and date")
            return
        if sign.get("required") is not True:
            self.add("ST-07", "WARNING", "metadata", "signoff.required should be true")
        if sign.get("status") not in ("PENDING", "SIGNED_OFF"):
            self.add("ST-07", "ERROR", "metadata", f"signoff.status must be PENDING or SIGNED_OFF (got {sign.get('status')!r})")
        if status in ("approved", "published") and sign.get("status") != "SIGNED_OFF":
            self.add("ST-07", "ERROR", "metadata", f"status {status!r} requires signoff.status SIGNED_OFF")
        if sign.get("status") == "SIGNED_OFF":
            for field_name in ("approver", "date"):
                value = sign.get(field_name)
                if not _text(value) or _TBD_ID.fullmatch(value):
                    self.add("ST-07", "ERROR", "metadata", f"SIGNED_OFF requires a real signoff.{field_name}, not a TBD")

    # ----- layer 2: completeness -----

    def completeness(self) -> None:
        for entry in self.entries:
            key = entry["key"]
            section = self.sections.get(key)
            if not isinstance(section, dict):
                continue
            content = section.get("content")
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
            real = [b for b in blocks if b.get("type") != "note"]
            na = section.get("not_applicable")
            if entry["required"]:
                if _text(na):
                    self.add("CM-01", "ERROR", key, "a required section cannot be marked not_applicable")
                if not real:
                    self.add("CM-01", "ERROR", key, "required section has no content (a note alone does not count)")
            elif not blocks and not _text(na):
                self.add("CM-02", "WARNING", key, "optional section is empty: write it or set not_applicable with a reason")
            elif blocks and _text(na):
                self.add("CM-02", "WARNING", key, "not_applicable is set although the section has content")
            if not real:
                continue

            expected = REGISTRY_SECTIONS.get(key)
            if expected:
                kinds = [b.get("registry") for b in blocks if b.get("type") == "registry"]
                if expected not in kinds:
                    self.add("CM-03", "ERROR", key, f"section must show the '{expected}' registry with a registry block")
                elif any(k != expected for k in kinds):
                    self.add("CM-03", "WARNING", key, f"registry block(s) {sorted(set(kinds) - {expected})} do not belong to this section")
                elif not self.spec.get(expected):
                    self.add("CM-03", "WARNING", key, f"the '{expected}' registry is empty")
            if key in SECTION_ITEM_BLOCKS:
                kind, prefix = SECTION_ITEM_BLOCKS[key]
                found = [b for b in blocks if b.get("type") == kind]
                if not found:
                    self.add("CM-04", "ERROR", key, f"section must use a '{kind}' block")
                for block in found:
                    for item in block.get("items", []) if isinstance(block.get("items"), list) else []:
                        if isinstance(item, dict) and _text(item.get("id")) and not item["id"].startswith(prefix + "-"):
                            self.add("CM-04", "ERROR", key, f"{item['id']}: items in this section use the {prefix}- prefix")
            if key in TABLE_STYLE_COLUMNS:
                tables = [b for b in blocks if b.get("type") == "table"]
                if not tables:
                    self.add("CM-04", "ERROR", key, f"section must use a table with the columns {TABLE_STYLE_COLUMNS[key]}")
                elif not any(t.get("columns") == TABLE_STYLE_COLUMNS[key] for t in tables):
                    self.add("CM-04", "ERROR", key, f"table columns {tables[0].get('columns')} differ from the schema {TABLE_STYLE_COLUMNS[key]}")

        meta = self.spec.get("metadata")
        if isinstance(meta, dict):
            for field_name in METADATA_FIELDS:
                value = meta.get(field_name)
                if value in (None, "", [], {}) or (isinstance(value, str) and not value.strip()):
                    self.add("CM-05", "ERROR", "metadata", f"metadata.{field_name} is empty (use a TBD-nnn marker for unknown values)")
        if not self.registry("revision_history"):
            self.add("CM-05", "ERROR", "registry:revision_history", "at least one revision history row is required")
        if not self.registry("sources"):
            self.add("CM-05", "ERROR", "registry:sources", "the source register is empty")

    # ----- layer 3: diagrams -----

    def diagram_blocks(self) -> list[tuple[str, dict[str, Any]]]:
        return [(key, b) for key, _, b in self.blocks() if b.get("type") == "diagram"]

    @staticmethod
    def is_stub(block: dict[str, Any]) -> bool:
        if block.get("format") == "drawio":
            return not _text(block.get("source_file"))
        return not _text(block.get("source"))

    def diagrams(self) -> None:
        found = self.diagram_blocks()
        by_id = {b.get("id"): (k, b) for k, b in found}
        prose = " ".join(s for k, _, b in self.blocks() if b.get("type") != "diagram" for s in _walk(b))
        prose += " " + " ".join(s for s in _walk(self.spec.get("metadata")))

        for entry in self.entries:
            for rec in entry["diagrams"]:
                hit = by_id.get(rec["id"])
                if not hit:
                    self.add("DI-01", "WARNING", entry["key"], f"recommended diagram {rec['id']} ({rec['type']}, '{rec['title']}') is missing")
                    continue
                key, block = hit
                if key != entry["key"]:
                    self.add("DI-01", "WARNING", key, f"{rec['id']} is recommended in section {entry['key']}, not here")
                if self.is_stub(block):
                    self.add("DI-01", "WARNING", key, f"{rec['id']} has an empty source (an empty source counts as a missing diagram)")
                if block.get("diagram_type") != rec["type"]:
                    self.add("DI-01", "WARNING", key, f"{rec['id']} has diagram_type {block.get('diagram_type')!r}, recommended {rec['type']!r}")

        for key, block in found:
            ident = block.get("id") or "diagram"
            if self.is_stub(block):
                if not any(ident == r["id"] for e in self.entries for r in e["diagrams"]):
                    self.add("DI-01", "WARNING", key, f"{ident} has an empty source (an empty source counts as a missing diagram)")
                continue
            if block.get("diagram_type") not in DIAGRAM_TYPES:
                self.add("DI-02", "ERROR", key, f"{ident}: diagram_type {block.get('diagram_type')!r} is not one of the 12 types")
            fmt = block.get("format")
            if fmt not in DIAGRAM_FORMATS:
                self.add("DI-02", "ERROR", key, f"{ident}: format {fmt!r} must be one of {', '.join(DIAGRAM_FORMATS)}")
            if not _text(block.get("title")):
                self.add("DI-02", "ERROR", key, f"{ident}: title is missing")
            if not _text(block.get("caption")):
                self.add("DI-02", "ERROR", key, f"{ident}: caption is missing")
            self.known_tags(block.get("cite"), key, ident, "DI-02")
            source = block.get("source") if _text(block.get("source")) else ""
            if fmt == "drawio":
                path = Path(str(block.get("source_file")))
                if self.spec_dir is not None and not (path if path.is_absolute() else self.spec_dir / path).is_file():
                    self.add("DI-02", "ERROR", key, f"{ident}: source_file {block.get('source_file')!r} does not exist")
                continue
            if fmt == "graphviz":
                if not re.match(r"\s*(?:strict\s+)?(?:di)?graph\b", source) or source.count("{") != source.count("}"):
                    self.add("DI-02", "ERROR", key, f"{ident}: Graphviz source must start with graph or digraph and have balanced braces")
            elif fmt == "mermaid" and not _first_line(source).startswith(MERMAID_KINDS):
                self.add("DI-02", "WARNING", key, f"{ident}: Mermaid source starts with {_first_line(source)[:30]!r}, not a known diagram keyword")
            count = count_diagram_nodes(fmt, source)
            if count is None:
                self.add("DI-03", "WARNING", key, f"{ident}: the node count of this diagram kind is not checked")
            elif count > DIAGRAM_NODE_LIMIT:
                self.add("DI-03", "ERROR", key, f"{ident}: {count} nodes exceeds the limit of {DIAGRAM_NODE_LIMIT}; split the figure or use a table")
            elif count == 0:
                self.add("DI-03", "WARNING", key, f"{ident}: no nodes found in the source")
            if _text(block.get("id")) and not re.search(rf"\b{re.escape(block['id'])}\b", prose):
                self.add("DI-04", "WARNING", key, f"{ident} is not referred to in the text")

    # ----- layer 4: content -----

    def content(self) -> None:
        self.check_tables()
        self.check_items()
        self.check_citations()
        self.check_facts()
        self.check_tbds()
        self.check_conflicts()
        self.check_gaps()
        self.check_numbers_and_words()
        self.check_glossary()
        self.check_sources()

    def check_tables(self) -> None:
        for key, _, block in self.blocks():
            if block.get("type") != "table" or not isinstance(block.get("columns"), list) or not isinstance(block.get("rows"), list):
                continue
            ident = block.get("id") or "table"
            columns = block["columns"]
            if not _text(block.get("caption")):
                self.add("CT-01", "ERROR", key, f"{ident}: caption is missing")
            if not columns or not all(_text(c) for c in columns):
                self.add("CT-01", "ERROR", key, f"{ident}: columns must be non-empty strings")
            elif len(set(columns)) != len(columns):
                self.add("CT-01", "WARNING", key, f"{ident}: duplicate column names")
            if not block["rows"]:
                self.add("CT-01", "ERROR", key, f"{ident}: a table needs at least one row")
            for n, row in enumerate(block["rows"], start=1):
                if not isinstance(row, list):
                    self.add("CT-01", "ERROR", key, f"{ident} row {n}: a row must be a list of cells")
                elif len(row) != len(columns):
                    self.add("CT-01", "ERROR", key, f"{ident} row {n}: {len(row)} cells for {len(columns)} columns")
                elif not all(_text(c) for c in row):
                    self.add("CT-01", "ERROR", key, f"{ident} row {n}: empty or non-string cell (use a TBD-nnn marker)")
                elif any("\n" in c for c in row):
                    self.add("CT-01", "WARNING", key, f"{ident} row {n}: a cell holds a line break")

    def check_items(self) -> None:
        for key, block, item in self.items():
            ident = item.get("id") or "item"
            requirement = block.get("type") == "requirements"
            if requirement:
                if not _text(item.get("statement")):
                    self.add("CT-02", "ERROR", key, f"{ident}: statement is missing")
                elif " shall " not in f" {item['statement']} ":
                    self.add("CT-02", "WARNING", key, f"{ident}: write the statement with 'shall' (one testable statement per row)")
                priority = item.get("priority")
                if not (priority in PRIORITIES or (isinstance(priority, str) and _TBD_ID.fullmatch(priority))):
                    self.add("CT-02", "ERROR", key, f"{ident}: priority must be Must, Should, Could, Won't or a TBD-nnn marker (got {priority!r})")
            else:
                for field_name in ("rule", "rationale"):
                    if not _text(item.get(field_name)):
                        self.add("CT-02", "ERROR", key, f"{ident}: {field_name} is missing")
            self.known_tags(item.get("source"), key, ident)
            refs = item.get("source_ref", [])
            if not isinstance(refs, list):
                self.add("CT-02", "ERROR", key, f"{ident}: source_ref must be a list of source IDs")
                continue
            owners = set(item.get("source") or []) if isinstance(item.get("source"), list) else set()
            for ref in refs:
                if not _text(ref) or not re.search(rf"\b{re.escape(ref)}\b", self.bundle):
                    self.add("CT-02", "ERROR", key, f"{ident}: source_ref {ref!r} is not an ID in the requirements bundle")
                elif ref in self.req_owner and self.req_owner[ref] not in owners:
                    self.add("CT-02", "WARNING", key, f"{ident}: cites {ref} (from {self.req_owner[ref]}) but 'source' does not list {self.req_owner[ref]}")

    def check_citations(self) -> None:
        refs = {"C": {c["id"] for c in self.info.conflicts}, "G": {g["id"] for g in self.info.gaps},
                "Q": {q["id"] for q in self.info.questions}}
        done: set[tuple[str, str]] = set()
        for label, text in self.texts():
            for inner in _BRACKET.findall(text):
                citation_like = re.match(r"S\d", inner) or re.match(r"[CGQ]-\d", inner)
                if not citation_like:
                    self.add("CT-03", "WARNING", label, f"unrecognised bracket text [{inner[:40]}]; citations are [S1], [S1, S3], [S2:US-004], [C-01]")
                elif not (_CITE_INNER.fullmatch(inner) or _REF_INNER.fullmatch(inner)):
                    self.add("CT-03", "ERROR", label, f"malformed citation [{inner[:40]}]")
                elif _REF_INNER.fullmatch(inner) and inner not in refs[inner[0]]:
                    self.add("CT-03", "ERROR", label, f"[{inner}] does not exist in the requirements bundle")
            for number in set(re.findall(r"\bS(\d+)\b", text)):
                if f"S{number}" not in self.tags:
                    self.add("CT-03", "ERROR", label, f"source tag S{number} is not in the source register")
            for tag, ident in re.findall(r"\b(S\d+):([A-Z]+-\d+)\b", text):
                if (label, f"{tag}:{ident}") in done or tag not in self.tags:
                    continue
                done.add((label, f"{tag}:{ident}"))
                owner = self.req_owner.get(ident)
                if owner and owner != tag:
                    self.add("CT-04", "ERROR", label, f"[{tag}:{ident}] cites the wrong source: {ident} belongs to {owner}")
                elif tag not in self.chunks:
                    self.add("CT-04", "WARNING", label, f"[{tag}:{ident}] cannot be checked: the bundle has no content for {tag}")
                elif not re.search(rf"\b{re.escape(ident)}\b", self.chunks[tag]):
                    self.add("CT-04", "ERROR", label, f"[{tag}:{ident}]: {ident} is not found in the content of {tag}")

    def check_facts(self) -> None:
        def unit_ok(text: str, table: bool = False) -> bool:
            return bool(_FACT_CITED.search(text) or _TBD_ID.search(text) or (table and "This document" in text))

        for key, index, block in self.blocks():
            kind = block.get("type")
            if kind in ("paragraph", "note") and _text(block.get("text")):
                if not unit_ok(block["text"]):
                    self.add("CT-05", "WARNING", key, f"{kind} {index + 1} has no citation: {block['text'][:60]}...")
            elif kind == "list" and isinstance(block.get("items"), list):
                for n, item in enumerate(block["items"], start=1):
                    if _text(item) and not unit_ok(item):
                        self.add("CT-05", "WARNING", key, f"list item {n} has no citation: {item[:60]}...")
            elif kind == "table" and isinstance(block.get("rows"), list):
                for n, row in enumerate(block["rows"], start=1):
                    if isinstance(row, list) and not unit_ok(" ".join(str(c) for c in row), table=True):
                        self.add("CT-05", "WARNING", key, f"{block.get('id', 'table')} row {n} has no citation: {str(row[0])[:40]}")

    def check_tbds(self) -> None:
        register = {e["id"]: e for e in self.registry("tbd_register") if _text(e.get("id"))}
        used: dict[str, set[str]] = {}
        for key, _, block in self.blocks():
            for s in _walk(block):
                for tid in _TBD_ID.findall(s):
                    used.setdefault(tid, set()).add(key)
        for name in REGISTRY_NAMES:
            skip = frozenset({"id"}) if name == "tbd_register" else frozenset()
            for s in _walk(self.spec.get(name), skip):
                for tid in _TBD_ID.findall(s):
                    used.setdefault(tid, set()).add(f"registry:{name}")
        for s in _walk(self.spec.get("metadata")):
            for tid in _TBD_ID.findall(s):
                used.setdefault(tid, set()).add("metadata")

        for tid in sorted(set(used) - set(register)):
            self.add("CT-06", "ERROR", sorted(used[tid])[0], f"{tid} is used but not registered in tbd_register")
        for tid in sorted(set(register) - set(used)):
            self.add("CT-06", "WARNING", "registry:tbd_register", f"{tid} is registered but never used in the document")

        for tid, entry in register.items():
            section = "registry:tbd_register"
            if not _text(entry.get("description")):
                self.add("CT-06", "ERROR", section, f"{tid}: description is missing")
            if entry.get("section") not in self.toc_keys:
                self.add("CT-06", "ERROR", section, f"{tid}: section {entry.get('section')!r} is not a TOC key")
            if not _text(entry.get("owner")):
                self.add("CT-06", "ERROR", section, f"{tid}: owner is missing (use the literal TBD when unknown)")
            if entry.get("status") not in ("OPEN", "CLOSED"):
                self.add("CT-06", "ERROR", section, f"{tid}: status must be OPEN or CLOSED")
            elif entry["status"] == "CLOSED" and not _text(entry.get("resolution")):
                self.add("CT-06", "ERROR", section, f"{tid}: a CLOSED TBD needs a resolution")
            for field_name in ("origin", "source"):
                if not isinstance(entry.get(field_name), list):
                    self.add("CT-06", "ERROR", section, f"{tid}: {field_name} must be a list")
            if isinstance(entry.get("source"), list):
                for tag in entry["source"]:
                    if tag not in self.tags:
                        self.add("CT-06", "ERROR", section, f"{tid}: source tag {tag!r} is not in the source register")
            bundle_ids = {c["id"] for c in self.info.conflicts} | {g["id"] for g in self.info.gaps} | {q["id"] for q in self.info.questions}
            for origin in entry.get("origin") if isinstance(entry.get("origin"), list) else []:
                if origin not in bundle_ids:
                    self.add("CT-06", "ERROR", section, f"{tid}: origin {origin!r} is not a conflict, gap or question of the bundle")

        for label, text in self.texts():
            if label == "registry:tbd_register" and text == "TBD":
                continue
            if _BARE_TBD.search(text):
                self.add("CT-06", "WARNING", label, f"bare 'TBD' without a number: {text[:60]}")

    def check_conflicts(self) -> None:
        listed = {c["id"]: c for c in self.registry("conflicts") if _text(c.get("id"))}
        registered = {e["id"] for e in self.registry("tbd_register") if _text(e.get("id"))}
        body = " ".join(s for k, s in self.texts() if not k.startswith(("registry:", "metadata")))
        for conflict in self.info.conflicts:
            got = listed.get(conflict["id"])
            if got is None:
                self.add("CT-07", "ERROR", "registry:conflicts", f"bundle conflict {conflict['id']} ({conflict['topic']}) is not listed")
                continue
            if got.get("topic") != conflict["topic"]:
                self.add("CT-07", "ERROR", "registry:conflicts", f"{conflict['id']}: topic {got.get('topic')!r} differs from the bundle ({conflict['topic']!r})")
            values = got.get("values") if isinstance(got.get("values"), list) else []
            have = [(v.get("source"), v.get("location")) for v in values if isinstance(v, dict)]
            for source, location in [(v["source"], v["location"]) for v in conflict["values"]]:
                if (source, location) not in have:
                    self.add("CT-07", "ERROR", "registry:conflicts", f"{conflict['id']}: the value from {source} ({location}) is missing; list every value")
            for want in conflict["values"]:
                match = next((v for v in values if isinstance(v, dict) and (v.get("source"), v.get("location")) == (want["source"], want["location"])), None)
                if match is None:
                    continue
                if is_tbd(want["value"]):
                    if not (isinstance(match.get("value"), str) and _TBD_ID.fullmatch(match["value"])):
                        self.add("CT-07", "ERROR", "registry:conflicts", f"{conflict['id']}: the unknown value from {want['source']} must be a TBD-nnn marker")
                elif normalize_value(str(match.get("value"))) != normalize_value(want["value"]):
                    self.add("CT-07", "ERROR", "registry:conflicts", f"{conflict['id']}: value {match.get('value')!r} from {want['source']} differs from the bundle ({want['value']!r})")
        for ident, got in listed.items():
            if ident not in {c["id"] for c in self.info.conflicts}:
                self.add("CT-07", "WARNING", "registry:conflicts", f"{ident} is not a conflict of the bundle")
            if got.get("status") not in ("UNRESOLVED", "RESOLVED"):
                self.add("CT-07", "ERROR", "registry:conflicts", f"{ident}: status must be UNRESOLVED or RESOLVED")
            elif got["status"] == "RESOLVED":
                if not _text(got.get("decision")):
                    self.add("CT-07", "ERROR", "registry:conflicts", f"{ident}: a RESOLVED conflict needs a 'decision'")
                if not _text(got.get("decided_by")) or _TBD_ID.fullmatch(str(got.get("decided_by"))):
                    self.add("CT-07", "ERROR", "registry:conflicts", f"{ident}: a RESOLVED conflict needs a named 'decided_by'")
            elif _text(got.get("decision")):
                self.add("CT-07", "WARNING", "registry:conflicts", f"{ident}: UNRESOLVED but has a 'decision'")
            if got.get("tbd") not in registered:
                self.add("CT-07", "ERROR", "registry:conflicts", f"{ident}: tbd {got.get('tbd')!r} is not registered in tbd_register")
            if f"[{ident}]" not in body:
                self.add("CT-07", "WARNING", "registry:conflicts", f"{ident} is never cited as [{ident}] in the document body")

    def check_gaps(self) -> None:
        origins = {o for e in self.registry("tbd_register") if isinstance(e.get("origin"), list) for o in e["origin"]}
        for kind, items in (("gap", self.info.gaps), ("open question", self.info.questions)):
            for item in items:
                if item["id"] not in origins:
                    self.add("CT-08", "ERROR", "registry:tbd_register", f"bundle {kind} {item['id']} has no TBD with origin {item['id']}")

    def check_numbers_and_words(self) -> None:
        reported: set[tuple[str, str]] = set()
        for label, text in self.texts():
            for num in _NUMBER.findall(text):
                number = num.strip()
                if (label, number) not in reported and number not in self.bundle and number.rstrip("+%") not in self.bundle:
                    reported.add((label, number))
                    self.add("CT-09", "WARNING", label, f"number {number!r} is not found in the requirements bundle")
            for date in _DATE.findall(text):
                if date not in self.bundle:
                    self.add("CT-09", "WARNING", label, f"date {date} is not found in the requirements bundle (dates are not invented)")
            if _UNKNOWN_WORD.search(text):
                self.add("CT-10", "WARNING", label, f"use a TBD-nnn marker instead of N/A, TBC or 'to be confirmed': {text[:60]}")

    def check_glossary(self) -> None:
        seen: set[str] = set()
        for n, entry in enumerate(self.registry("glossary"), start=1):
            term = entry.get("term")
            if not _text(term) or not _text(entry.get("definition")):
                self.add("CT-11", "ERROR", "registry:glossary", f"entry {n}: term and definition are required")
                continue
            if term.lower() in seen:
                self.add("CT-11", "WARNING", "registry:glossary", f"duplicate term {term!r}")
            seen.add(term.lower())
            self.known_tags(entry.get("source"), "registry:glossary", f"term {term!r}", "CT-11")

    def check_sources(self) -> None:
        mine = [(s.get("tag"), s.get("file")) for s in self.registry("sources")]
        want = [(s["tag"], s["file"]) for s in self.info.sources]
        if mine != want:
            self.add("CT-12", "ERROR", "registry:sources", f"the source register {mine} differs from the bundle {want}; citations would point at the wrong files")
        meta = self.spec.get("metadata")
        bundle_block = meta.get("bundle") if isinstance(meta, dict) else None
        if isinstance(bundle_block, dict) and bundle_block.get("generated") != self.info.generated:
            self.add("CT-12", "WARNING", "metadata", f"metadata.bundle.generated is {bundle_block.get('generated')!r} but the bundle was generated "
                                                     f"{self.info.generated!r}; review the spec against the new bundle")

    # ----- coverage (reconciliation of source requirements to the document) -----

    def coverage(self) -> None:
        trace = {r.get("source_id"): r for r in self.registry("traceability")}
        body = "\n".join(s for key, s in self.texts() if not key.startswith(("registry:", "metadata")))
        by_source: dict[str, dict[str, int]] = {}
        traced = in_body = 0
        for req in self.info.requirements:
            ident, tag = req["id"], req["source"]
            stat = by_source.setdefault(tag, {"bundle": 0, "traced": 0, "body": 0})
            stat["bundle"] += 1
            row = trace.get(ident)
            if row is None:
                self.add("RC-01", "ERROR", "traceability_matrix", f"{ident} ({tag}) is not in the traceability matrix")
            else:
                ok = True
                if row.get("source_tag") != tag:
                    self.add("RC-01", "ERROR", "traceability_matrix", f"{ident}: source_tag {row.get('source_tag')!r} should be {tag!r}")
                    ok = False
                if not row.get("doc_ids") and not row.get("sections"):
                    self.add("RC-01", "ERROR", "traceability_matrix", f"{ident} maps to no document ID and no section")
                    ok = False
                if not row.get("test_cases"):
                    self.add("RC-01", "WARNING", "traceability_matrix", f"{ident} has no test_cases entry (use a TBD-nnn marker)")
                for doc_id in row.get("doc_ids") or []:
                    if doc_id not in self.doc_ids:
                        self.add("RC-02", "ERROR", "traceability_matrix", f"{ident}: document ID {doc_id} does not exist in the document")
                        ok = False
                for section in row.get("sections") or []:
                    if section not in self.toc_keys:
                        self.add("RC-02", "ERROR", "traceability_matrix", f"{ident}: section {section!r} is not a TOC key")
                        ok = False
                traced += ok
                stat["traced"] += ok
            if re.search(rf"\b{re.escape(ident)}\b", body):
                in_body += 1
                stat["body"] += 1
            else:
                self.add("RC-03", "ERROR", "traceability_matrix", f"{ident} ({tag}) does not appear in the document body")
        known = {r["id"] for r in self.info.requirements}
        for ident in trace:
            if ident not in known:
                self.add("RC-01", "WARNING", "traceability_matrix", f"{ident} is traced but is not a requirement ID of the bundle")
        for key, _, item in ((k, b, i) for k, b, i in self.items()):
            for ref in item.get("source_ref") if isinstance(item.get("source_ref"), list) else []:
                row = trace.get(ref)
                if row is not None and item.get("id") not in (row.get("doc_ids") or []):
                    self.add("RC-04", "WARNING", key, f"{item.get('id')} cites {ref} but the traceability row of {ref} does not list it")
        self.stats.update(requirements_total=len(self.info.requirements), requirements_traced=traced,
                          requirements_in_body=in_body, coverage_by_source=by_source)

    # ----- reporting -----

    def reporting(self) -> None:
        register = self.registry("tbd_register")
        open_tbd = [e for e in register if e.get("status") == "OPEN"]
        conflicts = self.registry("conflicts")
        unresolved = [c for c in conflicts if c.get("status") == "UNRESOLVED"]
        sign = (self.spec.get("metadata") or {}).get("signoff") if isinstance(self.spec.get("metadata"), dict) else None
        sign_status = sign.get("status") if isinstance(sign, dict) else "UNKNOWN"
        doc_status = (self.spec.get("metadata") or {}).get("status") if isinstance(self.spec.get("metadata"), dict) else "UNKNOWN"
        items = [i for _, _, i in self.items()]
        blocks = [b for _, _, b in self.blocks()]
        populated = sum(1 for e in self.entries if isinstance(self.sections.get(e["key"]), dict)
                        and (self.sections[e["key"]].get("content") or _text(self.sections[e["key"]].get("not_applicable"))))

        self.add("RP-01", "INFO", "registry:tbd_register", f"{len(open_tbd)} of {len(register)} TBDs are OPEN (reported, not an error)")
        self.add("RP-02", "INFO", "registry:conflicts", f"{len(unresolved)} of {len(conflicts)} conflicts are UNRESOLVED; every value is listed and none is chosen")
        if sign_status == "PENDING":
            self.add("RP-03", "INFO", "metadata", "sign-off gate PENDING: stakeholder sign-off is required before the document is final")
        elif sign_status == "SIGNED_OFF":
            self.add("RP-03", "INFO", "metadata", "sign-off recorded as SIGNED_OFF: confirm that a named person approved it")
        self.stats.update(
            tbd_total=len(register), tbd_open=len(open_tbd), conflicts_total=len(conflicts), conflicts_unresolved=len(unresolved),
            signoff_status=sign_status, doc_status=doc_status,
            priority_tbd=sum(1 for i in items if isinstance(i.get("priority"), str) and _TBD_ID.fullmatch(i["priority"])),
            items_total=sum(1 for _, b, i in self.items() if b.get("type") == "requirements"),
            sections_total=len(self.entries), sections_required=sum(e["required"] for e in self.entries), sections_populated=populated,
            fr=sum(1 for i in items if str(i.get("id", "")).startswith("FR-")), nf=sum(1 for i in items if str(i.get("id", "")).startswith("NF-")),
            brl=sum(1 for i in items if str(i.get("id", "")).startswith("BRL-")),
            tables=sum(1 for b in blocks if b.get("type") == "table"), diagrams=sum(1 for b in blocks if b.get("type") == "diagram"))


def validate_spec(spec: dict[str, Any], toc: Toc, info: BundleInfo, bundle_text: str, spec_path: Path | str = "spec.yaml",
                  bundle_path: Path | str = "requirements_bundle.md", strict: bool = False,
                  generated: str | None = None) -> ValidationReport:
    """Run all checks. `spec` is the parsed spec.yaml, `info` and `bundle_text` come from the requirements bundle."""
    spec_dir = Path(spec_path).resolve().parent if Path(spec_path).exists() else None
    report = SpecValidator(spec, toc, info, bundle_text, spec_dir).run()
    report.spec_path = Path(spec_path).as_posix()
    report.bundle_path = Path(bundle_path).as_posix()
    report.strict = strict
    report.generated = generated or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    return report


# ---------------------------------------------------------------------------
# Build: render the validated spec to DOCX / MD / HTML / PDF with diagrams
# ---------------------------------------------------------------------------

BUILD_FORMATS = ("docx", "md", "html", "pdf")
DOC_TYPE_NAMES = {"FSD": "Functional Specification Document"}
PAGE_TEXT_WIDTH_PT = 470.0      # A4 with 2.2 cm side margins
PAGE_FIGURE_HEIGHT_PT = 560.0   # tallest a figure may be on an A4 page
MIN_LEGIBLE_FONT_PT = 7.0       # smallest diagram text accepted at the printed size
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MERMAID_SCALE = 3               # mmdc pixel scale: sharp when printed
GRAPHVIZ_DPI = 200
NOTE_LABELS = {"assumption": "Assumption", "constraint": "Constraint", "note": "Note", "warning": "Warning"}
REGISTRY_CAPTIONS = {"revision_history": "Revision history", "sources": "Source register", "conflicts": "Conflict register",
                     "tbd_register": "TBD register", "glossary": "Glossary", "traceability": "Requirement traceability matrix"}
INLINE_RE = re.compile(r"\*\*[^*\n]+\*\*|`[^`\n]+`|(?<![\w*])\*[^*\s][^*\n]*?\*(?![\w*])")


def split_runs(text: str) -> list[tuple[str, str]]:
    """Split inline markup into (text, style) runs; style is '', 'b' (bold), 'i' (italic) or 'c' (code)."""
    runs: list[tuple[str, str]] = []
    pos = 0
    for match in INLINE_RE.finditer(text):
        if match.start() > pos:
            runs.append((text[pos:match.start()], ""))
        token = match.group(0)
        if token.startswith("**"):
            runs.append((token[2:-2], "b"))
        elif token.startswith("`"):
            runs.append((token[1:-1], "c"))
        else:
            runs.append((token[1:-1], "i"))
        pos = match.end()
    if pos < len(text):
        runs.append((text[pos:], ""))
    return runs or [("", "")]


def strip_markup(text: str) -> str:
    return "".join(t for t, _ in split_runs(text))


def strip_label(caption: str, label: str) -> str:
    """Remove a hand-written 'Figure 3:' / 'Table 2:' prefix: the build numbers captions itself."""
    cleaned = re.sub(rf"^\s*{label}\s*(?:\d+\s*[:.\-]?|[:.\-])\s*", "", caption, flags=re.I).strip()
    return cleaned or caption.strip()


def md_slug(text: str) -> str:
    return re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def png_size(path: Path) -> tuple[int, int]:
    head = Path(path).read_bytes()[:24]
    if len(head) < 24 or head[:8] != PNG_SIGNATURE:
        raise ValueError(f"{path} is not a PNG file")
    width, height = struct.unpack(">II", head[16:24])
    if width <= 0 or height <= 0:
        raise ValueError(f"{path} has no pixels")
    return width, height


# ----- external tools: Graphviz, Mermaid CLI, a Chromium based browser -----

def _run(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} s"
    except OSError as exc:
        return 127, str(exc)
    return done.returncode, (done.stderr or done.stdout or "").strip()


@dataclass
class Tools:
    """Paths of the optional renderers. A missing tool is reported, never faked."""
    dot: str | None = None
    mmdc: str | None = None
    browser: str | None = None

    @classmethod
    def discover(cls) -> "Tools":
        env = os.environ

        def pick(variable: str, names: list[str], extra: list[Path]) -> str | None:
            override = env.get(variable)
            if override and Path(override).is_file():
                return override
            for name in names:
                found = shutil.which(name)
                if found:
                    return found
            for path in extra:
                if path.is_file():
                    return str(path)
            return None

        program_dirs = [Path(p) for p in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)")) if p]
        app_data, local = env.get("APPDATA"), env.get("LOCALAPPDATA")
        return cls(
            dot=pick("DOCGEN_DOT", ["dot"], [p / "Graphviz" / "bin" / "dot.exe" for p in program_dirs]),
            mmdc=pick("DOCGEN_MMDC", ["mmdc"], [Path(app_data) / "npm" / "mmdc.cmd"] if app_data else []),
            browser=pick("DOCGEN_BROWSER", ["msedge", "chrome", "google-chrome", "chromium", "chromium-browser"],
                         [p / "Microsoft" / "Edge" / "Application" / "msedge.exe" for p in program_dirs]
                         + [p / "Google" / "Chrome" / "Application" / "chrome.exe" for p in program_dirs]
                         + ([Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe"] if local else [])))

    def versions(self) -> dict[str, str]:
        found: dict[str, str] = {}
        if self.dot:
            found["graphviz"] = _run([self.dot, "-V"], 20)[1].splitlines()[0] if self.dot else ""
        if self.mmdc:
            found["mermaid-cli"] = _run([self.mmdc, "--version"], 60)[1].splitlines()[-1]
        if self.browser:
            found["browser"] = Path(self.browser).name
        return found


@dataclass
class DiagramResult:
    id: str
    diagram_type: str
    format: str
    title: str
    status: str                     # RENDERED | NOT_RENDERED | FAILED
    message: str = ""
    source: str = ""
    source_file: str = ""           # relative to the build folder
    image_file: str = ""            # relative to the build folder
    image_path: Path | None = None
    width_px: int = 0
    height_px: int = 0
    natural_w_pt: float = 0.0       # size of the image at 100 % (diagram text at its drawn size)
    natural_h_pt: float = 0.0
    base_font_pt: float = 0.0       # the diagram's own font size
    nodes: int | None = None

    def scale(self, max_w: float = PAGE_TEXT_WIDTH_PT, max_h: float = PAGE_FIGURE_HEIGHT_PT) -> float:
        if not self.natural_w_pt or not self.natural_h_pt:
            return 1.0
        return min(1.0, max_w / self.natural_w_pt, max_h / self.natural_h_pt)

    def display_pt(self) -> tuple[float, float]:
        s = self.scale()
        return self.natural_w_pt * s, self.natural_h_pt * s

    def effective_font_pt(self) -> float:
        return round(self.base_font_pt * self.scale(), 1) if self.status == "RENDERED" else 0.0


def render_diagram(block: dict[str, Any], build_dir: Path, tools: Tools, spec_dir: Path | None, render: bool = True) -> DiagramResult:
    """Write the diagram source into diagrams/ and render it to PNG with Graphviz or Mermaid CLI."""
    ident, fmt = str(block.get("id")), str(block.get("format"))
    result = DiagramResult(id=ident, diagram_type=str(block.get("diagram_type")), format=fmt, title=str(block.get("title") or ident),
                           status="NOT_RENDERED", source=str(block.get("source") or ""))
    result.nodes = count_diagram_nodes(fmt, result.source)
    folder = build_dir / "diagrams"
    folder.mkdir(parents=True, exist_ok=True)

    if fmt == "drawio":
        origin = Path(str(block.get("source_file")))
        origin = origin if origin.is_absolute() or spec_dir is None else spec_dir / origin
        if origin.is_file():
            target = folder / f"{ident}{origin.suffix or '.drawio'}"
            shutil.copyfile(origin, target)
            result.source_file = f"diagrams/{target.name}"
        result.message = "draw.io files are not rendered by build; open the .drawio source"
        return result

    suffix = ".dot" if fmt == "graphviz" else ".mmd"
    source_path = folder / f"{ident}{suffix}"
    source_path.write_text(result.source.rstrip() + "\n", encoding="utf-8", newline="\n")
    result.source_file = f"diagrams/{source_path.name}"
    if not render:
        result.message = "rendering skipped (--skip-diagrams)"
        return result

    image = folder / f"{ident}.png"
    if image.exists():
        image.unlink()
    if fmt == "graphviz":
        if not tools.dot:
            result.message = "Graphviz (dot) not found; set DOCGEN_DOT or install Graphviz"
            return result
        code, message = _run([tools.dot, "-Tpng", f"-Gdpi={GRAPHVIZ_DPI}", "-Gbgcolor=white", "-o", str(image), str(source_path)], 60)
        scale_to_pt = 72.0 / GRAPHVIZ_DPI
        sized = re.search(r"fontsize\s*=\s*\"?(\d+(?:\.\d+)?)", result.source)
        result.base_font_pt = float(sized.group(1)) if sized else 14.0
    else:
        if not tools.mmdc or not tools.browser:
            missing = "Mermaid CLI (mmdc)" if not tools.mmdc else "a Chromium based browser (Edge, Chrome)"
            result.message = f"{missing} not found; set DOCGEN_MMDC / DOCGEN_BROWSER or install it"
            return result
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "puppeteer.json"
            config.write_text(json.dumps({"executablePath": tools.browser, "args": ["--no-sandbox"]}), encoding="utf-8")
            code, message = _run([tools.mmdc, "-i", str(source_path), "-o", str(image), "-p", str(config),
                                  "-s", str(MERMAID_SCALE), "-b", "white", "-q"], 180)
        scale_to_pt = 0.75 / MERMAID_SCALE   # css px -> pt, undoing the pixel scale
        result.base_font_pt = 12.0           # Mermaid draws 16 px text
    if code != 0 or not image.is_file():
        result.status = "FAILED"
        result.message = (message or "the renderer produced no image").splitlines()[-1][:300] if message else "the renderer produced no image"
        return result
    try:
        result.width_px, result.height_px = png_size(image)
    except ValueError as exc:
        result.status, result.message = "FAILED", str(exc)
        return result
    result.status, result.image_path, result.image_file = "RENDERED", image, f"diagrams/{image.name}"
    result.natural_w_pt, result.natural_h_pt = result.width_px * scale_to_pt, result.height_px * scale_to_pt
    return result


# ----- the document model shared by all writers -----

@dataclass
class BuiltDocument:
    title: str
    doc_type: str
    type_name: str
    stem: str
    meta: dict[str, Any]
    cover: list[tuple[str, str]]
    banner: str
    tbd_note: str
    toc: list[dict[str, Any]]
    elements: list[dict[str, Any]]
    tables: list[dict[str, Any]]
    figures: list[dict[str, Any]]
    ids: list[str]                  # every ID that must appear in each rendered file
    generated: str
    footer: str
    signed_off: bool


def registry_table(name: str, spec: dict[str, Any], numbers: dict[str, str], titles: dict[str, str]) -> tuple[list[str], list[list[str]]]:
    entries = [e for e in spec.get(name) or [] if isinstance(e, dict)]
    join = lambda v: ", ".join(str(i) for i in v) if isinstance(v, list) else str(v if v is not None else "")  # noqa: E731
    if name == "revision_history":
        return ["Version", "Date", "Author", "Summary"], [[e["version"], e["date"], e["author"], e["summary"]] for e in entries]
    if name == "sources":
        return ["Tag", "File", "Role", "Authority"], [[e["tag"], e["file"], e["role"], e["authority"]] for e in entries]
    if name == "conflicts":
        rows = []
        for e in entries:
            values = "; ".join(f"{v['source']}: {v['value']} ({v['location']})" for v in e.get("values", []))
            decision = e.get("decision") or "No decision"
            rows.append([e["id"], e["topic"], values, e["status"], f"{decision}\nBy: {e.get('decided_by', '')}", e.get("tbd", "")])
        return ["ID", "Topic", "Values by source", "Status", "Decision", "TBD"], rows
    if name == "tbd_register":
        rows = []
        for e in entries:
            section = e.get("section", "")
            where = f"{numbers.get(section, '')} {titles.get(section, section)}".strip()
            rows.append([e["id"], e["description"], where, e["owner"], join(e.get("origin") or []), e["status"]])
        return ["ID", "Description", "Section", "Owner", "Origin", "Status"], rows
    if name == "glossary":
        return ["Term", "Definition", "Source"], [[e["term"], e["definition"], join(e.get("source") or [])] for e in entries]
    return ["Source", "Source ID", "Statement", "Document IDs", "Sections", "Test cases"], [
        [e["source_tag"], e["source_id"], e["statement"], join(e.get("doc_ids") or []),
         ", ".join(numbers.get(k, k) for k in e.get("sections") or []), join(e.get("test_cases") or [])] for e in entries]


def item_table(block: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    rows = []
    if block["type"] == "requirements":
        for it in block["items"]:
            statement = it["statement"] + (f"\nNote: {it['notes']}" if _text(it.get("notes")) else "")
            rows.append([it["id"], statement, str(it["priority"]), ", ".join(it["source"]), ", ".join(it.get("source_ref") or [])])
        return ["ID", "Requirement", "Priority", "Source", "Source ref"], rows
    for it in block["items"]:
        rows.append([it["id"], it["rule"], it["rationale"], ", ".join(it["source"]), ", ".join(it.get("source_ref") or [])])
    return ["ID", "Rule", "Rationale", "Source", "Source ref"], rows


def assemble_document(spec: dict[str, Any], toc: Toc, results: dict[str, DiagramResult], generated: str,
                      info: BundleInfo | None = None) -> BuiltDocument:
    meta = spec["metadata"]
    entries = toc.flat()
    numbers = {e["key"]: e["number"] for e in entries}
    titles = {e["key"]: e["title"] for e in entries}
    elements: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    figures: list[dict[str, Any]] = []
    ids: list[str] = []

    def add_table(block_id: str, caption: str, columns: list[str], rows: list[list[str]], section: str) -> None:
        number = len(tables) + 1
        label = f"Table {number} ({block_id})" if block_id else f"Table {number}"
        element = {"kind": "table", "number": number, "id": block_id, "label": label, "caption": caption,
                   "columns": columns, "rows": rows, "section": numbers.get(section, "")}
        tables.append(element)
        elements.append(element)
        if block_id:
            ids.append(block_id)

    for entry in entries:
        key = entry["key"]
        section = spec["sections"][key]
        elements.append({"kind": "heading", "level": entry["level"], "number": entry["number"], "title": entry["title"], "key": key})
        if _text(section.get("not_applicable")):
            elements.append({"kind": "not_applicable", "text": section["not_applicable"].strip()})
        for block in section.get("content") or []:
            kind = block["type"]
            if kind in ("paragraph",):
                elements.append({"kind": "paragraph", "text": block["text"].strip()})
            elif kind == "list":
                elements.append({"kind": "list", "ordered": bool(block.get("ordered")), "items": [i.strip() for i in block["items"]]})
            elif kind == "note":
                elements.append({"kind": "note", "note_kind": block["kind"], "label": NOTE_LABELS[block["kind"]], "text": block["text"].strip()})
            elif kind == "table":
                add_table(block["id"], strip_label(block["caption"], "Table"), block["columns"], block["rows"], key)
            elif kind in ("requirements", "business_rules"):
                columns, rows = item_table(block)
                add_table(block["id"], strip_label(block["caption"], "Table"), columns, rows, key)
                ids.extend(i["id"] for i in block["items"])
            elif kind == "registry":
                columns, rows = registry_table(block["registry"], spec, numbers, titles)
                if rows:
                    add_table("", REGISTRY_CAPTIONS[block["registry"]], columns, rows, key)
                else:
                    elements.append({"kind": "paragraph", "text": f"The {REGISTRY_CAPTIONS[block['registry']].lower()} has no entries."})
            elif kind == "diagram":
                number = len(figures) + 1
                result = results.get(block["id"]) or DiagramResult(block["id"], str(block.get("diagram_type")), str(block.get("format")),
                                                                    str(block.get("title")), "NOT_RENDERED", "not rendered",
                                                                    source=str(block.get("source") or ""))
                figure = {"kind": "figure", "number": number, "id": block["id"], "label": f"Figure {number} ({block['id']})",
                          "title": block["title"], "caption": strip_label(block["caption"], "Figure"), "result": result,
                          "section": numbers.get(key, "")}
                figures.append(figure)
                elements.append(figure)
                ids.append(block["id"])

    ids.extend(e["id"] for e in spec.get("tbd_register") or [])
    ids.extend(e["id"] for e in spec.get("conflicts") or [])
    if info is not None:
        ids.extend(r["id"] for r in info.requirements)
    ids = list(dict.fromkeys(ids))

    sign = meta.get("signoff") or {}
    signed_off = sign.get("status") == "SIGNED_OFF"
    status = str(meta.get("status", "draft"))
    if signed_off:
        banner = f"Signed off by {sign.get('approver')} on {sign.get('date')}. Document status: {status}."
    else:
        banner = (f"{status.upper()}: this document is not final. Stakeholder sign-off is required before it is final "
                  f"(sign-off status: {sign.get('status', 'PENDING')}).")
    open_tbd = sum(1 for e in spec.get("tbd_register") or [] if e.get("status") == "OPEN")
    unresolved = sum(1 for c in spec.get("conflicts") or [] if c.get("status") == "UNRESOLVED")
    bundle = meta.get("bundle") or {}
    cover = [("Document type", DOC_TYPE_NAMES.get(toc.doc_type, toc.doc_type)), ("Object", str(meta.get("object_name", ""))),
             ("Programme", str(meta.get("programme", ""))), ("Version", str(meta.get("version", ""))), ("Status", status),
             ("Date", str(meta.get("date", ""))), ("Authors", ", ".join(str(a) for a in meta.get("authors") or [])),
             ("Sign-off", f"{sign.get('status', 'PENDING')} (required: {'yes' if sign.get('required') else 'no'})"),
             ("Approver", str(sign.get("approver", ""))),
             ("Open items", f"{open_tbd} open TBDs, {unresolved} unresolved conflicts"),
             ("Requirements bundle", f"{bundle.get('file', '')}, generated {bundle.get('generated', '')}")]
    tbd_section = numbers.get("tbd_register")
    tbd_note = ("Values written as TBD-nnn are not known yet. Each one is listed in the TBD register"
                + (f" (section {tbd_section})." if tbd_section else "."))
    object_name = str(meta.get("object_name") or meta.get("title") or toc.doc_type)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", f"{toc.doc_type} {object_name}").strip("_") + f"_v{meta.get('version', '0')}"
    return BuiltDocument(
        title=str(meta.get("title") or object_name), doc_type=toc.doc_type, type_name=DOC_TYPE_NAMES.get(toc.doc_type, toc.doc_type),
        stem=stem, meta=meta, cover=cover, banner=banner, tbd_note=tbd_note, toc=entries, elements=elements, tables=tables,
        figures=figures, ids=ids, generated=generated, signed_off=signed_off,
        footer=f"Generated by docgen build from spec.yaml (requirements bundle {bundle.get('generated', '')}) on {generated}.")


# ----- Markdown -----

def md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", "<br>").strip()


def render_markdown_doc(doc: BuiltDocument) -> str:
    out = [f"# {doc.title}", "", f"**{doc.type_name}**", "",
           md_table_raw(["Attribute", "Value"], [[k, v] for k, v in doc.cover]), "", f"> **{doc.banner}**", "", doc.tbd_note, "",
           "**Contents**", ""]
    for e in doc.toc:
        text = f"{e['number']} {e['title']}"
        out.append(f"{'  ' * (e['level'] - 1)}- [{text}](#{md_slug(text)})")
    for heading, items in (("List of tables", doc.tables), ("List of figures", doc.figures)):
        if items:
            out += ["", f"**{heading}**", ""]
            out += [f"- {i['label']}: {i['caption'] if i['kind'] == 'table' else i['title']}" for i in items]
    out.append("")
    for el in doc.elements:
        kind = el["kind"]
        if kind == "heading":
            out += [f"{'#' * (el['level'] + 1)} {el['number']} {el['title']}", ""]
        elif kind == "paragraph":
            out += [el["text"], ""]
        elif kind == "not_applicable":
            out += [f"*Not applicable: {el['text']}*", ""]
        elif kind == "list":
            out += [(f"{n}. {i}" if el["ordered"] else f"- {i}") for n, i in enumerate(el["items"], start=1)] + [""]
        elif kind == "note":
            out += [f"> **{el['label']}.** {el['text']}", ""]
        elif kind == "table":
            out += [f"**{el['label']}: {el['caption']}**", "", md_table_raw(el["columns"], el["rows"]), ""]
        elif kind == "figure":
            r: DiagramResult = el["result"]
            if r.status == "RENDERED":
                out += [f"![{el['label']}: {el['title']}]({r.image_file})", ""]
            else:
                language = "dot" if r.format == "graphviz" else "mermaid"
                out += [f"*The diagram image is not available ({r.message}). Diagram source:*", "", f"```{language}", r.source.rstrip(), "```", ""]
            out += [f"*{el['label']}: {el['caption']}*", ""]
    out += ["---", "", f"*{doc.footer}*", ""]
    return "\n".join(out)


def md_table_raw(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(md_cell(h) for h in header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(md_cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


# ----- HTML (also the source of the PDF) -----

HTML_CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; @bottom-center { content: "Page " counter(page) " of " counter(pages); font: 9pt Calibri, Arial, sans-serif; color: #555; } }
body { font: 10.5pt/1.45 Calibri, "Segoe UI", Arial, sans-serif; color: #1f2328; max-width: 960px; margin: 0 auto; padding: 16px; }
h1.title { font-size: 28pt; color: #1F3864; margin: 80px 0 4px; }
h2 { font-size: 16pt; color: #1F3864; margin: 22px 0 6px; break-after: avoid; }
h3 { font-size: 13pt; color: #2E5597; margin: 16px 0 6px; break-after: avoid; }
.type { font-size: 14pt; color: #44546A; margin-bottom: 18px; }
.banner { background: #FFF4CE; border-left: 5px solid #D9A400; padding: 8px 12px; margin: 16px 0; font-weight: 600; }
.note { background: #F2F5FA; border-left: 4px solid #2E5597; padding: 6px 10px; margin: 8px 0; }
.note.warning { background: #FDECEA; border-left-color: #C0392B; }
table { border-collapse: collapse; width: 100%; margin: 4px 0 14px; font-size: 8.5pt; }
th { background: #1F3864; color: #fff; text-align: left; padding: 4px 6px; }
td { border: 1px solid #b8c0cc; padding: 3px 6px; vertical-align: top; }
tr:nth-child(even) td { background: #F2F5FA; }
thead { display: table-header-group; } tr { break-inside: avoid; }
table.cover td:first-child { background: #E4EAF3; font-weight: 600; width: 30%; }
figure { margin: 10px 0 16px; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 640px; }
figcaption, .caption { font-size: 9pt; font-style: italic; color: #44546A; }
.caption { font-weight: 600; font-style: normal; margin: 8px 0 2px; break-after: avoid; }
pre { background: #F6F8FA; border: 1px solid #d0d7de; padding: 8px; font-size: 8.5pt; text-align: left; white-space: pre-wrap; }
code { font-family: Consolas, monospace; font-size: 9.5pt; }
.toc ul { list-style: none; padding-left: 18px; margin: 2px 0; } .toc > ul { padding-left: 0; } .toc a { color: #1F3864; text-decoration: none; }
.cover-page { break-after: page; } .footer { color: #667; font-size: 8.5pt; border-top: 1px solid #ccd; margin-top: 24px; padding-top: 6px; }
"""


def html_inline(text: str) -> str:
    out = []
    for piece, style in split_runs(text):
        safe = html.escape(piece, quote=False)
        out.append({"b": f"<strong>{safe}</strong>", "i": f"<em>{safe}</em>", "c": f"<code>{safe}</code>"}.get(style, safe))
    return "".join(out)


def html_cell(value: Any) -> str:
    return "<br>".join(html_inline(line) for line in str(value).split("\n"))


def html_table(columns: list[str], rows: list[list[str]], css: str = "") -> str:
    head = "".join(f"<th>{html.escape(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{html_cell(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f'<table class="{css}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def render_html_doc(doc: BuiltDocument) -> str:
    anchor = lambda number: "s-" + number.replace(".", "-")  # noqa: E731
    out = [f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{html.escape(doc.title)}</title><style>{HTML_CSS}</style></head><body>',
           '<div class="cover-page">', f'<h1 class="title">{html.escape(doc.title)}</h1>', f'<div class="type">{html.escape(doc.type_name)}</div>',
           html_table(["Attribute", "Value"], [[k, v] for k, v in doc.cover], "cover"), f'<div class="banner">{html.escape(doc.banner)}</div>',
           f"<p>{html.escape(doc.tbd_note)}</p></div>", '<div class="toc"><h2>Contents</h2><ul>']
    for e in doc.toc:
        out.append(f'<li style="margin-left:{(e["level"] - 1) * 18}px"><a href="#{anchor(e["number"])}">{e["number"]} {html.escape(e["title"])}</a></li>')
    out.append("</ul>")
    for heading, items in (("List of tables", doc.tables), ("List of figures", doc.figures)):
        if items:
            out.append(f"<h3>{heading}</h3><ul>")
            out += [f"<li>{html.escape(i['label'])}: {html.escape(i['caption'] if i['kind'] == 'table' else i['title'])}</li>" for i in items]
            out.append("</ul>")
    out.append("</div>")
    for el in doc.elements:
        kind = el["kind"]
        if kind == "heading":
            out.append(f'<h{el["level"] + 1} id="{anchor(el["number"])}">{el["number"]} {html.escape(el["title"])}</h{el["level"] + 1}>')
        elif kind == "paragraph":
            out.append(f"<p>{html_inline(el['text'])}</p>")
        elif kind == "not_applicable":
            out.append(f"<p><em>Not applicable: {html.escape(el['text'])}</em></p>")
        elif kind == "list":
            tag = "ol" if el["ordered"] else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{html_inline(i)}</li>" for i in el["items"]) + f"</{tag}>")
        elif kind == "note":
            out.append(f'<div class="note {el["note_kind"]}"><strong>{el["label"]}.</strong> {html_inline(el["text"])}</div>')
        elif kind == "table":
            out.append(f'<div class="caption">{html.escape(el["label"])}: {html_inline(el["caption"])}</div>' + html_table(el["columns"], el["rows"]))
        elif kind == "figure":
            r: DiagramResult = el["result"]
            if r.status == "RENDERED":
                data = base64.b64encode(r.image_path.read_bytes()).decode("ascii")
                inner = f'<img alt="{html.escape(el["label"] + ": " + el["title"])}" src="data:image/png;base64,{data}">'
            else:
                inner = (f"<p><em>The diagram image is not available ({html.escape(r.message)}). Diagram source:</em></p>"
                         f"<pre>{html.escape(r.source.rstrip())}</pre>")
            out.append(f"<figure>{inner}<figcaption>{html.escape(el['label'])}: {html_inline(el['caption'])}</figcaption></figure>")
    out.append(f'<div class="footer">{html.escape(doc.footer)}</div></body></html>')
    return "\n".join(out)


def html_to_pdf(browser: str, html_path: Path, pdf_path: Path) -> tuple[bool, str]:
    """Print the HTML with a headless Chromium based browser. Best effort."""
    pdf_path = Path(pdf_path).resolve()  # the browser resolves a relative path against its own working directory
    if pdf_path.exists():
        pdf_path.unlink()
    with tempfile.TemporaryDirectory() as profile:
        code, message = _run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                              f"--user-data-dir={profile}", f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()], 180)
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        return False, (message.splitlines()[-1][:300] if message else f"the browser exited with code {code} and wrote no PDF")
    return True, ""


# ----- DOCX -----

def docx_column_widths(columns: list[str], rows: list[list[str]], total_cm: float) -> list[float]:
    weights = []
    for i, name in enumerate(columns):
        lengths = sorted(max(len(line) for line in strip_markup(str(r[i])).split("\n")) if i < len(r) else 0 for r in rows) or [0]
        typical = lengths[min(len(lengths) - 1, int(len(lengths) * 0.8))]
        weights.append(max(7.0, len(name) * 0.9, min(float(typical), 55.0)))
    total = sum(weights)
    widths = [max(1.5, total_cm * w / total) for w in weights]
    scale = total_cm / sum(widths)
    return [w * scale for w in widths]


def write_docx(doc: BuiltDocument, path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    d = Document()
    section = d.sections[0]
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(2.2)
    text_width_cm = 21.0 - 4.4

    def set_font(style: Any, name: str) -> None:
        style.font.name = name
        rfonts = style.element.get_or_add_rPr().find(qn("w:rFonts"))
        if rfonts is not None:
            for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                rfonts.attrib.pop(qn(attribute), None)
            rfonts.set(qn("w:eastAsia"), name)

    normal = d.styles["Normal"]
    set_font(normal, "Calibri")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for name, size, color, before in (("Heading 1", 16, "1F3864", 18), ("Heading 2", 13, "2E5597", 12)):
        style = d.styles[name]
        set_font(style, "Calibri")
        style.font.size, style.font.bold = Pt(size), True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(6)
        style.paragraph_format.keep_with_next = True
    caption_style = d.styles["Caption"]
    set_font(caption_style, "Calibri")
    caption_style.font.size, caption_style.font.italic, caption_style.font.bold = Pt(9), True, False
    caption_style.font.color.rgb = RGBColor.from_string("44546A")

    def add_runs(paragraph: Any, text: str, size: float | None = None, bold: bool = False, color: str | None = None) -> None:
        for piece, style in split_runs(text):
            run = paragraph.add_run(piece)
            run.bold = bold or style == "b"
            run.italic = style == "i" or None
            if style == "c":
                run.font.name = "Consolas"
                run.font.size = Pt((size or 10.5) - 1)
            elif size:
                run.font.size = Pt(size)
            if color:
                run.font.color.rgb = RGBColor.from_string(color)

    # Children that must follow w:shd in CT_TcPr / CT_PPr (schema order).
    shd_successors = {
        "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark",
        "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:overflowPunct",
        "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd",
        "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
        "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr",
        "w:sectPr", "w:pPrChange",
    }

    def shade(element: Any, fill: str) -> None:
        for existing in element.findall(qn("w:shd")):
            element.remove(existing)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill)
        later = {qn(name) for name in shd_successors}
        for child in element:
            if child.tag in later:
                child.addprevious(shd)
                return
        element.append(shd)

    def shade_paragraph(paragraph: Any, fill: str, bar: str) -> None:
        ppr = paragraph._p.get_or_add_pPr()
        border = OxmlElement("w:pBdr")
        left = OxmlElement("w:left")
        for key, value in (("w:val", "single"), ("w:sz", "24"), ("w:space", "6"), ("w:color", bar)):
            left.set(qn(key), value)
        border.append(left)
        ppr.append(border)
        shade(ppr, fill)
        paragraph.paragraph_format.left_indent = Cm(0.3)

    def field(paragraph: Any, instruction: str, placeholder: str = "1") -> None:
        for kind, text in (("begin", None), ("instr", instruction), ("separate", None), ("text", placeholder), ("end", None)):
            run = paragraph.add_run()
            if kind == "instr":
                node = OxmlElement("w:instrText")
                node.set(qn("xml:space"), "preserve")
                node.text = text
                run._r.append(node)
            elif kind == "text":
                run.text = text
            else:
                node = OxmlElement("w:fldChar")
                node.set(qn("w:fldCharType"), kind)
                run._r.append(node)

    def make_table(columns: list[str], rows: list[list[str]], widths: list[float], header_fill: str = "1F3864", size: float = 8.5) -> Any:
        table = d.add_table(rows=1, cols=len(columns))
        table.style = "Table Grid"
        table.autofit = False
        for i, name in enumerate(columns):
            cell = table.rows[0].cells[i]
            cell.width = Cm(widths[i])
            shade(cell._tc.get_or_add_tcPr(), header_fill)
            add_runs(cell.paragraphs[0], name, size=size, bold=True, color="FFFFFF")
            cell.paragraphs[0].paragraph_format.space_after = Pt(2)
        repeat = OxmlElement("w:tblHeader")
        table.rows[0]._tr.get_or_add_trPr().append(repeat)
        for n, row in enumerate(rows):
            cells = table.add_row().cells
            keep = OxmlElement("w:cantSplit")
            table.rows[-1]._tr.get_or_add_trPr().append(keep)
            for i, value in enumerate(row):
                cells[i].width = Cm(widths[i])
                if n % 2 == 1:
                    shade(cells[i]._tc.get_or_add_tcPr(), "F2F5FA")
                for j, line in enumerate(str(value).split("\n")):
                    paragraph = cells[i].paragraphs[0] if j == 0 else cells[i].add_paragraph()
                    paragraph.paragraph_format.space_after = Pt(2)
                    add_runs(paragraph, line, size=size)
        return table

    # cover page
    for _ in range(3):
        d.add_paragraph()
    add_runs(d.add_paragraph(), doc.title, size=28, bold=True, color="1F3864")
    add_runs(d.add_paragraph(), doc.type_name, size=15, color="44546A")
    d.add_paragraph()
    cover = make_table(["Attribute", "Value"], [[k, v] for k, v in doc.cover], [5.0, text_width_cm - 5.0], size=9.5)
    for row in cover.rows[1:]:
        shade(row.cells[0]._tc.get_or_add_tcPr(), "E4EAF3")
        for run in row.cells[0].paragraphs[0].runs:
            run.bold = True
    d.add_paragraph()
    banner = d.add_paragraph()
    add_runs(banner, doc.banner, size=10.5, bold=True)
    shade_paragraph(banner, "FFF4CE" if not doc.signed_off else "E3F4E6", "D9A400" if not doc.signed_off else "2E8B57")
    add_runs(d.add_paragraph(), doc.tbd_note, size=9.5)
    d.add_page_break()

    # contents, list of tables, list of figures (static entries inside a TOC field, so Word can refresh page numbers)
    add_runs(d.add_paragraph(), "Contents", size=16, bold=True, color="1F3864")
    first = True
    last = None
    for e in doc.toc:
        paragraph = d.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.6 * (e["level"] - 1))
        paragraph.paragraph_format.space_after = Pt(1)
        if first:
            for kind, text in (("begin", None), ("instr", ' TOC \\o "1-2" \\h \\z \\u '), ("separate", None)):
                run = paragraph.add_run()
                if kind == "instr":
                    node = OxmlElement("w:instrText")
                    node.set(qn("xml:space"), "preserve")
                    node.text = text
                else:
                    node = OxmlElement("w:fldChar")
                    node.set(qn("w:fldCharType"), kind)
                run._r.append(node)
            first = False
        add_runs(paragraph, f"{e['number']}  {e['title']}", size=10, bold=e["level"] == 1)
        last = paragraph
    if last is not None:
        node = OxmlElement("w:fldChar")
        node.set(qn("w:fldCharType"), "end")
        last.add_run()._r.append(node)
    note = d.add_paragraph()
    add_runs(note, "In Word, right-click the contents and choose Update field to add page numbers.", size=8.5, color="667085")
    note.runs[0].italic = True
    for heading, items in (("List of tables", doc.tables), ("List of figures", doc.figures)):
        if items:
            add_runs(d.add_paragraph(), heading, size=13, bold=True, color="2E5597")
            for item in items:
                paragraph = d.add_paragraph()
                paragraph.paragraph_format.space_after = Pt(1)
                add_runs(paragraph, f"{item['label']}: {item['caption'] if item['kind'] == 'table' else item['title']}", size=9.5)
    d.add_page_break()

    # body
    for el in doc.elements:
        kind = el["kind"]
        if kind == "heading":
            d.add_heading(f"{el['number']} {el['title']}", level=el["level"])
        elif kind == "paragraph":
            add_runs(d.add_paragraph(), el["text"])
        elif kind == "not_applicable":
            paragraph = d.add_paragraph()
            add_runs(paragraph, f"Not applicable: {el['text']}")
            for run in paragraph.runs:
                run.italic = True
        elif kind == "list":
            for n, item in enumerate(el["items"], start=1):
                if el["ordered"]:
                    paragraph = d.add_paragraph()
                    paragraph.paragraph_format.left_indent = Cm(0.9)
                    paragraph.paragraph_format.first_line_indent = Cm(-0.6)
                    add_runs(paragraph, f"{n}.  {item}")
                else:
                    add_runs(d.add_paragraph(style="List Bullet"), item)
                d.paragraphs[-1].paragraph_format.space_after = Pt(2)
        elif kind == "note":
            paragraph = d.add_paragraph()
            add_runs(paragraph, f"{el['label']}. ", bold=True)
            add_runs(paragraph, el["text"])
            shade_paragraph(paragraph, "FDECEA" if el["note_kind"] == "warning" else "F2F5FA", "C0392B" if el["note_kind"] == "warning" else "2E5597")
        elif kind == "table":
            caption = d.add_paragraph(style="Caption")
            add_runs(caption, f"{el['label']}: {el['caption']}")
            caption.paragraph_format.keep_with_next = True
            make_table(el["columns"], el["rows"], docx_column_widths(el["columns"], el["rows"], text_width_cm))
            d.add_paragraph().paragraph_format.space_after = Pt(2)
        elif kind == "figure":
            r: DiagramResult = el["result"]
            if r.status == "RENDERED":
                paragraph = d.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.keep_with_next = True
                width_pt, _ = r.display_pt()
                paragraph.add_run().add_picture(str(r.image_path), width=Pt(width_pt))
            else:
                paragraph = d.add_paragraph()
                add_runs(paragraph, f"The diagram image is not available ({r.message}). Diagram source:", bold=True)
                shade_paragraph(paragraph, "FFF4CE", "D9A400")
                for line in r.source.rstrip().splitlines():
                    code = d.add_paragraph()
                    code.paragraph_format.space_after = Pt(0)
                    run = code.add_run(line)
                    run.font.name, run.font.size = "Consolas", Pt(8)
            caption = d.add_paragraph(style="Caption")
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(caption, f"{el['label']}: {el['caption']}")

    add_runs(d.add_paragraph(), doc.footer, size=8.5, color="667085")

    # header and footer (the cover page has none)
    section.different_first_page_header_footer = True
    header = section.header.paragraphs[0]
    add_runs(header, f"{doc.title}   |   {doc.meta.get('status', 'draft').upper()}   |   version {doc.meta.get('version', '')}", size=8.5, color="667085")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_runs(footer, "Page ", size=8.5, color="667085")
    field(footer, " PAGE ")
    add_runs(footer, " of ", size=8.5, color="667085")
    field(footer, " NUMPAGES ")

    props = d.core_properties
    props.title, props.subject = doc.title, doc.type_name
    props.author = props.last_modified_by = "docgen build"
    props.comments = doc.footer
    stamp = datetime.strptime(doc.generated, "%Y-%m-%d %H:%M:%SZ")
    props.created = props.modified = stamp
    d.save(str(path))


# ----- post build verification -----

def docx_text(path: Path) -> str:
    from docx import Document
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


@dataclass
class BuildResult:
    out_dir: Path
    document: BuiltDocument | None
    validation: ValidationReport
    diagrams: list[DiagramResult] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    tools: dict[str, str] = field(default_factory=dict)
    revisions: list[dict[str, Any]] = field(default_factory=list)
    strict: bool = False
    generated: str = ""

    @property
    def status(self) -> str:
        if self.errors or any(c["result"] == "FAIL" for c in self.checks):
            return "FAILED"
        return "BUILT_WITH_WARNINGS" if (self.warnings or any(c["result"] == "WARN" for c in self.checks)) else "BUILT"

    @property
    def exit_code(self) -> int:
        return EXIT_CHECK_FAILED if self.status == "FAILED" else EXIT_OK


def verify_build(result: BuildResult, formats: list[str], info: BundleInfo | None) -> None:
    """Open every file that was written and check it against the document model."""
    doc = result.document
    assert doc is not None
    checks = result.checks
    by_format = {f["format"]: f for f in result.files if f["status"] != "WRITTEN" or (result.out_dir / f["name"]).is_file()}  # BV-01 reports the missing ones

    def add(code: str, ok: bool | None, message: str) -> None:
        checks.append({"id": code, "result": "PASS" if ok else ("WARN" if ok is None else "FAIL"), "message": message})

    missing = [f["name"] for f in result.files if f["status"] == "WRITTEN" and not (result.out_dir / f["name"]).is_file()]
    empty = [f["name"] for f in result.files if f["status"] == "WRITTEN" and (result.out_dir / f["name"]).is_file()
             and (result.out_dir / f["name"]).stat().st_size == 0]
    skipped = [f"{f['format']} ({f['note']})" for f in result.files if f["status"] != "WRITTEN"]
    add("BV-01", not missing and not empty, f"{sum(f['status'] == 'WRITTEN' for f in result.files)} of {len(formats)} requested files written"
        + (f"; not written: {', '.join(skipped)}" if skipped else "") + (f"; missing or empty: {', '.join(missing + empty)}" if missing + empty else ""))
    texts: dict[str, str] = {}
    banner_marker = "sign-off" if not doc.signed_off else "signed off"
    n_sections, n_tables = len(doc.toc), len(doc.tables)
    rendered = [f for f in doc.figures if f["result"].status == "RENDERED"]

    if "docx" in by_format and by_format["docx"]["status"] == "WRITTEN":
        path = result.out_dir / by_format["docx"]["name"]
        try:
            import zipfile
            from docx import Document
            with zipfile.ZipFile(path) as archive:
                bad = archive.testzip()
            d = Document(str(path))
            headings = [p for p in d.paragraphs if p.style.name.startswith("Heading")]
            images = len(d.inline_shapes)
            problems = []
            if bad:
                problems.append(f"corrupt member {bad}")
            if len(headings) != n_sections:
                problems.append(f"{len(headings)} headings for {n_sections} sections")
            if len(d.tables) != n_tables + 1:
                problems.append(f"{len(d.tables)} tables for {n_tables} plus the cover table")
            if images != len(rendered):
                problems.append(f"{images} images for {len(rendered)} rendered figures")
            texts["docx"] = docx_text(path)
            add("BV-02", not problems, f"DOCX opens: {len(headings)} headings, {len(d.tables)} tables, {images} images" + (f"; {'; '.join(problems)}" if problems else ""))
        except Exception as exc:  # noqa: BLE001 - any failure to open is a failed check
            add("BV-02", False, f"DOCX does not open: {exc}")
    if "md" in by_format and by_format["md"]["status"] == "WRITTEN":
        path = result.out_dir / by_format["md"]["name"]
        text = path.read_text(encoding="utf-8")
        texts["md"] = text
        headings = re.findall(r"^#{2,3} \d", text, flags=re.M)
        links = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
        broken = [link for link in links if not (result.out_dir / link).is_file()]
        problems = []
        if len(headings) != n_sections:
            problems.append(f"{len(headings)} headings for {n_sections} sections")
        if broken:
            problems.append(f"broken image links {broken}")
        if len(links) != len(rendered):
            problems.append(f"{len(links)} image links for {len(rendered)} rendered figures")
        add("BV-03", not problems, f"Markdown: {len(headings)} headings, {len(links)} image links" + (f"; {'; '.join(problems)}" if problems else ""))
    if "html" in by_format and by_format["html"]["status"] == "WRITTEN":
        text = (result.out_dir / by_format["html"]["name"]).read_text(encoding="utf-8")
        texts["html"] = re.sub(r"<[^>]+>", " ", html.unescape(text))
        embedded = len(re.findall(r'src="data:image/png;base64,', text))
        headings = len(re.findall(r'<h[23] id="s-', text))
        problems = []
        if headings != n_sections:
            problems.append(f"{headings} headings for {n_sections} sections")
        if embedded != len(rendered):
            problems.append(f"{embedded} embedded images for {len(rendered)} rendered figures")
        add("BV-04", not problems, f"HTML: {headings} headings, {embedded} embedded images" + (f"; {'; '.join(problems)}" if problems else ""))
    if "pdf" in by_format and by_format["pdf"]["status"] == "WRITTEN":
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(result.out_dir / by_format["pdf"]["name"]))
            texts["pdf"] = unicodedata.normalize("NFKC", "\n".join((page.extract_text() or "") for page in reader.pages))  # undo ligatures (ff, fi)
            ok = len(reader.pages) > 0 and squash(doc.title) in squash(texts["pdf"])
            add("BV-05", ok, f"PDF opens: {len(reader.pages)} pages" + ("" if ok else "; title not found in the text"))
        except Exception as exc:  # noqa: BLE001
            add("BV-05", False, f"PDF does not open: {exc}")

    absent = {fmt: [i for i in doc.ids if squash(i) not in squash(text)] for fmt, text in texts.items()}
    bad = {fmt: ids for fmt, ids in absent.items() if ids}
    add("BV-06", not bad, f"all {len(doc.ids)} document and requirement IDs are present in {', '.join(texts) or 'no file'}"
        + ("" if not bad else "; missing: " + "; ".join(f"{fmt}: {', '.join(ids[:5])}" for fmt, ids in bad.items())))

    invalid = []
    for figure in rendered:
        try:
            png_size(figure["result"].image_path)
        except (ValueError, OSError) as exc:
            invalid.append(f"{figure['id']}: {exc}")
    unrendered = [f"{f['id']} ({f['result'].message})" for f in doc.figures if f["result"].status != "RENDERED"]
    add("BV-07", not invalid and not unrendered or (None if unrendered and not invalid else False),
        f"{len(rendered)} of {len(doc.figures)} diagrams rendered as valid PNG images" + (f"; not rendered: {'; '.join(unrendered)}" if unrendered else "")
        + (f"; invalid: {'; '.join(invalid)}" if invalid else ""))
    small = [f"{f['id']} {f['result'].effective_font_pt()} pt" for f in rendered if f["result"].effective_font_pt() < MIN_LEGIBLE_FONT_PT]
    smallest = min((f["result"].effective_font_pt() for f in rendered), default=0.0)
    add("BV-08", True if not small else None, f"smallest diagram text is {smallest} pt on an A4 page (minimum {MIN_LEGIBLE_FONT_PT} pt)"
        + (f"; too small: {', '.join(small)} (split the figure or shorten the labels)" if small else ""))
    unmarked = [fmt for fmt, text in texts.items() if squash(banner_marker) not in squash(text).lower()]
    add("BV-09", not unmarked, f"sign-off status is shown in every file ({'signed off' if doc.signed_off else 'draft banner, sign-off PENDING'})"
        + (f"; missing in {', '.join(unmarked)}" if unmarked else ""))


def render_build_report(result: BuildResult, formats: list[str]) -> str:
    doc, v = result.document, result.validation
    assert doc is not None
    out = [f"# Build Report: {doc.title}", "",
           md_table(["Field", "Value"], [["Result", f"**{result.status}**"], ["Document", f"{doc.type_name}, version {doc.meta.get('version')}, status {doc.meta.get('status')}"],
                                         ["Generated (UTC)", result.generated], ["Formats", ", ".join(formats)],
                                         ["Validation", f"{v.status} ({len(v.errors)} errors, {len(v.warnings)} warnings, {len(v.infos)} information items)"
                                          + (", strict" if result.strict else "")],
                                         ["Tool", "`python scripts/docgen.py build`"],
                                         ["Renderers", ", ".join(f"{k}: {val}" for k, val in result.tools.items()) or "none found"]]), "",
           "## 1. Files", "",
           md_table(["File", "Format", "Status", "Size (bytes)", "SHA-256 (first 16)", "Note"],
                    [[f["name"], f["format"], f["status"], str(f.get("bytes", "")), f.get("sha256", "")[:16], f.get("note", "")] for f in result.files]), "",
           "## 2. Diagrams", "",
           md_table(["ID", "Type", "Format", "Status", "Nodes", "Pixels", "Text size on A4 (pt)", "Source", "Image"],
                    [[d.id, d.diagram_type, d.format, d.status, str(d.nodes if d.nodes is not None else ""),
                      f"{d.width_px} x {d.height_px}" if d.width_px else "", str(d.effective_font_pt() or ""), d.source_file, d.image_file or d.message]
                     for d in result.diagrams]), "",
           "## 3. Checks on the written files", "",
           md_table(["Check", "Result", "Detail"], [[c["id"], c["result"], c["message"]] for c in result.checks]), ""]
    if result.warnings:
        out += ["## 4. Warnings", ""] + [f"- {w}" for w in result.warnings] + [""]
    s = v.stats
    out += ["## Document status and sign-off", "",
            md_table(["Item", "Value"], [["Version", str(doc.meta.get("version"))], ["Status", str(doc.meta.get("status"))], ["Date", str(doc.meta.get("date"))],
                                         ["Sign-off", str((doc.meta.get("signoff") or {}).get("status"))],
                                         ["Open TBDs", f"{s['tbd_open']} of {s['tbd_total']}"],
                                         ["Unresolved conflicts", f"{s['conflicts_unresolved']} of {s['conflicts_total']}"],
                                         ["Sections", str(len(doc.toc))], ["Tables", str(len(doc.tables))], ["Figures", str(len(doc.figures))]]), "",
            "**Sign-off gate.** Business stakeholder sign-off is required before this document is final. Every built file shows the draft banner "
            "until `metadata.signoff.status` is `SIGNED_OFF` in the spec, which only a named person sets. The build cannot grant approval.", "",
            "## Revision history", "",
            md_table(["Version", "Date", "Author", "Summary"], [[str(r.get("version")), str(r.get("date")), str(r.get("author")), str(r.get("summary"))]
                                                                 for r in result.revisions]), ""]
    return "\n".join(out)


def build_document(spec: dict[str, Any], toc: Toc, info: BundleInfo, bundle_text: str, validation: ValidationReport,
                   out_dir: Path, formats: list[str], spec_path: Path, bundle_path: Path, strict: bool = False,
                   render: bool = True, generated: str | None = None, tools: Tools | None = None) -> BuildResult:
    """Render the (already validated) spec. Diagram failures stop the build before any document is written."""
    generated = generated or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out_dir / "diagrams", ignore_errors=True)
    tools = tools or Tools.discover()
    result = BuildResult(out_dir=out_dir, document=None, validation=validation, strict=strict, generated=generated)
    result.revisions = [r for r in spec.get("revision_history") or [] if isinstance(r, dict)]
    spec_dir = Path(spec_path).resolve().parent

    blocks = [b for s in spec["sections"].values() for b in s.get("content") or [] if b.get("type") == "diagram"]
    needs_render = render and blocks
    result.tools = tools.versions() if needs_render or "pdf" in formats else {}
    results: dict[str, DiagramResult] = {}
    for block in blocks:
        results[block["id"]] = render_diagram(block, out_dir, tools, spec_dir, render)
    result.diagrams = list(results.values())
    for r in result.diagrams:
        if r.status == "FAILED":
            result.errors.append(f"diagram {r.id} could not be rendered: {r.message}")
        elif r.status == "NOT_RENDERED":
            result.warnings.append(f"diagram {r.id} is not rendered: {r.message}")
            if strict:
                result.errors.append(f"diagram {r.id} is not rendered (strict mode)")
    if result.errors:
        return result

    document = assemble_document(spec, toc, results, generated, info)
    result.document = document
    writers = {"docx": lambda p: write_docx(document, p), "md": lambda p: p.write_text(render_markdown_doc(document), encoding="utf-8", newline="\n"),
               "html": lambda p: p.write_text(render_html_doc(document), encoding="utf-8", newline="\n")}
    for fmt in formats:
        name = f"{document.stem}.{fmt}"
        path = out_dir / name
        entry: dict[str, Any] = {"name": name, "format": fmt, "status": "WRITTEN", "note": ""}
        try:
            if fmt in writers:
                writers[fmt](path)
            else:
                if not tools.browser:
                    raise RuntimeError("no Chromium based browser found (set DOCGEN_BROWSER)")
                source = out_dir / f"{document.stem}.html"
                temporary = None
                if not source.is_file() or "html" not in formats:
                    temporary = Path(tempfile.mkdtemp()) / f"{document.stem}.html"
                    temporary.write_text(render_html_doc(document), encoding="utf-8", newline="\n")
                    source = temporary
                ok, message = html_to_pdf(tools.browser, source, path)
                if temporary is not None:
                    shutil.rmtree(temporary.parent, ignore_errors=True)
                if not ok:
                    raise RuntimeError(message)
        except Exception as exc:  # noqa: BLE001 - best effort formats must not stop the build
            entry.update(status="NOT_WRITTEN", note=str(exc)[:200])
            result.warnings.append(f"{fmt} was not written: {exc}")
            if fmt in ("docx", "md"):
                result.errors.append(f"{fmt} could not be written: {exc}")
        if entry["status"] == "WRITTEN":
            entry.update(bytes=path.stat().st_size, sha256=file_sha256(path))
        result.files.append(entry)
    verify_build(result, formats, info)

    manifest = {
        "tool": "python scripts/docgen.py build", "generated_utc": generated, "status": result.status,
        "document": {"title": document.title, "type": document.doc_type, "version": document.meta.get("version"), "status": document.meta.get("status"),
                     "date": document.meta.get("date"), "authors": document.meta.get("authors"), "signoff": document.meta.get("signoff")},
        "inputs": {"spec": Path(spec_path).as_posix(), "spec_sha256": file_sha256(Path(spec_path)), "bundle": Path(bundle_path).as_posix(),
                   "bundle_sha256": file_sha256(Path(bundle_path)), "toc": toc.source},
        "validation": {"status": validation.status, "strict": validation.strict, "errors": len(validation.errors), "warnings": len(validation.warnings),
                       "open_tbds": validation.stats["tbd_open"], "unresolved_conflicts": validation.stats["conflicts_unresolved"]},
        "counts": {"sections": len(document.toc), "tables": len(document.tables), "figures": len(document.figures), "ids_checked": len(document.ids)},
        "files": result.files,
        "diagrams": [{"id": r.id, "type": r.diagram_type, "format": r.format, "status": r.status, "nodes": r.nodes, "source": r.source_file,
                      "image": r.image_file, "pixels": [r.width_px, r.height_px], "text_pt_on_a4": r.effective_font_pt(), "message": r.message}
                     for r in result.diagrams],
        "checks": result.checks, "tools": result.tools, "revision_history": result.revisions}
    (out_dir / "build_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (out_dir / "validation_report.md").write_text(validation.render_markdown([e["key"] for e in toc.flat()]), encoding="utf-8", newline="\n")
    (out_dir / "build_report.md").write_text(render_build_report(result, formats), encoding="utf-8", newline="\n")
    return result


def parse_formats(value: str) -> list[str]:
    formats = [f.strip().lower() for f in value.split(",") if f.strip()]
    unknown = [f for f in formats if f not in BUILD_FORMATS]
    if not formats or unknown:
        raise DocgenError(f"unknown build format {', '.join(unknown) or value!r} (choose from: {', '.join(BUILD_FORMATS)})")
    return list(dict.fromkeys(formats))



# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cmd_ingest(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    sources_file = Path(args.sources) if args.sources else None
    bundle = ingest(input_dir, sources_file, args.doc_type)
    out = write_bundle(bundle, Path(args.output))

    for w in bundle.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    print(f"Ingest ({bundle.doc_type}): {len(bundle.read_sources)} of {len(bundle.sources)} sources read")
    for s in bundle.sources:
        extra = f" ({s.note})" if s.note else ""
        print(f"  {s.tag}  {s.file}  [{s.fmt}, {s.authority}]  {s.status}{extra}")
    print(f"Conflicts: {len(bundle.conflicts)}   Gaps: {len(bundle.gaps)}   Open questions: {len(bundle.questions)}"
          f"   Requirement IDs: {len(bundle.requirements)}   TBD mentions: {bundle.tbd_total}")
    for n, c in enumerate(bundle.conflicts, start=1):
        shown = "  vs  ".join(f"{m.value} ({m.tag})" for m in c.values)
        print(f"  CONFLICT C-{n:02d} {c.key}: {shown}")
    print(f"Wrote {out}")
    return EXIT_OK


def cmd_toc(args: argparse.Namespace) -> int:
    toc = load_toc(args.template, args.doc_type)
    print(render_toc(toc, args.format, args.required_only))
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    toc = load_toc(args.template, args.doc_type)
    spec, out = init_spec(toc, Path(args.bundle), Path(args.output), force=args.force)
    print(f"Init ({toc.doc_type}): wrote {out}")
    print(f"  TOC: {toc.source}")
    print(f"  Sections: {len(spec['sections'])}   Sources: {len(spec['sources'])}   Conflicts: {len(spec['conflicts'])}"
          f"   TBDs: {len(spec['tbd_register'])}   Traceability rows: {len(spec['traceability'])}")
    print("  Next: write the content of every section from the bundle, then run `validate`.")
    return EXIT_OK


def load_spec_inputs(spec_path: Path, bundle_path: Path, template: str | None) -> tuple[dict[str, Any], Toc, BundleInfo, str]:
    """Read spec.yaml, the requirements bundle and the TOC (the template recorded in the spec unless one is given)."""
    if not spec_path.is_file():
        raise DocgenError(f"spec not found: {spec_path} (run `docgen.py init` first)")
    try:
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise DocgenError(f"{spec_path}: invalid YAML: {exc}") from exc
    if not isinstance(spec, dict):
        raise DocgenError(f"{spec_path}: the spec must be a YAML mapping")
    info = parse_bundle(bundle_path)
    bundle_text = bundle_path.read_text(encoding="utf-8")
    doc_type = str(spec.get("document_type") or info.doc_type or "FSD").upper()
    if template is None and isinstance(spec.get("toc"), dict) and spec["toc"].get("template") not in (None, "default"):
        template = spec["toc"]["template"]
    return spec, load_toc(template, doc_type), info, bundle_text


def cmd_validate(args: argparse.Namespace) -> int:
    spec_path, bundle_path = Path(args.spec), Path(args.bundle)
    spec, toc, info, bundle_text = load_spec_inputs(spec_path, bundle_path, args.template)

    report = validate_spec(spec, toc, info, bundle_text, spec_path, bundle_path, strict=args.strict)
    print(report.render_console(show_info=args.verbose))
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report.render_markdown([e["key"] for e in toc.flat()]), encoding="utf-8", newline="\n")
        print(f"Wrote {out}")
    return report.exit_code


def cmd_build(args: argparse.Namespace) -> int:
    spec_path, bundle_path = Path(args.spec), Path(args.bundle)
    formats = parse_formats(args.format)
    spec, toc, info, bundle_text = load_spec_inputs(spec_path, bundle_path, args.template)

    validation = validate_spec(spec, toc, info, bundle_text, spec_path, bundle_path, strict=args.strict)
    print(f"Build ({toc.doc_type}): validating {spec_path.as_posix()} first "
          f"({len(validation.errors)} errors, {len(validation.warnings)} warnings, {len(validation.infos)} information items)")
    if validation.errors or (args.strict and validation.warnings):
        print(validation.render_console())
        print("Build refused: fix the spec and run `docgen.py validate` until it passes. Nothing was written.", file=sys.stderr)
        return EXIT_CHECK_FAILED

    result = build_document(spec, toc, info, bundle_text, validation, Path(args.output_dir), formats, spec_path, bundle_path,
                            strict=args.strict, render=not args.skip_diagrams)
    for line in result.errors:
        print(f"  ERROR   {line}")
    for line in result.warnings:
        print(f"  WARNING {line}")
    if result.document is None:
        print(f"Result: {result.status}. No document was written.", file=sys.stderr)
        return result.exit_code
    print(f"  Tools: {', '.join(f'{k} {v}' for k, v in result.tools.items()) or 'none needed'}")
    for d in result.diagrams:
        detail = f"{d.width_px} x {d.height_px} px, text {d.effective_font_pt()} pt on A4" if d.status == "RENDERED" else d.message
        print(f"  {d.id}  {d.format:<8} {d.status:<12} {detail}")
    for f in result.files:
        print(f"  {f['name']}  {f['status']}" + (f"  {f['bytes']} bytes" if f["status"] == "WRITTEN" else f"  ({f['note']})"))
    for c in result.checks:
        print(f"  {c['id']}  {c['result']:<5} {c['message']}")
    sign = (result.document.meta.get("signoff") or {}).get("status")
    print(f"  Sign-off gate: {sign}; every file shows the status banner")
    print(f"Wrote {result.out_dir.as_posix()}  Result: {result.status}")
    return result.exit_code


def make_stub(sprint: str):
    def stub(args: argparse.Namespace) -> int:
        print(f"docgen {args.command}: not implemented yet (planned for {sprint}).")
        return EXIT_NOT_IMPLEMENTED
    return stub


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docgen.py",
        description="AI-assisted documentation toolkit: ingest -> toc -> init -> validate -> build.",
        epilog="Exit codes: 0 ok, 1 check failed, 2 bad input, 3 not implemented yet.",
    )
    sub = parser.add_subparsers(dest="command", metavar="command", required=True)

    p = sub.add_parser("ingest", help="merge requirement files into a source-tagged requirements bundle",
                       description="Read docx, pdf, xlsx, eml and md files, tag them S1, S2 ... in precedence order, "
                                   "list conflicts, gaps and open questions, and write requirements_bundle.md.")
    p.add_argument("--input-dir", default=str(DEFAULT_INPUT_DIR), help="folder with the requirement files (default: examples/)")
    p.add_argument("--sources", help="precedence file (default: <input-dir>/sources.yaml)")
    p.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR / "requirements_bundle.md"),
                   help="bundle file to write (default: output/requirements_bundle.md)")
    p.add_argument("--doc-type", help="document type (default: from the precedence file, else FSD)")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("toc", help="print the resolved table of contents",
                       description=f"Resolve the TOC from --template, else ${TOC_ENV_VAR}, else the built-in default for the document type.")
    p.add_argument("--doc-type", default="FSD", help="document type (default: FSD)")
    p.add_argument("--template", help="project TOC template: a full replacement or 'extends: default' with override, remove, add")
    p.add_argument("--format", choices=["tree", "table", "json", "keys"], default="tree", help="output format (default: tree)")
    p.add_argument("--required-only", action="store_true", help="list only required sections")
    p.set_defaults(func=cmd_toc)

    p = sub.add_parser("init", help="scaffold spec.yaml from the TOC and the requirements bundle",
                       description="Write a spec.yaml skeleton: metadata, registers copied from the bundle (sources, conflicts, "
                                   "TBDs, traceability) and one section per TOC key. Refuses to overwrite an existing spec.")
    p.add_argument("--doc-type", default="FSD", help="document type (default: FSD)")
    p.add_argument("--template", help="project TOC template")
    p.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "requirements_bundle.md"),
                   help="requirements bundle (default: output/requirements_bundle.md)")
    p.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR / "spec.yaml"), help="spec file to write (default: output/spec.yaml)")
    p.add_argument("--force", action="store_true", help="overwrite an existing spec (destroys hand-written content)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("validate", help="validate spec.yaml against the TOC, the schema and the requirements bundle",
                       description="Check structure, completeness, diagrams, content and requirement coverage of spec.yaml. "
                                   "Exit 0 clean, 1 errors (or warnings with --strict), 2 unreadable input. "
                                   "Open TBDs, unresolved conflicts and the sign-off gate are reported as information, never as errors.")
    p.add_argument("--spec", default=str(DEFAULT_OUTPUT_DIR / "spec.yaml"), help="spec file (default: output/spec.yaml)")
    p.add_argument("--template", help="project TOC template (default: the template recorded in the spec)")
    p.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "requirements_bundle.md"),
                   help="requirements bundle (default: output/requirements_bundle.md)")
    p.add_argument("--strict", action="store_true", help="fail on warnings")
    p.add_argument("--report", help="write the validation report (markdown) to this file")
    p.add_argument("--verbose", action="store_true", help="also list information findings on the console")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("build", help="render the validated spec to DOCX / MD / HTML / PDF with diagrams",
                       description="Validate the spec, render the diagrams (Graphviz, Mermaid CLI), then write the document files, "
                                   "the diagram sources and images, build_manifest.json, build_report.md and validation_report.md. "
                                   "Refuses to build when validation has errors. DOCX and MD are required; HTML and PDF are best effort. "
                                   "Renderer paths: DOCGEN_DOT, DOCGEN_MMDC, DOCGEN_BROWSER.")
    p.add_argument("--spec", default=str(DEFAULT_OUTPUT_DIR / "spec.yaml"), help="spec file (default: output/spec.yaml)")
    p.add_argument("--template", help="project TOC template (default: the template recorded in the spec)")
    p.add_argument("--bundle", default=str(DEFAULT_OUTPUT_DIR / "requirements_bundle.md"),
                   help="requirements bundle (default: output/requirements_bundle.md)")
    p.add_argument("--format", default="docx,md", help="comma separated: docx, md, html, pdf (default: docx,md)")
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR / "build"), help="delivery folder (default: output/build)")
    p.add_argument("--strict", action="store_true", help="validate with --strict and fail when a diagram cannot be rendered")
    p.add_argument("--skip-diagrams", action="store_true", help="write diagram sources only, no images (the document shows the source)")
    p.set_defaults(func=cmd_build)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except DocgenError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
