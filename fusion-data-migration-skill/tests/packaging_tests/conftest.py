"""Shared setup for the packaging tests: transform -> validate -> reconcile once; each test works on a copy."""
import shutil
from pathlib import Path

import pytest

import reconciler
import validator
from transformer import Transformer

ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
MAIN = "EgpSystemItemsInterface"
CATS = "EgpItemCategoriesInterface"


@pytest.fixture(scope="session")
def base_out(tmp_path_factory, workbook_path):
    """Output folder with the transformer, validator and reconciler results (run id RUN-PKG, batch 7)."""
    out = tmp_path_factory.mktemp("pkg_base")
    Transformer(SKILL_PATH, source_csv=out / "source_items.csv", workbook=workbook_path, output_dir=out,
                params={"RUN_ID": "RUN-PKG", "BATCH_ID": "7"}).run()
    validator.Validator(SKILL_PATH, output_dir=out, workbook=workbook_path).run()
    rec = reconciler.Reconciler(SKILL_PATH, out)
    rec.write(rec.run())
    return out


@pytest.fixture()
def out_dir(base_out, tmp_path):
    """A private copy of the pipeline output that a test may damage."""
    dest = tmp_path / "output"
    shutil.copytree(base_out, dest)
    return dest
