import csv
import sqlite3

import pytest

from genai_earnings_extractor.export_power_bi import export_snapshot, main
from genai_earnings_extractor.review_store import ensure_review_table, save_review


def test_exports_current_review_and_preserves_audit_history(tmp_path):
    with sqlite3.connect(":memory:") as conn:
        conn.execute(
            """CREATE TABLE Fact_Earnings_Extractions (
                ticker TEXT, accession TEXT, filing_date TEXT, fiscal_quarter TEXT,
                gaap_eps REAL, non_gaap_eps REAL, revenue_usd_millions REAL,
                confidence_score REAL, evidence TEXT, source_url TEXT, review_status TEXT
            )"""
        )
        conn.execute(
            """INSERT INTO Fact_Earnings_Extractions VALUES
                ('CSCO', 'acc-1', '2026-11-12', 'FY2027-Q1', 1.14, 1.4, 18500,
                 0.9, 'source', 'https://www.sec.gov/', 'Auto_Approved')"""
        )
        for table in ("Fact_Financials", "Fact_DQ_Audit_Log", "Fact_Pipeline_Logs"):
            conn.execute(f"CREATE TABLE {table} (ticker TEXT)")
        ensure_review_table(conn)
        save_review(conn, "acc-1", "CSCO", "Analyst", "Needs_Analyst_Review", "Check, please")
        counts = export_snapshot(conn, tmp_path)

    assert counts["earnings_review"] == 1
    assert counts["analyst_reviews"] == 1
    with (tmp_path / "earnings_review.csv").open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert row["model_status"] == "Auto_Approved"
    assert row["current_status"] == "Needs_Analyst_Review"
    assert row["analyst_notes"] == "Check, please"


def test_cli_exports_from_selected_database(tmp_path):
    db_path = tmp_path / "demo.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE Fact_Earnings_Extractions (
                ticker TEXT, accession TEXT, filing_date TEXT, fiscal_quarter TEXT,
                gaap_eps REAL, non_gaap_eps REAL, revenue_usd_millions REAL,
                confidence_score REAL, evidence TEXT, source_url TEXT, review_status TEXT
            )"""
        )
        for table in ("Fact_Financials", "Fact_DQ_Audit_Log", "Fact_Pipeline_Logs"):
            conn.execute(f"CREATE TABLE {table} (ticker TEXT)")
        ensure_review_table(conn)
    conn.close()

    out_dir = tmp_path / "out"
    main(["--db", str(db_path), "--output-dir", str(out_dir)])

    assert (out_dir / "earnings_review.csv").is_file()


def test_missing_table_fails_instead_of_exporting_incomplete_report(tmp_path):
    with sqlite3.connect(":memory:") as conn:
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            export_snapshot(conn, tmp_path)
    assert not list(tmp_path.iterdir())
