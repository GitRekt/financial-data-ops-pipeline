import sqlite3
from contextlib import closing

from genai_earnings_extractor.build_demo_db import DEMO_REVIEWER, build_demo_db
from genai_earnings_extractor.review_store import ensure_review_table, save_review


def test_demo_db_anonymizes_reviewers_and_leaves_source_untouched(tmp_path):
    source = tmp_path / "source.db"
    target = tmp_path / "demo" / "demo.db"
    with closing(sqlite3.connect(source)) as conn:
        ensure_review_table(conn)
        save_review(conn, "acc-1", "CSCO", "Real Person", "Needs_Analyst_Review", "Gap too wide")

    build_demo_db(source, target)

    with closing(sqlite3.connect(target)) as conn:
        assert conn.execute("SELECT reviewer, notes FROM Fact_Analyst_Reviews").fetchall() == [
            (DEMO_REVIEWER, "Gap too wide")
        ]
    with closing(sqlite3.connect(source)) as conn:
        assert conn.execute("SELECT reviewer FROM Fact_Analyst_Reviews").fetchone()[0] == "Real Person"
    assert b"Real Person" not in target.read_bytes()
