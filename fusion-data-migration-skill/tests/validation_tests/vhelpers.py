"""Small helpers shared by the validation and reconciliation tests (tests/validation_tests is on sys.path)."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_PATH = ROOT / "skills" / "inventory-item" / "SKILL.md"
MAIN = "EgpSystemItemsInterface"
CATS = "EgpItemCategoriesInterface"


def read_csv(path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, header: list[str], rows: list[dict[str, str]]) -> None:
    with Path(path).open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)


def header_of(path) -> list[str]:
    with Path(path).open("r", encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))
