"""Shared pytest setup: put engine/ on sys.path and provide the sample workbook path."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "samples"))


@pytest.fixture(scope="session")
def workbook_path() -> Path:
    path = ROOT / "samples" / "ebs_inventory_items.xlsx"
    if not path.exists():
        import generate_sample
        generate_sample.build_workbook(path)
    return path
