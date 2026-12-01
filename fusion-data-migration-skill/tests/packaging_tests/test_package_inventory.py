"""Packaging tests (TC-P01 to TC-P04 of the SKILL.md traceability table and the refusal cases of PKG-001 to PKG-008).

Every test works on a private copy of a transformer + validator + reconciler output folder (see conftest.py).
"""
import csv
import hashlib
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import packager
from packager import Packager

ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
MAIN = "EgpSystemItemsInterface"
CATS = "EgpItemCategoriesInterface"
MAIN_FILE, CATS_FILE = f"{MAIN}.csv", f"{CATS}.csv"
ZIP_NAME = "InventoryItemImport_RUN-PKG.zip"


# ---------------------------------------------------------------------------------------------- helpers
def pack(out: Path, signoff_by: str | None = "Jane Approver", **kw):
    return Packager(SKILL_PATH, out, signoff_by=signoff_by, **kw).run()


def rows_of(blob: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(blob.decode("utf-8"), newline="")))


def zip_members(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as zf:
        return {n: zf.read(n) for n in zf.namelist()}


def edit_json(path: Path, fn) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def failed_ids(run) -> set[str]:
    return {c["id"] for c in run.report["checks"] if c["status"] == "FAIL" and c["severity"] == "ERROR"}


def assert_refused(run, out: Path, rule: str):
    assert run.status == packager.STATUS_REFUSED
    assert not run.packaged and run.zip_path is None
    assert rule in failed_ids(run)
    assert not list(out.rglob("*.zip")), "no ZIP may be written when packaging is refused"
    assert (out / packager.REPORT_JSON).exists() and (out / packager.REPORT_MD).exists()


@pytest.fixture()
def packaged(out_dir):
    run = pack(out_dir)
    assert run.packaged, run.report["failed_checks"]
    return run, out_dir


# ---------------------------------------------------------------------------------------------- TC-P01
class TestZipStructure:
    def test_tc_p01_zip_opens_and_holds_expected_files(self, packaged):
        run, out = packaged
        assert run.zip_path == out / "package" / ZIP_NAME
        with zipfile.ZipFile(run.zip_path) as zf:
            assert zf.testzip() is None
            assert sorted(zf.namelist()) == sorted([MAIN_FILE, CATS_FILE, "manifest.xml"])

    def test_zip_is_flat_and_has_no_staging_file(self, packaged):
        run, _ = packaged
        names = zip_members(run.zip_path)
        assert all("/" not in n and "\\" not in n for n in names)
        assert "staging_items.csv" not in names
        assert len(names) == len(set(names))

    def test_zip_name_follows_skill_pattern_with_run_id(self, out_dir):
        assert pack(out_dir).zip_path.name == "InventoryItemImport_RUN-PKG.zip"

    def test_no_header_row_in_package_and_columns_follow_target_tab(self, packaged):
        run, out = packaged
        members = zip_members(run.zip_path)
        for name, tab in ((MAIN_FILE, MAIN), (CATS_FILE, CATS)):
            header = rows_of((out / "validated" / name).read_bytes())[0]
            first = rows_of(members[name])[0]
            assert first != header, "header_row_in_package is false in SKILL.md"
            assert len(first) == len(header)
        assert members[MAIN_FILE].startswith(b"CREATE,7,")  # TRANSACTION_TYPE, BATCH_ID (run parameter)

    def test_csv_conventions_utf8_crlf_no_bom(self, packaged):
        run, _ = packaged
        for name, blob in zip_members(run.zip_path).items():
            if name == "manifest.xml":
                continue
            assert not blob.startswith(b"\xef\xbb\xbf")
            blob.decode("utf-8")
            assert blob.endswith(b"\r\n")
            assert b"\n" not in blob.replace(b"\r\n", b"")  # no bare LF, embedded line breaks were removed by TR-003

    def test_special_characters_survive(self, packaged):
        run, out = packaged
        text = zip_members(run.zip_path)[MAIN_FILE].decode("utf-8")
        validated = (out / "validated" / MAIN_FILE).read_bytes().decode("utf-8")
        assert any(ord(ch) > 127 for ch in text), "sample has a unicode description (Excel row 91)"
        assert '""' in text, "quotes are escaped CSV style (Excel row 92)"
        for ch in set(text):
            if ord(ch) > 127:
                assert ch in validated

    def test_packaged_data_equals_validated_set_row_for_row(self, packaged):
        run, out = packaged
        members = zip_members(run.zip_path)
        for name in (MAIN_FILE, CATS_FILE):
            assert rows_of(members[name]) == rows_of((out / "validated" / name).read_bytes())[1:]

    def test_package_dir_option(self, out_dir, tmp_path):
        run = pack(out_dir, package_dir=tmp_path / "elsewhere")
        assert run.zip_path == tmp_path / "elsewhere" / ZIP_NAME and run.zip_path.exists()

    def test_data_files_are_reproducible(self, out_dir, tmp_path):
        a = zip_members(pack(out_dir, package_dir=tmp_path / "a").zip_path)
        b = zip_members(pack(out_dir, package_dir=tmp_path / "b").zip_path)
        assert a[MAIN_FILE] == b[MAIN_FILE] and a[CATS_FILE] == b[CATS_FILE]

    def test_rerun_replaces_the_zip(self, out_dir):
        first = pack(out_dir)
        second = pack(out_dir)
        assert first.zip_path == second.zip_path and second.packaged
        assert len(list((out_dir / "package").glob("*.zip"))) == 1


# ---------------------------------------------------------------------------------------------- TC-P02
class TestManifest:
    @pytest.fixture()
    def manifest(self, packaged):
        run, out = packaged
        root = ET.fromstring(zip_members(run.zip_path)["manifest.xml"])  # parses = well-formed
        return root, run, out

    def test_tc_p02_manifest_parses_and_has_required_elements(self, manifest):
        root, _, _ = manifest
        assert root.tag == "manifest"
        for tag in ("object", "run_id", "created_utc", "source_row_count", "files"):  # package.manifest.required_elements
            assert root.find(tag) is not None, tag
        for tag in ("batch_id", "skill", "package", "row_counts", "validation", "reconciliation", "signoff"):
            assert root.find(tag) is not None, tag

    def test_manifest_has_xml_declaration_and_utf8(self, packaged):
        run, _ = packaged
        assert zip_members(run.zip_path)["manifest.xml"].startswith(b"<?xml version='1.0' encoding='utf-8'?>")

    def test_metadata_values(self, manifest):
        root, _, _ = manifest
        assert root.findtext("object") == "Inventory Item"
        assert root.findtext("run_id") == "RUN-PKG"
        assert root.findtext("batch_id") == "7"
        assert root.findtext("source_row_count") == "96"
        assert root.findtext("created_utc").endswith("Z")
        skill = root.find("skill")
        assert skill.get("name") == "inventory-item-migration" and skill.get("status") and int(skill.get("open_tbd")) >= 0
        pk = root.find("package")
        assert (pk.get("name"), pk.get("encoding"), pk.get("line_ending"), pk.get("header_row")) == (ZIP_NAME, "utf-8", "CRLF", "false")

    def test_file_entries_have_name_tab_row_count_sha256(self, manifest):
        root, run, _ = manifest
        members = zip_members(run.zip_path)
        entries = {f.get("name"): f for f in root.findall("files/file")}
        assert set(entries) == {MAIN_FILE, CATS_FILE}
        for name, tab in ((MAIN_FILE, MAIN), (CATS_FILE, CATS)):
            e = entries[name]
            assert e.get("tab") == tab
            assert e.get("row_count") == "64" == str(len(rows_of(members[name])))
            assert e.get("sha256") == hashlib.sha256(members[name]).hexdigest()
            assert e.get("size_bytes") == str(len(members[name]))

    def test_columns_listed_in_order(self, manifest):
        root, _, out = manifest
        for f in root.findall("files/file"):
            header = rows_of((out / "validated" / f.get("name")).read_bytes())[0]
            cols = f.findall("columns/column")
            assert [c.get("name") for c in cols] == header
            assert [int(c.get("position")) for c in cols] == list(range(1, len(header) + 1))

    def test_main_tab_has_23_columns_and_categories_6(self, manifest):
        root, _, _ = manifest
        counts = {f.get("tab"): len(f.findall("columns/column")) for f in root.findall("files/file")}
        assert counts == {MAIN: 23, CATS: 6}

    def test_validation_and_reconciliation_status_recorded(self, manifest):
        root, _, out = manifest
        v, r = root.find("validation"), root.find("reconciliation")
        assert v.get("status") == "PASS_WITH_REJECTIONS" and v.get("unresolved_errors") == "0"
        assert (v.get("records_accepted"), v.get("records_rejected")) == ("64", "25")
        assert r.get("status") == "BALANCED" and r.get("equation") == "96 = 64 + 25 + 7"
        assert v.get("report_sha256") == hashlib.sha256((out / "validation_report.json").read_bytes()).hexdigest()
        assert r.get("report_sha256") == hashlib.sha256((out / "reconciliation_report.json").read_bytes()).hexdigest()

    def test_signoff_recorded(self, manifest):
        root, _, _ = manifest
        s = root.find("signoff")
        assert (s.get("gate"), s.get("status"), s.get("by")) == ("PKG-008", "SIGNED_OFF", "Jane Approver")
        assert s.get("date_utc").endswith("Z")

    def test_signoff_note_is_stored_and_xml_escaped(self, out_dir):
        run = pack(out_dir, signoff_note='Ticket <CHG-1> & "approved"')
        s = ET.fromstring(zip_members(run.zip_path)["manifest.xml"]).find("signoff")
        assert s.get("note") == 'Ticket <CHG-1> & "approved"'

    def test_signoff_name_with_special_characters(self, out_dir):
        run = pack(out_dir, signoff_by="Zoë O'Brien & Co <QA>")
        assert ET.fromstring(zip_members(run.zip_path)["manifest.xml"]).find("signoff").get("by") == "Zoë O'Brien & Co <QA>"

    def test_created_utc_can_be_fixed(self, out_dir):
        run = pack(out_dir, created_utc="2025-01-02T03:04:06Z")
        assert ET.fromstring(zip_members(run.zip_path)["manifest.xml"]).findtext("created_utc") == "2025-01-02T03:04:06Z"


# ---------------------------------------------------------------------------------------------- TC-P03
class TestRowCounts:
    def test_tc_p03_manifest_counts_reconcile_with_validated_and_transformed_files(self, packaged):
        run, out = packaged
        root = ET.fromstring(zip_members(run.zip_path)["manifest.xml"])
        rc = root.find("row_counts")
        c = {k: int(rc.get(k)) for k in ("source", "excluded", "transformed", "rejected", "packaged")}
        assert c == {"source": 96, "excluded": 7, "transformed": 89, "rejected": 25, "packaged": 64}
        assert c["packaged"] == c["transformed"] - c["rejected"]  # PKG-005
        assert c["source"] == c["packaged"] + c["rejected"] + c["excluded"]
        for name in (MAIN_FILE, CATS_FILE):
            transformed = len(rows_of((out / name).read_bytes())) - 1
            validated = len(rows_of((out / "validated" / name).read_bytes())) - 1
            entry = next(f for f in root.findall("files/file") if f.get("name") == name)
            assert transformed - c["rejected"] == validated == int(entry.get("row_count"))

    def test_package_report_counts_and_files(self, packaged):
        run, out = packaged
        rep = json.loads((out / "package_report.json").read_text(encoding="utf-8"))
        assert rep["status"] == "PACKAGED" and rep["packaged"] is True
        assert rep["counts"] == {"source": 96, "excluded": 7, "transformed": 89, "rejected": 25, "packaged": 64, "equation_holds": True}
        assert {f["name"]: f["row_count"] for f in rep["files"]} == {MAIN_FILE: 64, CATS_FILE: 64}
        assert rep["zip"]["sha256"] == hashlib.sha256(run.zip_path.read_bytes()).hexdigest()
        assert rep["zip"]["members"] == [MAIN_FILE, CATS_FILE, "manifest.xml"]
        assert rep["signoff"]["status"] == "SIGNED_OFF" and rep["signoff"]["by"] == "Jane Approver"
        assert all(rep["check_summary"][f"PKG-00{i}"] == "PASS" for i in range(1, 9))
        assert rep["failed_checks"] == []

    def test_package_report_markdown_written(self, packaged):
        _, out = packaged
        md = (out / "package_report.md").read_text(encoding="utf-8")
        assert "Status: **PACKAGED**" in md and "**PKG-008 sign-off (manual gate): SIGNED_OFF** by Jane Approver" in md
        assert "source 96 = packaged 64 + rejected 25 + excluded 7" in md

    def test_open_tbds_are_reported_not_hidden(self, packaged):
        run, _ = packaged
        assert len(run.report["open_tbd"]) == 19
        assert any("TBD-013" in n for n in run.report["notes"])

    def test_verify_passes_standalone(self, packaged):
        run, out = packaged
        checks = Packager(SKILL_PATH, out, signoff_by="x").verify(run.zip_path)
        assert checks and all(c.passed for c in checks if c.severity == "ERROR")
        assert {c.id for c in checks} >= {"PKG-001", "PKG-002", "PKG-003", "PKG-004", "PKG-005", "PKG-006", "PKG-008"}


# ---------------------------------------------------------------------------------------------- TC-P04 refusals
class TestRefusals:
    def test_tc_p04_unresolved_errors_refuse(self, out_dir):
        edit_json(out_dir / "validation_report.json", lambda d: d.update(unresolved_errors=3))
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_validation_status_fail_refuses(self, out_dir):
        edit_json(out_dir / "validation_report.json", lambda d: d.update(status="FAIL"))
        run = pack(out_dir)
        assert_refused(run, out_dir, "PKG-007")
        assert any("not FAIL" in c["description"] and c["status"] == "FAIL" for c in run.report["checks"])

    def test_revalidation_findings_refuse(self, out_dir):
        edit_json(out_dir / "validation_report.json", lambda d: d["validated_set"]["revalidation"].update(error_failures=2))
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_unbalanced_reconciliation_refuses(self, out_dir):
        edit_json(out_dir / "reconciliation_report.json", lambda d: d.update(status="NOT_BALANCED", balanced=False))
        run = pack(out_dir)
        assert_refused(run, out_dir, "PKG-007")
        assert any("BALANCED" in c["description"] and c["status"] == "FAIL" for c in run.report["checks"])

    def test_reconciliation_equation_not_holding_refuses(self, out_dir):
        edit_json(out_dir / "reconciliation_report.json", lambda d: d["equation"].update(holds=False))
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_missing_validation_report_refuses(self, out_dir):
        (out_dir / "validation_report.json").unlink()
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_missing_reconciliation_report_refuses(self, out_dir):
        (out_dir / "reconciliation_report.json").unlink()
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_missing_transform_summary_refuses(self, out_dir):
        (out_dir / "transform_summary.json").unlink()
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_stale_reports_refuse(self, out_dir):
        edit_json(out_dir / "reconciliation_report.json", lambda d: d.update(run_id="OTHER-RUN"))
        assert_refused(pack(out_dir), out_dir, "PKG-007")

    def test_missing_required_file_refuses(self, out_dir):
        (out_dir / "validated" / MAIN_FILE).unlink()
        run = pack(out_dir)
        assert_refused(run, out_dir, "PKG-002")
        assert any(MAIN_FILE in c["description"] and "required file present" in c["description"] and c["status"] == "FAIL"
                   for c in run.report["checks"])

    def test_missing_validated_folder_refuses(self, out_dir):
        import shutil
        shutil.rmtree(out_dir / "validated")
        assert_refused(pack(out_dir), out_dir, "PKG-002")

    def test_missing_optional_file_is_skipped_with_warning(self, out_dir):
        (out_dir / "validated" / CATS_FILE).unlink()
        run = pack(out_dir)
        warn = [c for c in run.report["checks"] if c["severity"] == "WARNING" and c["status"] == "FAIL"]
        # SKILL.md marks the categories file optional: the package holds the main tab and the manifest only
        assert any(CATS_FILE in c["description"] for c in warn)
        assert run.packaged
        assert sorted(zip_members(run.zip_path)) == sorted([MAIN_FILE, "manifest.xml"])

    def test_tampered_column_name_refuses(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        path.write_bytes(path.read_bytes().replace(b"ITEM_CLASS_NAME", b"ITEM_CLASS_NAMX", 1))
        run = pack(out_dir)
        assert_refused(run, out_dir, "PKG-003")
        assert any("header row equals the tab definition" in c["description"] and c["status"] == "FAIL" for c in run.report["checks"])

    def test_tampered_column_order_refuses(self, out_dir):
        path = out_dir / "validated" / CATS_FILE
        lines = path.read_bytes().split(b"\r\n")
        lines[0] = b"TRANSACTION_TYPE,BATCH_ID,ITEM_NUMBER,ORGANIZATION_CODE,CATEGORY_SET_NAME,CATEGORY_NAME"
        path.write_bytes(b"\r\n".join(lines))
        assert_refused(pack(out_dir), out_dir, "PKG-003")

    def test_missing_column_refuses(self, out_dir):
        path = out_dir / "validated" / CATS_FILE
        rows = rows_of(path.read_bytes())
        out = io.StringIO(newline="")
        csv.writer(out, lineterminator="\r\n").writerows([r[:-1] for r in rows])
        path.write_bytes(out.getvalue().encode("utf-8"))
        assert_refused(pack(out_dir), out_dir, "PKG-003")

    def test_ragged_row_refuses(self, out_dir):
        path = out_dir / "validated" / CATS_FILE
        path.write_bytes(path.read_bytes() + b"CREATE,7,SEA,EXTRA\r\n")
        assert_refused(pack(out_dir), out_dir, "PKG-003")

    def test_dropped_row_breaks_row_counts(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        lines = path.read_bytes().split(b"\r\n")
        del lines[5]
        path.write_bytes(b"\r\n".join(lines))
        assert_refused(pack(out_dir), out_dir, "PKG-005")

    def test_extra_row_breaks_row_counts(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        lines = path.read_bytes().split(b"\r\n")
        path.write_bytes(b"\r\n".join(lines[:-1] + [lines[1], b""]))
        assert_refused(pack(out_dir), out_dir, "PKG-005")

    def test_non_utf8_file_refuses(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        path.write_bytes(path.read_bytes().replace(b"Inventory", b"Invent\xf6ry", 1) if b"Inventory" in path.read_bytes()
                         else path.read_bytes() + b"\xff\xfe\r\n")
        assert_refused(pack(out_dir), out_dir, "PKG-004")

    def test_byte_order_mark_refuses(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        assert_refused(pack(out_dir), out_dir, "PKG-004")

    def test_wrong_line_endings_refuse(self, out_dir):
        path = out_dir / "validated" / MAIN_FILE
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        assert_refused(pack(out_dir), out_dir, "PKG-004")

    def test_wrong_delimiter_refuses(self, out_dir):
        path = out_dir / "validated" / CATS_FILE
        path.write_bytes(path.read_bytes().replace(b",", b";"))
        assert_refused(pack(out_dir), out_dir, "PKG-003")

    def test_no_signoff_refuses_pkg_008(self, out_dir):
        run = pack(out_dir, signoff_by=None)
        assert_refused(run, out_dir, "PKG-008")
        assert run.report["signoff"]["status"] == "PENDING"

    def test_blank_signoff_name_refuses(self, out_dir):
        assert_refused(pack(out_dir, signoff_by="   "), out_dir, "PKG-008")

    def test_allow_unsigned_builds_a_draft_with_pending_signoff(self, out_dir):
        run = pack(out_dir, signoff_by=None, allow_unsigned=True)
        assert run.packaged
        s = ET.fromstring(zip_members(run.zip_path)["manifest.xml"]).find("signoff")
        assert s.get("status") == "PENDING" and s.get("by") == ""
        assert run.report["check_summary"]["PKG-008"] == "WARN"

    def test_allow_unsigned_does_not_bypass_pkg_007(self, out_dir):
        edit_json(out_dir / "validation_report.json", lambda d: d.update(unresolved_errors=1))
        assert_refused(pack(out_dir, signoff_by=None, allow_unsigned=True), out_dir, "PKG-007")

    def test_refusal_removes_nothing_and_leaves_old_zip_untouched_when_no_new_one_built(self, out_dir):
        ok = pack(out_dir)
        old = ok.zip_path.read_bytes()
        edit_json(out_dir / "validation_report.json", lambda d: d.update(unresolved_errors=1))
        assert pack(out_dir).status == packager.STATUS_REFUSED
        assert ok.zip_path.read_bytes() == old  # the refused run writes no ZIP (and does not touch an earlier one)

    def test_report_of_a_refusal_lists_failed_checks(self, out_dir):
        edit_json(out_dir / "reconciliation_report.json", lambda d: d.update(status="NOT_BALANCED"))
        rep = json.loads((pack(out_dir).report and (out_dir / "package_report.json")).read_text(encoding="utf-8"))
        assert rep["status"] == "REFUSED" and rep["zip"] is None and rep["manifest"] is None
        assert any("BALANCED" in f for f in rep["failed_checks"])
        assert rep["check_summary"]["PKG-007"] == "FAIL" and rep["check_summary"]["PKG-001"] == "NOT_RUN"

    def test_lint_failure_is_an_error(self, out_dir, tmp_path):
        bad = tmp_path / "SKILL.md"
        bad.write_text("# nothing here\n", encoding="utf-8")
        with pytest.raises(packager.LintFailed):
            Packager(bad, out_dir, signoff_by="x").run()

    def test_missing_skill_is_an_error(self, out_dir, tmp_path):
        with pytest.raises(packager.PackageError):
            Packager(tmp_path / "missing.md", out_dir)


# ---------------------------------------------------------------------------------------------- post-package verification
class TestPostPackageVerification:
    def rebuild(self, src: Path, dest: Path, change) -> Path:
        members = zip_members(src)
        change(members)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for n, b in members.items():
                zf.writestr(n, b)
        return dest

    def verify(self, out, path):
        return Packager(SKILL_PATH, out, signoff_by="x").verify(path)

    def bad(self, checks):
        return {c.id for c in checks if not c.passed and c.severity == "ERROR"}

    def test_corrupt_zip_fails_pkg_001(self, packaged, tmp_path):
        run, out = packaged
        broken = tmp_path / "broken.zip"
        broken.write_bytes(run.zip_path.read_bytes()[:200])
        assert "PKG-001" in self.bad(self.verify(out, broken))

    def test_not_a_zip_fails_pkg_001(self, packaged, tmp_path):
        _, out = packaged
        junk = tmp_path / "junk.zip"
        junk.write_bytes(b"this is not a zip")
        assert self.bad(self.verify(out, junk)) == {"PKG-001"}

    def test_flipped_byte_fails_crc(self, packaged, tmp_path):
        run, out = packaged
        data = bytearray(run.zip_path.read_bytes())
        data[60] ^= 0xFF  # inside the first member's compressed data
        broken = tmp_path / "flip.zip"
        broken.write_bytes(bytes(data))
        assert self.bad(self.verify(out, broken))

    def test_missing_manifest_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "a.zip", lambda m: m.pop("manifest.xml"))
        assert {"PKG-002", "PKG-006"} <= self.bad(self.verify(out, z))

    def test_missing_data_file_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "b.zip", lambda m: m.pop(CATS_FILE))
        assert "PKG-002" in self.bad(self.verify(out, z))

    def test_unexpected_file_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "c.zip", lambda m: m.update({"staging_items.csv": b"x\r\n"}))
        assert "PKG-002" in self.bad(self.verify(out, z))

    def test_data_changed_after_manifest_detected_by_hash(self, packaged, tmp_path):
        run, out = packaged

        def change(m):
            m[MAIN_FILE] = m[MAIN_FILE].replace(b",SEA,", b",DAL,", 1)

        z = self.rebuild(run.zip_path, tmp_path / "d.zip", change)
        bad = self.bad(self.verify(out, z))
        assert "PKG-006" in bad and "PKG-005" in bad  # sha256 and the comparison with the validated set

    def test_manifest_row_count_mismatch_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "e.zip",
                         lambda m: m.update({"manifest.xml": m["manifest.xml"].replace(b'row_count="64"', b'row_count="63"', 1)}))
        assert "PKG-005" in self.bad(self.verify(out, z))

    def test_manifest_not_well_formed_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "f.zip", lambda m: m.update({"manifest.xml": b"<manifest><files></manifest>"}))
        assert "PKG-006" in self.bad(self.verify(out, z))

    def test_manifest_missing_element_detected(self, packaged, tmp_path):
        run, out = packaged
        z = self.rebuild(run.zip_path, tmp_path / "g.zip",
                         lambda m: m.update({"manifest.xml": m["manifest.xml"].replace(b"run_id", b"runid")}))
        assert "PKG-006" in self.bad(self.verify(out, z))

    def test_manifest_missing_sha256_attribute_detected(self, packaged, tmp_path):
        run, out = packaged
        root = ET.fromstring(zip_members(run.zip_path)["manifest.xml"])
        del root.find("files/file").attrib["sha256"]
        z = self.rebuild(run.zip_path, tmp_path / "h.zip", lambda m: m.update({"manifest.xml": ET.tostring(root)}))
        assert "PKG-006" in self.bad(self.verify(out, z))

    def test_header_row_in_zip_detected(self, packaged, tmp_path):
        run, out = packaged
        header = (out / "validated" / CATS_FILE).read_bytes().split(b"\r\n")[0] + b"\r\n"
        z = self.rebuild(run.zip_path, tmp_path / "i.zip", lambda m: m.update({CATS_FILE: header + m[CATS_FILE]}))
        assert "PKG-003" in self.bad(self.verify(out, z))

    def test_wrong_zip_file_name_detected(self, packaged, tmp_path):
        run, out = packaged
        renamed = tmp_path / "Something.zip"
        renamed.write_bytes(run.zip_path.read_bytes())
        assert "PKG-002" in self.bad(self.verify(out, renamed))

    def test_failed_verification_leaves_no_zip(self, out_dir, monkeypatch):
        """If the post-package verification fails, the ZIP is removed and the run is not PACKAGED."""
        orig = Packager._manifest

        def corrupt(self, *a, **k):
            return orig(self, *a, **k).replace(b"<source_row_count>96<", b"<source_row_count>95<")

        monkeypatch.setattr(Packager, "_manifest", corrupt)
        run = pack(out_dir)
        assert run.status == packager.STATUS_FAILED_VERIFICATION and not run.packaged and run.zip_path is None
        assert not list(out_dir.rglob("*.zip"))
        assert "PKG-005" in failed_ids(run)


# ---------------------------------------------------------------------------------------------- CLI
class TestPackagerCli:
    def test_exit_0_when_packaged(self, out_dir, capsys):
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir), "--signoff-by", "Jane"]) == 0
        text = capsys.readouterr().out
        assert "Result: PACKAGED" in text and "PKG-008 Business stakeholder sign-off is recorded" in text
        assert (out_dir / "package" / ZIP_NAME).exists()

    def test_exit_1_without_signoff_and_no_zip(self, out_dir, capsys):
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir)]) == 1
        err = capsys.readouterr().err
        assert "REFUSED" in err and "PKG-008" in err
        assert not list(out_dir.rglob("*.zip"))

    def test_exit_1_on_unresolved_errors(self, out_dir, capsys):
        edit_json(out_dir / "validation_report.json", lambda d: d.update(unresolved_errors=2))
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir), "--signoff-by", "Jane"]) == 1
        assert "PKG-007" in capsys.readouterr().err and not list(out_dir.rglob("*.zip"))

    def test_exit_1_when_not_balanced(self, out_dir):
        edit_json(out_dir / "reconciliation_report.json", lambda d: d.update(status="NOT_BALANCED"))
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir), "--signoff-by", "Jane"]) == 1
        assert not list(out_dir.rglob("*.zip"))

    def test_exit_2_missing_skill(self, out_dir, tmp_path, capsys):
        assert packager.main(["--skill", str(tmp_path / "nope.md"), "--output-dir", str(out_dir)]) == 2
        assert "Packaging failed" in capsys.readouterr().err

    def test_exit_2_when_skill_fails_lint(self, out_dir, tmp_path):
        bad = tmp_path / "SKILL.md"
        bad.write_text("---\nname: x\n---\n## Object\n", encoding="utf-8")
        assert packager.main(["--skill", str(bad), "--output-dir", str(out_dir), "--signoff-by", "Jane"]) == 2

    def test_allow_unsigned_flag(self, out_dir):
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir), "--allow-unsigned"]) == 0

    def test_package_dir_flag(self, out_dir, tmp_path):
        target = tmp_path / "zips"
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(out_dir), "--signoff-by", "Jane",
                              "--package-dir", str(target)]) == 0
        assert (target / ZIP_NAME).exists()
