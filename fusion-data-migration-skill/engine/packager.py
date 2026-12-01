"""Packager: build the object-specific FBDI ZIP with manifest.xml from the validated set.

Everything about the package comes from the ``## Package`` section of the SKILL.md (read with ``skill_parser``):
ZIP name pattern, flat root, one CSV per tab, CSV conventions (encoding, delimiter, quote, line ending, header
row in the package), manifest file name and required elements, and the checks PKG-001 to PKG-008. Tab names,
file names and column order come from the ``## Target`` section.

Inputs (output folder):
    validated/<tab>.csv                 the validated set written by the validator (header row kept)
    transform_summary.json              source / excluded / transformed counts and run parameters
    validation_report.json              PKG-007: status and unresolved ERRORs
    reconciliation_report.json          PKG-007: BALANCED / NOT_BALANCED
The non-FBDI staging file (``staging_items.csv``) is never packaged; the SKILL lists only the tab files.

Gates and checks
    PKG-007 (automated precondition): refuse when the validation report is missing, has status FAIL or
        unresolved ERRORs, or when the reconciliation report is missing or NOT_BALANCED. Nothing is built.
    PKG-008 (manual gate): business stakeholder sign-off. It is recorded with ``--signoff-by NAME`` (and
        optionally ``--signoff-note``) and written into manifest.xml and the package report together with the
        UTC time and the SHA-256 of the two reports that were signed off. Without ``--signoff-by`` the packager
        refuses (exit 1). ``--allow-unsigned`` builds a draft package whose sign-off status is PENDING (not
        releasable); this is meant for dry runs and is visible in the manifest and the report.
    PKG-002 to PKG-005 (integrity check before building): required files, names, columns and column order,
        UTF-8 and CSV dialect, row counts (packaged = transformed - rejected, equal to the validator and the
        reconciler).
    PKG-001, PKG-006 and a repeat of PKG-002 to PKG-005 on the ZIP itself (post-package verification): the ZIP
        opens, holds exactly the expected files, manifest.xml is well-formed and complete, hashes and row counts
        match the manifest and the validated set. A failed verification removes the ZIP again.

Output: ``package/InventoryItemImport_<RUN_ID>.zip`` (``--package-dir``), ``package_report.json`` and
``package_report.md`` in the output folder (written for refusals too).

Usage:
    python engine/packager.py [--skill PATH] [--output-dir DIR] [--package-dir DIR]
                              [--signoff-by NAME] [--signoff-note TEXT] [--allow-unsigned]
Exit code: 0 = packaged and verified, 1 = refused (precondition, sign-off or integrity failure) or the
verification failed (no ZIP is left), 2 = input or SKILL problem (missing SKILL, lint failed, no Package section).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import linter
from skill_parser import SkillDoc, load_skill

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
VALIDATED_DIR = "validated"
PACKAGE_DIR = "package"
SUMMARY_FILE = "transform_summary.json"
VALIDATION_REPORT = "validation_report.json"
RECON_REPORT = "reconciliation_report.json"
REPORT_JSON = "package_report.json"
REPORT_MD = "package_report.md"
ALLOWED_VALIDATION_STATUS = {"PASS", "PASS_WITH_REJECTIONS"}
# manifest elements written in addition to package.manifest.required_elements (and checked by the verification)
EXTRA_ELEMENTS = ["batch_id", "skill", "package", "row_counts", "validation", "reconciliation", "signoff"]
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
STATUS_PACKAGED, STATUS_REFUSED, STATUS_FAILED_VERIFICATION = "PACKAGED", "REFUSED", "FAILED_VERIFICATION"


class PackageError(Exception):
    """The SKILL.md or an input cannot be used for packaging (exit code 2)."""


class LintFailed(PackageError):
    """The linter reported errors. Nothing is packaged."""

    def __init__(self, result: linter.LintResult):
        super().__init__(f"SKILL lint failed with {len(result.errors)} error(s)")
        self.result = result


@dataclass
class Check:
    id: str
    severity: str
    description: str
    expected: Any
    actual: Any
    passed: bool
    stage: str  # precondition | integrity | verification
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "severity": self.severity, "stage": self.stage, "status": "PASS" if self.passed else "FAIL",
                "description": self.description, "expected": self.expected, "actual": self.actual, "detail": self.detail}


@dataclass
class Dialect:
    encoding: str = "utf-8"
    delimiter: str = ","
    quotechar: str = '"'
    lineterminator: str = "\r\n"

    def parse(self, blob: bytes) -> list[list[str]]:
        text = blob.decode(self.encoding)  # strict
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=self.delimiter, quotechar=self.quotechar, strict=True)
        return [list(r) for r in reader]

    def render(self, rows: list[list[str]]) -> bytes:
        buf = io.StringIO(newline="")
        csv.writer(buf, delimiter=self.delimiter, quotechar=self.quotechar, lineterminator=self.lineterminator,
                   quoting=csv.QUOTE_MINIMAL).writerows(rows)
        return buf.getvalue().encode(self.encoding)


@dataclass
class PackFile:
    name: str
    tab: str
    required: bool
    columns: list[str]
    rows: list[list[str]]  # data rows only
    blob: bytes = b""  # bytes as stored in the ZIP

    @property
    def sha256(self) -> str:
        return sha256_bytes(self.blob)


@dataclass
class PackageRun:
    report: dict[str, Any]
    zip_path: Path | None
    packaged: bool

    @property
    def status(self) -> str:
        return self.report["status"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime(UTC_FORMAT)


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class Packager:
    def __init__(self, skill_path: Path | str = DEFAULT_SKILL, output_dir: Path | str = DEFAULT_OUTPUT_DIR,
                 package_dir: Path | str | None = None, signoff_by: str | None = None, signoff_note: str = "",
                 allow_unsigned: bool = False, created_utc: str | None = None):
        self.skill_path = Path(skill_path)
        if not self.skill_path.exists():
            raise PackageError(f"SKILL file not found: {self.skill_path}")
        self.doc: SkillDoc = load_skill(self.skill_path)
        self.obj = self.doc.data("Object").get("object") or {}
        self.target = self.doc.data("Target").get("target") or {}
        self.package: dict[str, Any] = self.doc.data("Package").get("package") or {}
        zip_cfg = self.package.get("zip") or {}
        self.manifest_cfg: dict[str, Any] = self.package.get("manifest") or {}
        self.name_pattern: str = zip_cfg.get("name_pattern", "")
        self.manifest_file: str = self.manifest_cfg.get("file", "")
        csv_cfg = self.package.get("csv") or {}
        endings = {"CRLF": "\r\n", "LF": "\n"}
        self.dialect = Dialect(encoding=str(csv_cfg.get("encoding", "utf-8")), delimiter=str(csv_cfg.get("delimiter", ",")),
                               quotechar=str(csv_cfg.get("quote_char", '"')),
                               lineterminator=endings.get(str(csv_cfg.get("line_ending", "CRLF")).upper(), "\r\n"))
        self.header_in_package = bool(csv_cfg.get("header_row_in_package", False))
        self.tabs = {t["name"]: t for t in self.target.get("tabs") or []}
        self.output_dir = Path(output_dir)
        self.package_dir = Path(package_dir) if package_dir else self.output_dir / PACKAGE_DIR
        self.signoff_by = (signoff_by or "").strip()
        self.signoff_note = signoff_note.strip()
        self.allow_unsigned = allow_unsigned
        self.created_utc = created_utc or utc_now()
        self.required_elements: list[str] = list(self.manifest_cfg.get("required_elements") or [])
        self.entry_attrs: list[str] = list(self.manifest_cfg.get("file_entry_attributes") or [])
        # state filled by run()
        self.ts: dict[str, Any] | None = None
        self.vr: dict[str, Any] | None = None
        self.rr: dict[str, Any] | None = None

    # ------------------------------------------------------------------ helpers
    def zip_name(self, run_id: str) -> str:
        name = self.name_pattern
        for key, value in ({"RUN_ID": run_id, "BATCH_ID": str((self.ts or {}).get("parameters", {}).get("BATCH_ID", ""))}).items():
            name = name.replace("{" + key + "}", value)
        return name

    def _entries(self) -> list[dict[str, Any]]:
        """package.files joined with the Target tab definitions."""
        out = []
        for f in self.package["files"]:
            tab = self.tabs.get(f.get("tab", ""))
            out.append({"tab": f.get("tab", ""), "file": f.get("file", ""), "required": bool(f.get("required")),
                        "columns": [c["name"] for c in (tab or {}).get("columns", [])], "tab_def": tab})
        return out

    def _load_reports(self) -> None:
        self.ts = _read_json(self.output_dir / SUMMARY_FILE)
        self.vr = _read_json(self.output_dir / VALIDATION_REPORT)
        self.rr = _read_json(self.output_dir / RECON_REPORT)

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.output_dir.resolve()).as_posix()
        except ValueError:
            return str(path)

    def open_tbd(self) -> list[str]:
        reg = self.doc.data("TBD Register").get("tbd_register") or []
        return [str(t.get("id")) for t in reg if str(t.get("status", "open")).lower() == "open"]

    # ------------------------------------------------------------------ PKG-007 / PKG-008
    def _preconditions(self, add) -> None:
        def pre(rid, desc, expected, actual, detail="", severity="ERROR"):
            add(Check(rid, severity, desc, expected, actual, expected == actual, "precondition", detail))

        pre("PKG-007", f"{SUMMARY_FILE} exists (transformer ran).", True, self.ts is not None,
            "Run engine/transformer.py first." if self.ts is None else "")
        vr, rr = self.vr, self.rr
        pre("PKG-007", f"{VALIDATION_REPORT} exists.", True, vr is not None,
            "Run engine/validator.py first." if vr is None else "")
        if vr is not None:
            pre("PKG-007", "Validation status is PASS or PASS_WITH_REJECTIONS (not FAIL).", True,
                vr.get("status") in ALLOWED_VALIDATION_STATUS, f"status {vr.get('status')!r}")
            pre("PKG-007", "Validation reports no unresolved ERROR.", 0, vr.get("unresolved_errors"))
            rv = (vr.get("validated_set") or {}).get("revalidation") or {}
            pre("PKG-007", "Re-validation of the validated set finds nothing (rejected, orphan, dataset, ERROR counts all 0).",
                {k: 0 for k in sorted(rv)} if rv else "revalidation counts present", dict(sorted(rv.items())) if rv else "missing")
        pre("PKG-007", f"{RECON_REPORT} exists.", True, rr is not None, "Run engine/reconciler.py first." if rr is None else "")
        if rr is not None:
            pre("PKG-007", "Reconciliation status is BALANCED.", "BALANCED", rr.get("status"))
            pre("PKG-007", "Reconciliation equation holds (source = accepted + rejected + excluded).", True,
                (rr.get("equation") or {}).get("holds"))
        if self.ts and vr and rr:
            pre("PKG-007", "Reconciliation report belongs to the transformer run (same run id).", self.ts.get("run_id"), rr.get("run_id"))
            vin = (vr.get("inputs") or {}).get("tabs") or {}
            pre("PKG-007", "Validation report was produced from this transformer output (same tab row counts).",
                self.ts.get("tab_rows"), vin, "Stale reports: re-run engine/validator.py and engine/reconciler.py after the transformer.")
            run_id = str(self.ts.get("run_id", ""))
            pre("PKG-007", "Run id is safe to use in the ZIP file name.", True, bool(SAFE_NAME.match(run_id)), f"run id {run_id!r}")
        # PKG-008 manual gate
        if self.signoff_by:
            add(Check("PKG-008", "ERROR", "Business stakeholder sign-off is recorded (--signoff-by).", "recorded", "recorded",
                      True, "precondition", f"signed off by {self.signoff_by}"))
        elif self.allow_unsigned:
            add(Check("PKG-008", "WARNING", "Business stakeholder sign-off is recorded (--signoff-by).", "recorded", "PENDING",
                      False, "precondition", "--allow-unsigned: draft package, sign-off status PENDING in the manifest (not releasable)."))
        else:
            add(Check("PKG-008", "ERROR", "Business stakeholder sign-off is recorded (--signoff-by).", "recorded", "missing",
                      False, "precondition", "Manual gate. Re-run with --signoff-by NAME after the stakeholder reviewed "
                      "the validation and reconciliation reports (or --allow-unsigned for a draft)."))

    # ------------------------------------------------------------------ blob inspection (PKG-003, PKG-004)
    def _inspect(self, blob: bytes, columns: list[str], has_header: bool, label: str, stage: str, add) -> list[list[str]] | None:
        """Check encoding, dialect, header and row width of one CSV. Returns the data rows or None when unreadable."""
        def chk(rid, desc, expected, actual, detail=""):
            add(Check(rid, "ERROR", f"{label}: {desc}", expected, actual, expected == actual, stage, detail))

        is_utf8 = self.dialect.encoding.lower().replace("-", "") == "utf8"
        if is_utf8:
            chk("PKG-004", "no byte order mark", False, blob.startswith(b"\xef\xbb\xbf"))
        try:
            rows = self.dialect.parse(blob)
        except UnicodeDecodeError as exc:
            chk("PKG-004", f"decodes as {self.dialect.encoding}", "decodable", "not decodable", str(exc))
            return None
        except csv.Error as exc:
            chk("PKG-004", "parses with the SKILL CSV dialect", "parsable", "csv error", str(exc))
            return None
        chk("PKG-004", f"decodes as {self.dialect.encoding}", "decodable", "decodable")
        chk("PKG-004", "no replacement characters (U+FFFD); special characters survive", False, "\ufffd" in blob.decode(self.dialect.encoding))
        chk("PKG-004", "delimiter, quoting and line endings follow the SKILL CSV conventions (canonical form)", True,
            self.dialect.render(rows) == blob)
        if has_header:
            header = rows[0] if rows else []
            chk("PKG-003", f"header row equals the tab definition ({len(columns)} columns, same order)", columns, header)
            data = rows[1:]
        else:
            first = rows[0] if rows else None
            chk("PKG-003", "no header row in the package (package.csv.header_row_in_package is false)", False, first == columns)
            data = rows
        bad = [i + 1 for i, r in enumerate(data) if len(r) != len(columns)]
        chk("PKG-003", f"every data row has {len(columns)} fields", [], bad[:10], f"{len(bad)} row(s) with another width")
        return data

    # ------------------------------------------------------------------ integrity check before building
    def _integrity(self, add) -> list[PackFile]:
        vdir = self.output_dir / VALIDATED_DIR
        files: list[PackFile] = []
        entries = self._entries()
        for e in entries:
            tab = e["tab_def"]
            add(Check("PKG-002", "ERROR", f"{e['tab']}: tab exists in Target and its file name matches package.files",
                      e["file"], (tab or {}).get("file"), tab is not None and tab.get("file") == e["file"], "integrity"))
        for e in entries:
            if e["tab_def"] is None or e["tab_def"].get("file") != e["file"]:
                continue
            path = vdir / e["file"]
            exists = path.is_file()
            if not exists and not e["required"]:
                add(Check("PKG-002", "WARNING", f"{e['file']}: optional file not present in {VALIDATED_DIR}/, not packaged", True, False,
                          False, "integrity"))
                continue
            add(Check("PKG-002", "ERROR", f"{e['file']}: {'required' if e['required'] else 'optional'} file present in {VALIDATED_DIR}/",
                      True, exists, exists, "integrity", str(path)))
            if not exists:
                continue
            blob = path.read_bytes()
            data = self._inspect(blob, e["columns"], True, e["file"], "integrity", add)
            if data is None:
                continue
            body = data if self.header_in_package is False else [e["columns"]] + data
            files.append(PackFile(name=e["file"], tab=e["tab"], required=e["required"], columns=e["columns"], rows=data,
                                  blob=self.dialect.render(body)))
        staging = (self.target.get("staging") or {}).get("file")
        extra = sorted(p.name for p in vdir.glob("*.csv")) if vdir.is_dir() else []
        known = {e["file"] for e in entries} | ({staging} if staging else set())
        unexpected = [n for n in extra if n not in known]
        if unexpected:
            add(Check("PKG-002", "WARNING", f"{VALIDATED_DIR}/ holds CSV files that are not in package.files (ignored)", [],
                      unexpected, False, "integrity"))
        self._row_counts(files, add)
        return files

    def _row_counts(self, files: list[PackFile], add) -> None:
        """PKG-005: packaged rows = transformed rows - rejected rows, and agree with the validator and the reconciler."""
        ts, vr, rr = self.ts, self.vr, self.rr
        if not (ts and vr and rr):
            return
        rejected = (vr.get("summary") or {}).get("records_rejected")
        rr_eq = rr.get("equation") or {}

        def chk(desc, expected, actual, detail=""):
            add(Check("PKG-005", "ERROR", desc, expected, actual, expected == actual, "integrity", detail))

        chk("Rejected records: validation report equals reconciliation report", rr_eq.get("rejected"), rejected)
        for f in files:
            transformed = (ts.get("tab_rows") or {}).get(f.tab)
            chk(f"{f.name}: packaged rows = transformed rows - rejected records",
                None if transformed is None or rejected is None else transformed - rejected, len(f.rows),
                f"transformed {transformed} - rejected {rejected}")
            chk(f"{f.name}: packaged rows = validated rows in validation_report.json",
                ((vr.get("validated_set") or {}).get("tabs") or {}).get(f.tab), len(f.rows))
            chk(f"{f.name}: packaged rows = validated rows in reconciliation_report.json",
                ((rr.get("tab_accounting") or {}).get(f.tab) or {}).get("validated"), len(f.rows))
        main = self.ts.get("main_tab")
        main_file = next((f for f in files if f.tab == main), None)
        if main_file is not None:
            chk("Source rows = packaged (main tab) + rejected + excluded", ts.get("source_rows"),
                len(main_file.rows) + (rejected or 0) + (ts.get("excluded_rows") or 0),
                f"source {ts.get('source_rows')}; packaged {len(main_file.rows)}; rejected {rejected}; excluded {ts.get('excluded_rows')}")
            staging = self.target.get("staging") or {}
            sp = self.output_dir / VALIDATED_DIR / staging.get("file", "staging_items.csv")
            if sp.is_file():
                try:
                    n_staging = len(self.dialect.parse(sp.read_bytes())) - 1
                except (UnicodeDecodeError, csv.Error):
                    n_staging = None
                chk("Validated staging rows = packaged main tab rows", len(main_file.rows), n_staging)

    # ------------------------------------------------------------------ manifest
    def _manifest(self, files: list[PackFile], signoff: dict[str, str], zip_name: str) -> bytes:
        ts, vr, rr = self.ts or {}, self.vr or {}, self.rr or {}
        main = ts.get("main_tab")
        packaged = next((len(f.rows) for f in files if f.tab == main), 0)
        eq = rr.get("equation") or {}
        root = ET.Element("manifest", {"schema_version": "1.0", "generator": "engine/packager.py"})

        def el(parent, tag, text=None, **attrs):
            e = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
            if text is not None:
                e.text = str(text)
            return e

        el(root, "object", self.obj.get("name", ""))
        el(root, "run_id", ts.get("run_id", ""))
        el(root, "batch_id", (ts.get("parameters") or {}).get("BATCH_ID", ""))
        el(root, "created_utc", self.created_utc)
        el(root, "source_row_count", ts.get("source_rows", ""))
        fm = self.doc.front_matter
        el(root, "skill", name=fm.get("name", ""), version=fm.get("version", ""), status=fm.get("status", ""),
           open_tbd=len(self.open_tbd()))
        el(root, "package", name=zip_name, encoding=self.dialect.encoding, delimiter=self.dialect.delimiter,
           quote_char=self.dialect.quotechar, line_ending="CRLF" if self.dialect.lineterminator == "\r\n" else "LF",
           header_row=str(self.header_in_package).lower())
        el(root, "row_counts", source=ts.get("source_rows", ""), excluded=ts.get("excluded_rows", ""),
           transformed=ts.get("transformed_rows", ""), rejected=(vr.get("summary") or {}).get("records_rejected", ""),
           packaged=packaged)
        el(root, "validation", status=vr.get("status", ""), unresolved_errors=vr.get("unresolved_errors", ""),
           records_accepted=(vr.get("summary") or {}).get("records_accepted", ""),
           records_rejected=(vr.get("summary") or {}).get("records_rejected", ""),
           report=VALIDATION_REPORT, report_sha256=sha256_file(self.output_dir / VALIDATION_REPORT))
        el(root, "reconciliation", status=rr.get("status", ""),
           equation=f"{eq.get('source')} = {eq.get('accepted')} + {eq.get('rejected')} + {eq.get('excluded')}",
           report=RECON_REPORT, report_sha256=sha256_file(self.output_dir / RECON_REPORT))
        el(root, "signoff", gate="PKG-008", **signoff)
        files_el = el(root, "files")
        for f in files:
            fe = el(files_el, "file", name=f.name, tab=f.tab, row_count=len(f.rows), sha256=f.sha256,
                    required=str(f.required).lower(), size_bytes=len(f.blob))
            cols = el(fe, "columns")
            for i, c in enumerate(f.columns, start=1):
                el(cols, "column", position=i, name=c)
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    def _signoff(self) -> dict[str, str]:
        if self.signoff_by:
            return {"status": "SIGNED_OFF", "by": self.signoff_by, "date_utc": utc_now(), "note": self.signoff_note}
        return {"status": "PENDING", "by": "", "date_utc": "", "note": "Manual gate PKG-008 not recorded; draft package."}

    def _write_zip(self, path: Path, files: list[PackFile], manifest: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        stamp = dt.datetime.strptime(self.created_utc, UTC_FORMAT)
        date_time = (max(stamp.year, 1980), stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second - stamp.second % 2)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, blob in [(f.name, f.blob) for f in files] + [(self.manifest_file, manifest)]:
                info = zipfile.ZipInfo(name, date_time=date_time)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, blob)

    # ------------------------------------------------------------------ post-package verification
    def verify(self, zip_path: Path | str) -> list[Check]:
        """PKG-001 to PKG-006 on the ZIP: opens, expected files, manifest, hashes, row counts, content = validated set."""
        checks: list[Check] = []
        add = checks.append

        def chk(rid, desc, expected, actual, detail="", severity="ERROR"):
            add(Check(rid, severity, desc, expected, actual, expected == actual, "verification", detail))

        zip_path = Path(zip_path)
        self._load_reports()
        try:
            with zipfile.ZipFile(zip_path) as zf:
                bad = zf.testzip()
                names = zf.namelist()
                blobs = {n: zf.read(n) for n in set(names)}
        except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, zlib.error) as exc:
            chk("PKG-001", "ZIP opens and is not corrupted", "opens", "cannot open", str(exc))
            return checks
        chk("PKG-001", "ZIP opens and is not corrupted (CRC check of every member)", None, bad)
        run_id = str((self.ts or {}).get("run_id", ""))
        chk("PKG-002", "ZIP file name follows package.zip.name_pattern", self.zip_name(run_id), zip_path.name)

        entries = [e for e in self._entries() if e["tab_def"] is not None]
        vdir = self.output_dir / VALIDATED_DIR
        expected_files = [e for e in entries if e["required"] or (vdir / e["file"]).is_file()]
        expected_names = [e["file"] for e in expected_files] + [self.manifest_file]
        chk("PKG-002", "ZIP holds exactly the expected files (flat root, no duplicates, no unexpected file)",
            sorted(expected_names), sorted(names))
        # data files: PKG-003 / PKG-004 / PKG-005 on the ZIP content
        zip_rows: dict[str, list[list[str]]] = {}
        for e in expected_files:
            blob = blobs.get(e["file"])
            if blob is None:
                continue
            data = self._inspect(blob, e["columns"], self.header_in_package, e["file"], "verification", add)
            if data is None:
                continue
            zip_rows[e["file"]] = data
            src = vdir / e["file"]
            if src.is_file():
                try:
                    src_rows = self.dialect.parse(src.read_bytes())[1:]
                except (UnicodeDecodeError, csv.Error):
                    src_rows = None
                chk("PKG-005", f"{e['file']}: packaged rows equal the validated set (values, order and special characters)",
                    src_rows, data, f"validated {len(src_rows) if src_rows is not None else 'unreadable'} rows, packaged {len(data)}")
        # manifest
        blob = blobs.get(self.manifest_file)
        if blob is None:
            chk("PKG-006", f"{self.manifest_file} is present", True, False)
            return checks
        try:
            root = ET.fromstring(blob)
        except ET.ParseError as exc:
            chk("PKG-006", f"{self.manifest_file} is well-formed XML", "well-formed", "parse error", str(exc))
            return checks
        chk("PKG-006", f"{self.manifest_file} is well-formed XML", True, True)
        missing = [t for t in self.required_elements + EXTRA_ELEMENTS if root.find(t) is None]
        chk("PKG-006", "manifest holds every required element and the metadata elements", [], missing)
        files_el = root.find("files")
        entries_xml = files_el.findall("file") if files_el is not None else []
        chk("PKG-006", "manifest lists every packaged data file exactly once",
            sorted(e["file"] for e in expected_files), sorted(x.get("name", "") for x in entries_xml))
        for x in entries_xml:
            name = x.get("name", "")
            lacks = [a for a in self.entry_attrs if not x.get(a)]
            chk("PKG-006", f"{name}: manifest entry has {', '.join(self.entry_attrs)}", [], lacks)
            if name in blobs:
                chk("PKG-006", f"{name}: sha256 in the manifest equals the file in the ZIP", sha256_bytes(blobs[name]), x.get("sha256"))
            if name in zip_rows:
                chk("PKG-005", f"{name}: row_count in the manifest equals the rows in the ZIP", len(zip_rows[name]), _int(x.get("row_count")))
            tab_def = next((e for e in entries if e["file"] == name), None)
            if tab_def:
                chk("PKG-003", f"{name}: columns in the manifest equal the tab definition (names and order)", tab_def["columns"],
                    [c.get("name") for c in x.findall("columns/column")])
                chk("PKG-006", f"{name}: tab in the manifest equals the target tab", tab_def["tab"], x.get("tab"))
        ts, vr, rr = self.ts or {}, self.vr or {}, self.rr or {}
        chk("PKG-005", "source_row_count in the manifest equals the transformer source rows", ts.get("source_rows"),
            _int((root.findtext("source_row_count") or "").strip()))
        chk("PKG-006", "run_id in the manifest equals the run id of the reports", ts.get("run_id"), (root.findtext("run_id") or "").strip())
        rc = root.find("row_counts")
        if rc is not None:
            main_name = next((e["file"] for e in expected_files if e["tab"] == ts.get("main_tab")), None)
            packaged = len(zip_rows.get(main_name, [])) if main_name else None
            counts = {k: _int(rc.get(k)) for k in ("source", "excluded", "rejected", "packaged")}
            chk("PKG-005", "manifest row_counts reconcile: source = packaged + rejected + excluded", True,
                None not in counts.values() and counts["source"] == counts["packaged"] + counts["rejected"] + counts["excluded"],
                f"{counts}")
            chk("PKG-005", "manifest row_counts.packaged equals the main tab rows in the ZIP", packaged, counts["packaged"])
        val, rec, sig = root.find("validation"), root.find("reconciliation"), root.find("signoff")
        if val is not None:
            chk("PKG-007", "manifest records validation without unresolved ERRORs and status not FAIL", [True, "0"],
                [val.get("status") in ALLOWED_VALIDATION_STATUS, val.get("unresolved_errors")])
        if rec is not None:
            chk("PKG-007", "manifest records reconciliation BALANCED", "BALANCED", rec.get("status"))
        if sig is not None:
            chk("PKG-008", "manifest records the sign-off status (SIGNED_OFF with a name, or PENDING for a draft)", True,
                (sig.get("status") == "SIGNED_OFF" and bool(sig.get("by"))) or sig.get("status") == "PENDING")
            if sig.get("status") == "PENDING":
                add(Check("PKG-008", "WARNING", "Package is a draft: sign-off is PENDING", "SIGNED_OFF", "PENDING", False, "verification"))
        return checks

    # ------------------------------------------------------------------ run
    def run(self) -> PackageRun:
        lint = linter.lint_file(self.skill_path)
        if not lint.passed():
            raise LintFailed(lint)
        if not (self.package.get("files") and self.name_pattern and self.manifest_file):
            raise PackageError("SKILL.md Package section needs files, zip.name_pattern and manifest.file")
        self._load_reports()
        checks: list[Check] = []
        self._preconditions(checks.append)
        files = self._integrity(checks.append)
        zip_path: Path | None = None
        signoff = self._signoff()
        manifest_blob = b""
        blocked = any(not c.passed and c.severity == "ERROR" for c in checks)
        status = STATUS_REFUSED
        run_id = str((self.ts or {}).get("run_id", ""))
        if not blocked:
            zip_name = self.zip_name(run_id)
            manifest_blob = self._manifest(files, signoff, zip_name)
            zip_path = self.package_dir / zip_name
            self._write_zip(zip_path, files, manifest_blob)
            post = self.verify(zip_path)
            checks.extend(post)
            if any(not c.passed and c.severity == "ERROR" for c in post):
                zip_path.unlink(missing_ok=True)
                zip_path, status = None, STATUS_FAILED_VERIFICATION
            else:
                status = STATUS_PACKAGED
        report = self._report(status, checks, files, zip_path, signoff, manifest_blob, lint)
        self.write(report)
        return PackageRun(report=report, zip_path=zip_path, packaged=status == STATUS_PACKAGED)

    # ------------------------------------------------------------------ report
    def _report(self, status: str, checks: list[Check], files: list[PackFile], zip_path: Path | None,
                signoff: dict[str, str], manifest_blob: bytes, lint: linter.LintResult) -> dict[str, Any]:
        ts, vr, rr = self.ts or {}, self.vr or {}, self.rr or {}
        summary: dict[str, str] = {}
        for rid in [f"PKG-00{i}" for i in range(1, 9)]:
            mine = [c for c in checks if c.id == rid]
            if not mine:
                summary[rid] = "NOT_RUN"
            elif any(not c.passed and c.severity == "ERROR" for c in mine):
                summary[rid] = "FAIL"
            elif any(not c.passed for c in mine):
                summary[rid] = "WARN"
            else:
                summary[rid] = "PASS"
        main = ts.get("main_tab")
        rejected = (vr.get("summary") or {}).get("records_rejected")
        packaged = next((len(f.rows) for f in files if f.tab == main), None)
        fm = self.doc.front_matter
        by_id = {t["id"]: t.get("text", "") for t in self.package.get("checks") or []}
        by_id.update({t["id"]: t.get("text", "") for t in self.package.get("preconditions") or []})
        zip_info = None
        if zip_path is not None:
            zip_info = {"name": zip_path.name, "path": self._rel(zip_path), "size_bytes": zip_path.stat().st_size,
                        "sha256": sha256_file(zip_path), "members": [f.name for f in files] + [self.manifest_file]}
        failed = [c for c in checks if not c.passed]
        return {
            "report": "package_report", "status": status, "packaged": status == STATUS_PACKAGED,
            "skill_name": fm.get("name"), "skill_version": fm.get("version"), "skill_status": fm.get("status"),
            "open_tbd": self.open_tbd(), "lint": {"errors": len(lint.errors), "warnings": len(lint.warnings)},
            "run_id": ts.get("run_id"), "batch_id": (ts.get("parameters") or {}).get("BATCH_ID"), "created_utc": self.created_utc,
            "zip": zip_info, "manifest": self.manifest_file if manifest_blob and zip_path else None,
            "signoff": {"gate": "PKG-008", "manual": True, **signoff},
            "counts": {"source": ts.get("source_rows"), "excluded": ts.get("excluded_rows"), "transformed": ts.get("transformed_rows"),
                       "rejected": rejected, "packaged": packaged,
                       "equation_holds": None if packaged is None else ts.get("source_rows") == packaged + (rejected or 0) + (ts.get("excluded_rows") or 0)},
            "files": [{"name": f.name, "tab": f.tab, "required": f.required, "row_count": len(f.rows), "columns": len(f.columns),
                       "size_bytes": len(f.blob), "sha256": f.sha256} for f in files],
            "check_summary": summary, "check_text": {k: by_id.get(k, "") for k in summary},
            "checks": [c.as_dict() for c in checks], "failed_checks": [f"{c.id}: {c.description}" for c in failed],
            "inputs": {"validated_dir": f"{VALIDATED_DIR}/", "validation_report": VALIDATION_REPORT,
                       "reconciliation_report": RECON_REPORT, "validation_status": vr.get("status"),
                       "unresolved_errors": vr.get("unresolved_errors"), "reconciliation_status": rr.get("status")},
            "notes": ["Package format (manifest, header row, file names, columns) is unconfirmed against Oracle's template: "
                      "TBD-012 and TBD-013 in SKILL.md. The skill status is " + str(fm.get("status")) + "."],
        }

    def write(self, report: dict[str, Any]) -> dict[str, str]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / REPORT_JSON).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (self.output_dir / REPORT_MD).write_text(render_md(report), encoding="utf-8")
        return {"json": REPORT_JSON, "md": REPORT_MD}


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def render_md(report: dict[str, Any]) -> str:
    c, s = report["counts"], report["signoff"]
    L = [f"# Package Report: {report['skill_name']} v{report['skill_version']} ({report['skill_status']})", "",
         f"Status: **{report['status']}**. Run id: {report['run_id']}. Batch id: {report['batch_id']}. Created (UTC): {report['created_utc']}.", ""]
    if report["zip"]:
        z = report["zip"]
        L += ["## ZIP", "", f"- File: `{z['path']}` ({z['size_bytes']} bytes)", f"- SHA-256: `{z['sha256']}`",
              f"- Members: {', '.join(f'`{m}`' for m in z['members'])}", ""]
    else:
        L += ["## ZIP", "", "No ZIP was written.", ""]
    L += ["## Row accounting", "",
          f"source {c['source']} = packaged {c['packaged']} + rejected {c['rejected']} + excluded {c['excluded']} "
          f"(transformed {c['transformed']}): {'holds' if c['equation_holds'] else 'DOES NOT HOLD or not computed'}.", ""]
    if report["files"]:
        L += ["| File | Tab | Required | Rows | Columns | Bytes | SHA-256 |", "|---|---|---|---|---|---|---|"]
        L += [f"| `{f['name']}` | {f['tab']} | {f['required']} | {f['row_count']} | {f['columns']} | {f['size_bytes']} | `{f['sha256']}` |"
              for f in report["files"]]
        L.append("")
    L += ["## Gates and checks", "", "| Check | Result | Rule |", "|---|---|---|"]
    L += [f"| {k} | {v} | {report['check_text'].get(k, '')} |" for k, v in report["check_summary"].items()]
    L += ["", f"**PKG-008 sign-off (manual gate): {s['status']}**" + (f" by {s['by']} at {s['date_utc']}" if s.get("by") else "") + ".",
          (s.get("note") or ""), ""]
    L += ["## Check details", "", "| Check | Stage | Severity | Status | Description | Expected | Actual |", "|---|---|---|---|---|---|---|"]
    for k in report["checks"]:
        L.append(f"| {k['id']} | {k['stage']} | {k['severity']} | {k['status']} | {k['description']} | "
                 f"`{json.dumps(k['expected'], ensure_ascii=False)}` | `{json.dumps(k['actual'], ensure_ascii=False)}` |")
    L.append("")
    if report["failed_checks"]:
        L += ["## Failed checks", ""] + [f"- {f}" for f in report["failed_checks"]] + [""]
    L += ["## Notes", ""] + [f"- {n}" for n in report["notes"]]
    L += [f"- Open TBDs in SKILL.md: {len(report['open_tbd'])}.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the FBDI ZIP with manifest.xml from output/validated/.")
    ap.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="path to SKILL.md")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="folder with transformer, validator and reconciler output")
    ap.add_argument("--package-dir", type=Path, help="folder for the ZIP (default: <output-dir>/package)")
    ap.add_argument("--signoff-by", help="name of the business stakeholder who signed off (manual gate PKG-008), recorded in the manifest")
    ap.add_argument("--signoff-note", default="", help="optional note or reference stored with the sign-off")
    ap.add_argument("--allow-unsigned", action="store_true", help="build a draft package with sign-off PENDING (dry run, not releasable)")
    args = ap.parse_args(argv)
    try:
        run = Packager(args.skill, args.output_dir, args.package_dir, args.signoff_by, args.signoff_note, args.allow_unsigned).run()
    except LintFailed as exc:
        print(linter.render_text(exc.result), file=sys.stderr)
        print("Packaging refused: SKILL.md failed the linter.", file=sys.stderr)
        return 2
    except (PackageError, OSError, ValueError) as exc:
        print(f"Packaging failed: {exc}", file=sys.stderr)
        return 2
    rep = run.report
    for c in rep["checks"]:
        if c["stage"] == "precondition":
            print(f"  {c['status']:<4} {c['id']} {c['description']}" + (f" [{c['detail']}]" if c["detail"] and c["status"] == "FAIL" else ""))
    print("Checks: " + ", ".join(f"{k} {v}" for k, v in rep["check_summary"].items()))
    for c in rep["checks"]:
        if c["status"] == "FAIL" and c["stage"] != "precondition":
            print(f"  FAIL {c['id']} {c['description']}: expected {json.dumps(c['expected'], ensure_ascii=False)}, "
                  f"actual {json.dumps(c['actual'], ensure_ascii=False)}", file=sys.stderr)
    cn = rep["counts"]
    print(f"Rows: source {cn['source']} = packaged {cn['packaged']} + rejected {cn['rejected']} + excluded {cn['excluded']}")
    print(f"Sign-off {rep['signoff']['gate']}: {rep['signoff']['status']}" + (f" ({rep['signoff']['by']})" if rep["signoff"].get("by") else ""))
    print(f"Reports: {args.output_dir / REPORT_JSON}, {args.output_dir / REPORT_MD}")
    if run.packaged:
        print(f"Package: {run.zip_path} ({rep['zip']['size_bytes']} bytes, sha256 {rep['zip']['sha256'][:16]}...)")
        print("Result: PACKAGED")
        return 0
    print(f"Result: {rep['status']} - no ZIP written", file=sys.stderr)
    for f in rep["failed_checks"]:
        if not f.startswith("PKG-008: Package is a draft"):
            print(f"  - {f}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
