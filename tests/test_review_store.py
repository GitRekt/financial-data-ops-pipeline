import sqlite3

import pytest

from genai_earnings_extractor.review_store import (
    ensure_review_table,
    get_extractions,
    save_review,
)


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.execute(
        """
        CREATE TABLE Fact_Earnings_Extractions (
            ticker TEXT,
            accession TEXT,
            filing_date TEXT,
            fiscal_quarter TEXT,
            gaap_eps REAL,
            non_gaap_eps REAL,
            revenue_usd_millions REAL,
            confidence_score REAL,
            evidence TEXT,
            source_url TEXT,
            review_status TEXT
        )
        """
    )
    connection.execute(
        """
        INSERT INTO Fact_Earnings_Extractions VALUES
        ('AAPL', 'acc-1', '2026-11-02', 'FY2026-Q4', 2.1, NULL, 114477, 0.95,
         'source quote', 'https://sec.gov/filing', 'Auto_Approved')
        """
    )
    ensure_review_table(connection)
    yield connection
    connection.close()


def test_saves_analyst_decision_without_changing_model_result(conn):
    save_review(conn, "acc-1", "AAPL", "Analyst", "Needs_Analyst_Review", "Check quote")

    row = get_extractions(conn)[0]
    assert row[10] == "Auto_Approved"
    assert row[11] == "Needs_Analyst_Review"
    assert row[12] == "Analyst"
    assert row[13] == "Check quote"
    assert row[15] == "Needs_Analyst_Review"


def test_latest_decision_is_current_and_prior_decision_is_retained(conn):
    save_review(conn, "acc-1", "AAPL", "Analyst A", "Needs_Analyst_Review", "First review")
    save_review(conn, "acc-1", "AAPL", "Analyst B", "Approved", "Verified against filing")

    assert get_extractions(conn)[0][11] == "Approved"
    assert conn.execute("SELECT COUNT(*) FROM Fact_Analyst_Reviews").fetchone()[0] == 2


@pytest.mark.parametrize(
    ("reviewer", "decision"),
    [("", "Approved"), ("Analyst", "Unknown")],
)
def test_rejects_invalid_review_input(conn, reviewer, decision):
    with pytest.raises(ValueError):
        save_review(conn, "acc-1", "AAPL", reviewer, decision)
