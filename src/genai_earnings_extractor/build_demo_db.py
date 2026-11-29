"""Build a shareable, anonymized copy of the local database for the hosted demo."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = PROJECT_ROOT / "financial_ops.db"
DEFAULT_TARGET = PROJECT_ROOT / "demo" / "financial_ops_demo.db"
DEMO_REVIEWER = "Demo Analyst"


def build_demo_db(source: Path = DEFAULT_SOURCE, target: Path = DEFAULT_TARGET) -> Path:
    if not source.exists():
        raise FileNotFoundError(f"Source database not found: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)

    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        has_reviews = dst.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'Fact_Analyst_Reviews'"
        ).fetchone()
        if has_reviews:
            dst.execute("UPDATE Fact_Analyst_Reviews SET reviewer = ?", (DEMO_REVIEWER,))
        dst.commit()
        dst.execute("VACUUM")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    args = parser.parse_args()
    print(f"Demo database written to {build_demo_db(args.source, args.target)}")


if __name__ == "__main__":
    main()
