"""Shared pytest setup: put scripts/ on sys.path and provide builders for synthetic inputs."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import docgen  # noqa: E402


def make_pdf(path: Path, lines: list[str]) -> Path:
    """Write a minimal one-page text PDF (Helvetica) with correct xref offsets."""
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream = "BT /F1 12 Tf 14 TL 50 750 Td " + " T* ".join(f"({esc(l)}) Tj" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def make_docx(path: Path, heading: str, paragraphs: list[str], table: list[list[str]] | None = None) -> Path:
    from docx import Document

    doc = Document()
    doc.add_heading(heading, level=1)
    for p in paragraphs:
        doc.add_paragraph(p)
    if table:
        t = doc.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                t.cell(r, c).text = value
    doc.save(str(path))
    return path


def make_xlsx(path: Path, sheets: dict[str, list[list[str]]]) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


EML = """From: Alice <alice@example.test>
To: Bob <bob@example.test>
Subject: Limit change
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Please note the new value.

- FACT approval_limit_usd = 50,000
- OPEN QUESTION: Who approves?
"""


@pytest.fixture
def docgen_module():
    return docgen


@pytest.fixture
def mixed_dir(tmp_path):
    """One input of every supported format. approval_limit_usd conflicts (25,000 vs 50,000)."""
    d = tmp_path / "inputs"
    d.mkdir()
    (d / "brd.md").write_text(
        "# BRD\n\n- FACT go_live_deadline = Q2 2027\n- FACT approval_limit_usd = 25,000\n"
        "- GAP: Rollback plan is missing\n- OPEN QUESTION: Who owns the load?\n\n"
        "| ID | Requirement |\n|---|---|\n| BR-001 | Items are unique. |\n",
        encoding="utf-8",
    )
    make_xlsx(d / "stories.xlsx", {
        "Requirements": [["ID", "Title"], ["US-001", "Extract items"], ["US-002", "Load items"]],
        "Facts": [["Key", "Value"], ["go_live_deadline", "Q2 2027"], ["owner", "TBD"]],
        "Open Items": [["Type", "Text"], ["GAP", "No SLA"], ["OPEN QUESTION", "Which sites?"]],
    })
    make_docx(d / "design.docx", "Design", ["FACT item_limit = 40", "Plain paragraph."],
              [["ID", "Statement"], ["FR-001", "Validate items."]])
    make_pdf(d / "notes.pdf", ["PDF line one", "FACT pdf_fact = 7"])
    (d / "mail.eml").write_text(EML, encoding="utf-8")
    (d / "sources.yaml").write_text(
        "document_type: FSD\nsources:\n"
        "  - {file: brd.md, role: BRD, authority: authoritative}\n"
        "  - {file: stories.xlsx, role: Stories, authority: high}\n"
        "  - {file: design.docx, role: Design, authority: medium}\n"
        "  - {file: notes.pdf, role: Notes, authority: low}\n"
        "  - {file: mail.eml, role: Mail, authority: low}\n"
        "expected_facts: [go_live_deadline, approval_limit_usd, missing_fact, owner]\n",
        encoding="utf-8",
    )
    return d
