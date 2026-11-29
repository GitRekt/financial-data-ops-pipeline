"""Export a read-only snapshot of pipeline tables for Power BI."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path

from etl_sec_edgar.sec_ingest import DB_PATH
from genai_earnings_extractor.review_store import EXTRACTION_COLUMNS, get_extractions

OUTPUT_DIR = Path("data") / "power_bi"
TABLES = {
    "financials": "Fact_Financials",
    "dq_exceptions": "Fact_DQ_Audit_Log",
    "pipeline_logs": "Fact_Pipeline_Logs",
    "analyst_reviews": "Fact_Analyst_Reviews",
}


def export_snapshot(conn: sqlite3.Connection, output_dir: Path) -> dict[str, int]:
    """Write all reporting files from one consistent SQLite read transaction."""
    conn.execute("BEGIN")
    try:
        datasets = {}
        for filename, table in TABLES.items():
            cursor = conn.execute(f'SELECT * FROM "{table}"')
            datasets[filename] = (
                [column[0] for column in cursor.description],
                cursor.fetchall(),
            )
        datasets["earnings_review"] = (EXTRACTION_COLUMNS, get_extractions(conn))

        output_dir.mkdir(parents=True, exist_ok=True)
        counts = {}
        for name, (columns, rows) in datasets.items():
            path = output_dir / f"{name}.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(columns)
                writer.writerows(rows)
            counts[name] = len(rows)
        return counts
    finally:
        conn.rollback()


def main() -> None:
    db_path = Path(DB_PATH).resolve()
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}. Run the pipelines first.")
    with closing(sqlite3.connect(db_path)) as conn:
        counts = export_snapshot(conn, OUTPUT_DIR)
    for name, count in counts.items():
        print(f"{OUTPUT_DIR / (name + '.csv')}: {count} rows")


if __name__ == "__main__":
    main()
