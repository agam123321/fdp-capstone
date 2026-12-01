"""Tests for the end-to-end runner engine/run_pipeline.py (loader -> lint -> transform -> validate -> reconcile -> package)."""
import json
import zipfile
from pathlib import Path

import pytest

import run_pipeline

ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
STAGES = ["load", "lint", "transform", "validate", "reconcile", "package"]


def run(out: Path, workbook: Path, *extra: str, skill: Path = SKILL_PATH) -> int:
    return run_pipeline.main(["--skill", str(skill), "--workbook", str(workbook), "--output-dir", str(out), "--quiet", *extra])


def summary(out: Path) -> dict:
    return json.loads((out / "pipeline_summary.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def full_run(tmp_path_factory, workbook_path):
    out = tmp_path_factory.mktemp("pipeline_full")
    code = run(out, workbook_path, "--run-id", "RUN-E2E", "--batch-id", "3", "--signoff-by", "Jane Approver")
    return out, code


class TestFullRun:
    def test_exit_0_and_all_stages_pass_in_order(self, full_run):
        out, code = full_run
        assert code == 0
        s = summary(out)
        assert s["status"] == "PASS" and s["exit_code"] == 0 and s["completed_all_stages"] and s["stopped_at"] is None
        assert [x["stage"] for x in s["stages"]] == STAGES
        assert [x["number"] for x in s["stages"]] == [1, 2, 3, 4, 5, 6]
        assert all(x["status"] == "PASS" and x["exit_code"] == 0 for x in s["stages"])

    def test_every_stage_artifact_exists(self, full_run):
        out, _ = full_run
        for name in ("source_items.csv", "EgpSystemItemsInterface.csv", "EgpItemCategoriesInterface.csv", "staging_items.csv",
                     "excluded_items.csv", "execution_log.jsonl", "transform_summary.json", "validation_report.json",
                     "rejected_rows.csv", "reconciliation_report.json", "package_report.json", "package_report.md",
                     "pipeline_summary.json", "validated/EgpSystemItemsInterface.csv", "package/InventoryItemImport_RUN-E2E.zip"):
            assert (out / name).exists(), name

    def test_results_match_the_sample_numbers(self, full_run):
        out, _ = full_run
        assert json.loads((out / "validation_report.json").read_text(encoding="utf-8"))["unresolved_errors"] == 0
        assert json.loads((out / "reconciliation_report.json").read_text(encoding="utf-8"))["status"] == "BALANCED"
        pr = json.loads((out / "package_report.json").read_text(encoding="utf-8"))
        assert pr["status"] == "PACKAGED" and pr["counts"]["packaged"] == 64
        assert pr["signoff"]["by"] == "Jane Approver"

    def test_run_and_batch_ids_flow_to_the_package(self, full_run):
        out, _ = full_run
        with zipfile.ZipFile(out / "package" / "InventoryItemImport_RUN-E2E.zip") as zf:
            assert zf.read("EgpSystemItemsInterface.csv").startswith(b"CREATE,3,")
            assert b"<run_id>RUN-E2E</run_id>" in zf.read("manifest.xml")
        assert summary(out)["package"]["status"] == "PACKAGED"

    def test_summary_records_parameters_and_timings(self, full_run):
        out, _ = full_run
        s = summary(out)
        assert s["parameters"]["run_id"] == "RUN-E2E" and s["parameters"]["signoff_by"] == "Jane Approver"
        assert all(isinstance(x["seconds"], float) for x in s["stages"])

    def test_console_output_shows_each_stage(self, tmp_path, workbook_path, capsys):
        code = run_pipeline.main(["--workbook", str(workbook_path), "--output-dir", str(tmp_path / "o"), "--allow-unsigned"])
        text = capsys.readouterr().out
        assert code == 0
        for n, st in enumerate(STAGES, start=1):
            assert f"[{n}/6] {st.upper()}" in text
        assert "Pipeline PASS" in text and "DRAFT" in text
        assert "Lint passed" in text and "BALANCED" in text and "Result: PACKAGED" in text

    def test_rerun_into_the_same_folder_is_stable(self, tmp_path, workbook_path):
        out = tmp_path / "o"
        assert run(out, workbook_path, "--signoff-by", "A") == 0
        first = (out / "package" / "InventoryItemImport_run-local.zip").read_bytes()
        assert run(out, workbook_path, "--signoff-by", "A") == 0
        with zipfile.ZipFile(out / "package" / "InventoryItemImport_run-local.zip") as zf:
            old = zipfile.ZipFile(__import__("io").BytesIO(first))
            assert zf.read("EgpSystemItemsInterface.csv") == old.read("EgpSystemItemsInterface.csv")


class TestSignoffGate:
    def test_without_signoff_the_run_stops_at_package_with_exit_1(self, tmp_path, workbook_path, capsys):
        code = run(tmp_path, workbook_path)
        assert code == 1
        s = summary(tmp_path)
        assert s["status"] == "FAIL" and s["stopped_at"] == "package" and s["exit_code"] == 1
        assert [x["status"] for x in s["stages"]] == ["PASS"] * 5 + ["FAIL"]
        assert not list(tmp_path.rglob("*.zip"))
        assert "PKG-008" in capsys.readouterr().err

    def test_allow_unsigned_gives_a_draft(self, tmp_path, workbook_path):
        assert run(tmp_path, workbook_path, "--allow-unsigned") == 0
        assert summary(tmp_path)["package"]["signoff"] == "PENDING"
        assert list(tmp_path.rglob("*.zip"))

    def test_until_reconcile_stops_before_packaging(self, tmp_path, workbook_path, capsys):
        assert run(tmp_path, workbook_path, "--until", "reconcile") == 0
        s = summary(tmp_path)
        assert s["status"] == "PASS" and not s["completed_all_stages"] and s["until"] == "reconcile"
        assert [x["status"] for x in s["stages"]] == ["PASS"] * 5 + ["NOT_REQUESTED"]
        assert not (tmp_path / "package").exists() and not (tmp_path / "package_report.json").exists()
        assert "no package was built" in capsys.readouterr().out

    def test_until_validate_skips_later_stages(self, tmp_path, workbook_path):
        assert run(tmp_path, workbook_path, "--until", "validate") == 0
        assert (tmp_path / "validation_report.json").exists() and not (tmp_path / "reconciliation_report.json").exists()


class TestStopsAtFirstFailingStage:
    def test_missing_workbook_fails_at_load_with_exit_2(self, tmp_path):
        code = run(tmp_path / "o", tmp_path / "missing.xlsx")
        assert code != 0
        s = summary(tmp_path / "o")
        assert s["stopped_at"] == "load" and s["exit_code"] == code
        assert [x["status"] for x in s["stages"]] == ["FAIL"] + ["SKIPPED"] * 5

    def test_broken_skill_fails_at_lint(self, tmp_path, workbook_path):
        broken = tmp_path / "SKILL.md"
        broken.write_text("---\nname: x\n---\n## Object\n", encoding="utf-8")
        code = run(tmp_path / "o", workbook_path, skill=broken)
        s = summary(tmp_path / "o")
        assert code == 1 and s["stopped_at"] == "lint" and s["exit_code"] == 1
        assert [x["status"] for x in s["stages"]] == ["PASS", "FAIL"] + ["SKIPPED"] * 4
        assert not (tmp_path / "o" / "EgpSystemItemsInterface.csv").exists()

    def test_missing_skill_stops_the_run(self, tmp_path, workbook_path):
        code = run(tmp_path / "o", workbook_path, skill=tmp_path / "nope.md")
        assert code != 0 and summary(tmp_path / "o")["stopped_at"] in ("lint", "transform")

    def test_stage_failures_stop_the_chain_and_carry_the_exit_code(self, tmp_path):
        """Stub stages: validator exit 1 (unresolved ERRORs) -> reconcile and package never run, exit code 1."""
        called = []

        def stage(name, code):
            def fn():
                called.append(name)
                return code
            return fn

        calls = {s: stage(s, 0) for s in STAGES}
        calls["validate"] = stage("validate", 1)
        args = run_pipeline.argparse.Namespace(
            skill=SKILL_PATH, workbook=tmp_path / "w.xlsx", output_dir=tmp_path, package_dir=None, run_id=None, batch_id=None,
            as_of=None, signoff_by="x", signoff_note="", allow_unsigned=False, until=None, quiet=True)
        s = run_pipeline.run_pipeline(args, calls, emit=lambda *_: None)
        assert called == ["load", "lint", "transform", "validate"]
        assert s["status"] == "FAIL" and s["stopped_at"] == "validate" and s["exit_code"] == 1
        assert [x["status"] for x in s["stages"]] == ["PASS"] * 3 + ["FAIL", "SKIPPED", "SKIPPED"]

    def test_reconciler_not_balanced_stops_before_package(self, tmp_path):
        calls = {s: (lambda: 0) for s in STAGES}
        calls["reconcile"] = lambda: 1
        args = run_pipeline.argparse.Namespace(
            skill=SKILL_PATH, workbook=tmp_path / "w.xlsx", output_dir=tmp_path, package_dir=None, run_id=None, batch_id=None,
            as_of=None, signoff_by="x", signoff_note="", allow_unsigned=False, until=None, quiet=True)
        s = run_pipeline.run_pipeline(args, calls, emit=lambda *_: None)
        assert s["stopped_at"] == "reconcile" and s["exit_code"] == 1
        assert s["stages"][-1]["status"] == "SKIPPED"

    def test_a_crashing_stage_is_reported_with_exit_2(self, tmp_path):
        def boom():
            raise RuntimeError("kaput")

        calls = {s: (lambda: 0) for s in STAGES}
        calls["transform"] = boom
        args = run_pipeline.argparse.Namespace(
            skill=SKILL_PATH, workbook=tmp_path / "w.xlsx", output_dir=tmp_path, package_dir=None, run_id=None, batch_id=None,
            as_of=None, signoff_by="x", signoff_note="", allow_unsigned=False, until=None, quiet=True)
        s = run_pipeline.run_pipeline(args, calls, emit=lambda *_: None)
        assert s["stopped_at"] == "transform" and s["exit_code"] == 2

    def test_argv_helper_skips_empty_values(self):
        assert run_pipeline._argv(("--a", "1"), ("--b", None), ("--c", ""), ("--d", False), ("--e", True)) == ["--a", "1", "--e"]


class TestPackagerGuardsInPipeline:
    def test_packager_refuses_stale_reports_from_another_run(self, tmp_path, workbook_path):
        """Reports of an older run must not be packaged: transform again, then package without validating."""
        import packager
        import transformer
        assert run(tmp_path, workbook_path, "--until", "reconcile", "--run-id", "OLD") == 0
        transformer.main(["--skill", str(SKILL_PATH), "--workbook", str(workbook_path), "--output-dir", str(tmp_path),
                          "--run-id", "NEW"])
        assert packager.main(["--skill", str(SKILL_PATH), "--output-dir", str(tmp_path), "--signoff-by", "Jane"]) == 1
        assert not list(tmp_path.rglob("*.zip"))
