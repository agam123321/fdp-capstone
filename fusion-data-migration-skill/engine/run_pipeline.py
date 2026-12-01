"""End-to-end runner: loader -> lint -> transform -> validate -> reconcile -> package.

Each stage is the CLI ``main()`` of the engine module of that name, called in process, so the runner shows exactly
what the stage prints and stops at the first stage that does not return 0.

Stages and what a non-zero exit means:
    1 load       loader.py       Excel workbook -> output/source_items.csv
    2 lint       linter.py       SKILL.md gates A, C to H, T (warnings do not stop the run)
    3 transform  transformer.py  source CSV -> FBDI tab CSVs, staging file, log, excluded rows
    4 validate   validator.py    validation report, rejected rows, validated set (exit 1 = unresolved ERRORs)
    5 reconcile  reconciler.py   source = accepted + rejected + excluded (exit 1 = NOT_BALANCED)
    6 package    packager.py     FBDI ZIP + manifest.xml (exit 1 = refused: PKG-007 / PKG-008 / integrity)

Package sign-off (PKG-008) is a manual gate. Pass ``--signoff-by NAME`` once the stakeholder has reviewed the
reports. Without it stage 6 refuses and the run ends with exit 1 after stages 1 to 5 completed; ``--allow-unsigned``
builds a draft package (sign-off PENDING). ``--until STAGE`` stops after a stage (for example ``--until reconcile``
to produce the reports for the stakeholder review before signing off).

Usage:
    python engine/run_pipeline.py [--skill PATH] [--workbook XLSX] [--output-dir DIR] [--package-dir DIR]
                                  [--run-id ID] [--batch-id N] [--as-of YYYY-MM-DD]
                                  [--signoff-by NAME] [--signoff-note TEXT] [--allow-unsigned]
                                  [--until STAGE] [--quiet]
Exit code: 0 = every requested stage passed, 1 = a stage failed a quality gate (the failed stage is named),
2 = input, usage or SKILL problem in a stage. The exit code is the exit code of the stage that stopped the run.
Writes ``pipeline_summary.json`` to the output folder.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

import linter
import loader
import packager
import reconciler
import transformer
import validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = PROJECT_ROOT / "skills" / "inventory-item" / "SKILL.md"
DEFAULT_WORKBOOK = PROJECT_ROOT / "samples" / "ebs_inventory_items.xlsx"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
SUMMARY_FILE = "pipeline_summary.json"
STAGES = ["load", "lint", "transform", "validate", "reconcile", "package"]
STAGE_TITLES = {
    "load": "Extract workbook to Source CSV", "lint": "Lint SKILL.md", "transform": "Transform to FBDI tab CSVs",
    "validate": "Validate transformed output", "reconcile": "Reconcile source to output",
    "package": "Package FBDI ZIP with manifest.xml",
}


def _argv(*pairs: tuple[str, Any]) -> list[str]:
    """Build an argv list from (option, value) pairs; pairs with an empty value are skipped."""
    out: list[str] = []
    for opt, value in pairs:
        if value is None or value == "" or value is False:
            continue
        out.append(opt)
        if value is not True:
            out.append(str(value))
    return out


def build_stage_calls(args: argparse.Namespace) -> dict[str, Callable[[], int]]:
    out = args.output_dir
    skill, workbook = args.skill, args.workbook
    source = out / "source_items.csv"

    def load() -> int:
        return loader.main(_argv(("--input", workbook), ("--output", source)))

    def lint() -> int:
        return linter.main([str(skill)])

    def transform() -> int:
        return transformer.main(_argv(("--skill", skill), ("--source", source), ("--workbook", workbook), ("--output-dir", out),
                                      ("--batch-id", args.batch_id), ("--run-id", args.run_id), ("--as-of", args.as_of)))

    def validate() -> int:
        return validator.main(_argv(("--skill", skill), ("--output-dir", out), ("--workbook", workbook), ("--as-of", args.as_of)))

    def reconcile() -> int:
        return reconciler.main(_argv(("--skill", skill), ("--output-dir", out)))

    def package() -> int:
        return packager.main(_argv(("--skill", skill), ("--output-dir", out), ("--package-dir", args.package_dir),
                                   ("--signoff-by", args.signoff_by), ("--signoff-note", args.signoff_note),
                                   ("--allow-unsigned", args.allow_unsigned)))

    return {"load": load, "lint": lint, "transform": transform, "validate": validate, "reconcile": reconcile, "package": package}


def _call(fn: Callable[[], int], quiet: bool) -> tuple[int, str, str]:
    """Run a stage; returns (exit code, stdout, stderr). A raised exception is reported as exit code 2."""
    out, err = io.StringIO(), io.StringIO()
    code: int
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = int(fn() or 0)
        except SystemExit as exc:  # argparse errors
            code = int(exc.code) if isinstance(exc.code, int) else 2
        except Exception as exc:  # noqa: BLE001 - the runner must report any stage crash with a clean exit code
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
            code = 2
    return code, out.getvalue(), err.getvalue()


def _indent(text: str) -> str:
    return "".join(f"    {line}\n" for line in text.splitlines())


def run_pipeline(args: argparse.Namespace, calls: dict[str, Callable[[], int]] | None = None, emit=print) -> dict[str, Any]:
    """Run the stages up to ``args.until`` and return the pipeline summary (also written to output/)."""
    calls = calls or build_stage_calls(args)
    last = STAGES.index(args.until) if args.until else len(STAGES) - 1
    selected = STAGES[: last + 1]
    started = dt.datetime.now(dt.timezone.utc)
    results: list[dict[str, Any]] = []
    stopped_at: str | None = None
    exit_code = 0
    for n, stage in enumerate(STAGES, start=1):
        if stage not in selected:
            results.append({"stage": stage, "number": n, "status": "NOT_REQUESTED", "exit_code": None, "seconds": 0.0})
            continue
        if stopped_at is not None:
            results.append({"stage": stage, "number": n, "status": "SKIPPED", "exit_code": None, "seconds": 0.0})
            continue
        emit(f"[{n}/{len(STAGES)}] {stage.upper():<9} {STAGE_TITLES[stage]}")
        t0 = time.perf_counter()
        code, so, se = _call(calls[stage], args.quiet)
        secs = round(time.perf_counter() - t0, 2)
        if not args.quiet or code != 0:
            if so.strip():
                emit(_indent(so).rstrip("\n"))
            if se.strip():
                emit(_indent(se).rstrip("\n"))
        status = "PASS" if code == 0 else "FAIL"
        emit(f"      -> {status} (exit {code}, {secs}s)")
        results.append({"stage": stage, "number": n, "status": status, "exit_code": code, "seconds": secs})
        if code != 0:
            stopped_at, exit_code = stage, code
    ok = stopped_at is None
    ran_all = ok and last == len(STAGES) - 1
    out = Path(args.output_dir)
    summary = {
        "pipeline": "inventory-item-migration", "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "PASS" if ok else "FAIL", "exit_code": exit_code, "stopped_at": stopped_at,
        "completed_all_stages": ran_all, "until": args.until or STAGES[-1], "stages": results,
        "parameters": {"run_id": args.run_id, "batch_id": args.batch_id, "as_of": args.as_of, "skill": str(args.skill),
                       "workbook": str(args.workbook), "output_dir": str(out),
                       "signoff_by": args.signoff_by or "", "allow_unsigned": bool(args.allow_unsigned)},
    }
    pr = _read_json(out / packager.REPORT_JSON)
    if pr and (ran_all or stopped_at == "package"):
        summary["package"] = {"status": pr.get("status"), "zip": (pr.get("zip") or {}).get("path"),
                              "signoff": (pr.get("signoff") or {}).get("status"), "report": packager.REPORT_JSON}
    out.mkdir(parents=True, exist_ok=True)
    (out / SUMMARY_FILE).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run loader, lint, transform, validate, reconcile and package in order.")
    ap.add_argument("--skill", type=Path, default=DEFAULT_SKILL, help="path to SKILL.md")
    ap.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK, help="EBS workbook (source items and lookup sheets)")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="folder for all intermediate files and reports")
    ap.add_argument("--package-dir", type=Path, help="folder for the ZIP (default: <output-dir>/package)")
    ap.add_argument("--run-id", help="override parameter RUN_ID (used in the ZIP name)")
    ap.add_argument("--batch-id", help="override parameter BATCH_ID")
    ap.add_argument("--as-of", help="override parameter AS_OF (YYYY-MM-DD)")
    ap.add_argument("--signoff-by", help="stakeholder name for the manual sign-off gate PKG-008 (recorded in manifest.xml)")
    ap.add_argument("--signoff-note", default="", help="optional note or reference stored with the sign-off")
    ap.add_argument("--allow-unsigned", action="store_true", help="package a draft with sign-off PENDING (dry run)")
    ap.add_argument("--until", choices=STAGES, help="stop after this stage (for example reconcile, before the sign-off)")
    ap.add_argument("--quiet", action="store_true", help="print only stage lines and failures")
    args = ap.parse_args(argv)
    args.output_dir = Path(args.output_dir)
    summary = run_pipeline(args)
    done = [s["stage"] for s in summary["stages"] if s["status"] == "PASS"]
    print()
    if summary["status"] == "PASS":
        print(f"Pipeline PASS: stages completed: {', '.join(done)}.")
        if not summary["completed_all_stages"]:
            print(f"Stopped after {summary['until']} as requested; no package was built.")
        elif (summary.get("package") or {}).get("signoff") == "PENDING":
            print("Note: the package is a DRAFT (sign-off PKG-008 PENDING).")
        print(f"Summary: {args.output_dir / SUMMARY_FILE}")
        return 0
    print(f"Pipeline FAIL at stage '{summary['stopped_at']}' (exit {summary['exit_code']}). Completed: {', '.join(done) or 'none'}.",
          file=sys.stderr)
    if summary["stopped_at"] == "package":
        print("Stages 1 to 5 completed. Check the package report for the refusal reason (sign-off PKG-008 needs --signoff-by).",
              file=sys.stderr)
    print(f"Summary: {args.output_dir / SUMMARY_FILE}", file=sys.stderr)
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
