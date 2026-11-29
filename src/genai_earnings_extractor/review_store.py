from datetime import datetime, timezone
import sqlite3


DECISIONS = {"Approved", "Needs_Analyst_Review", "Rejected"}
EXTRACTION_COLUMNS = (
    "ticker",
    "accession",
    "filing_date",
    "fiscal_quarter",
    "gaap_eps",
    "non_gaap_eps",
    "revenue_usd_millions",
    "confidence_score",
    "evidence",
    "source_url",
    "model_status",
    "analyst_decision",
    "reviewer",
    "analyst_notes",
    "reviewed_at",
    "current_status",
)


def ensure_review_table(conn: sqlite3.Connection) -> None:
    """Create the append-only analyst decision table if it does not exist."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Fact_Analyst_Reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            accession TEXT NOT NULL,
            ticker TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (
                decision IN ('Approved', 'Needs_Analyst_Review', 'Rejected')
            ),
            notes TEXT NOT NULL DEFAULT '',
            reviewed_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def get_extractions(conn: sqlite3.Connection):
    """Return each extraction with its latest analyst decision, if any."""
    return conn.execute(
        """
        SELECT
            e.ticker,
            e.accession,
            e.filing_date,
            e.fiscal_quarter,
            e.gaap_eps,
            e.non_gaap_eps,
            e.revenue_usd_millions,
            e.confidence_score,
            e.evidence,
            e.source_url,
            e.review_status AS model_status,
            r.decision AS analyst_decision,
            r.reviewer,
            r.notes AS analyst_notes,
            r.reviewed_at,
            COALESCE(r.decision, e.review_status) AS current_status
        FROM Fact_Earnings_Extractions AS e
        LEFT JOIN Fact_Analyst_Reviews AS r
            ON r.review_id = (
                SELECT MAX(latest.review_id)
                FROM Fact_Analyst_Reviews AS latest
                WHERE latest.accession = e.accession
            )
        ORDER BY e.ticker
        """
    ).fetchall()


def save_review(
    conn: sqlite3.Connection,
    accession: str,
    ticker: str,
    reviewer: str,
    decision: str,
    notes: str = "",
) -> None:
    """Append a reviewed decision while preserving prior decisions."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise ValueError("Reviewer name is required")
    if decision not in DECISIONS:
        raise ValueError(f"Unsupported analyst decision: {decision}")
    if not accession or not ticker:
        raise ValueError("Ticker and accession are required")

    conn.execute(
        """
        INSERT INTO Fact_Analyst_Reviews
            (accession, ticker, reviewer, decision, notes, reviewed_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            accession,
            ticker,
            reviewer,
            decision,
            notes.strip(),
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
