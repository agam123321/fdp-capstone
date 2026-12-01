"""Shared setup for the validation tests: run transform -> validate -> reconcile once on the sample workbook."""
import pytest

import reconciler
import validator
from transformer import Transformer
from vhelpers import SKILL_PATH, read_csv


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory, workbook_path):
    """Transformer, validator and reconciler run once into a temporary folder."""
    out = tmp_path_factory.mktemp("validation_out")
    Transformer(SKILL_PATH, source_csv=out / "source_items.csv", workbook=workbook_path, output_dir=out).run()
    val = validator.Validator(SKILL_PATH, output_dir=out, workbook=workbook_path)
    vrun = val.run()
    rec = reconciler.Reconciler(SKILL_PATH, out)
    rrep = rec.run()
    rec.write(rrep)
    results = read_csv(out / validator.RESULTS_CSV)
    by_row_rule = {}
    for r in results:
        if r["EXCEL_ROW"]:
            by_row_rule[(int(r["EXCEL_ROW"]), r["RULE_ID"])] = r
    return {
        "out": out, "validator": val, "run": vrun, "report": vrun.report, "reconciler": rec, "recon": rrep,
        "results": results, "by_row_rule": by_row_rule,
        "rejected": read_csv(out / validator.REJECTED_CSV),
        "staging": read_csv(out / "staging_items.csv"),
        "validated_staging": read_csv(out / validator.VALIDATED_DIR / "staging_items.csv"),
        "validated_main": read_csv(out / validator.VALIDATED_DIR / "EgpSystemItemsInterface.csv"),
        "validated_cats": read_csv(out / validator.VALIDATED_DIR / "EgpItemCategoriesInterface.csv"),
    }
