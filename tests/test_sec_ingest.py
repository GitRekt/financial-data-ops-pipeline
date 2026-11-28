from etl_sec_edgar.sec_ingest import build_balance_sheet, get_concept_df


def fact(end, val, filed, start=None):
    row = {"end": end, "val": val, "filed": filed, "form": "10-K", "accn": filed}
    if start:
        row["start"] = start
    return row


def make_facts(assets, liabilities, equity):
    return {
        "facts": {
            "us-gaap": {
                "Assets": {"units": {"USD": assets}},
                "Liabilities": {"units": {"USD": liabilities}},
                "StockholdersEquity": {"units": {"USD": equity}},
            }
        }
    }


def test_keeps_latest_filed_value_for_restated_period():
    facts = make_facts(
        [fact("2025-12-31", 100, "2026-02-01"), fact("2025-12-31", 110, "2026-03-01")],
        [],
        [],
    )
    df = get_concept_df(facts, "Assets")
    assert df["val"].tolist() == [110]


def test_keeps_quarter_and_year_to_date_with_same_end_date():
    facts = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [
        fact("2026-06-30", 10, "2026-07-30", start="2026-04-01"),
        fact("2026-06-30", 30, "2026-07-30", start="2026-01-01"),
    ]}}}}}
    df = get_concept_df(facts, "NetIncomeLoss")
    assert len(df) == 2


def test_balanced_sheet_passes():
    facts = make_facts(
        [fact("2025-12-31", 100, "2026-02-01")],
        [fact("2025-12-31", 60, "2026-02-01")],
        [fact("2025-12-31", 40, "2026-02-01")],
    )
    assert build_balance_sheet(facts)["dq_status"].tolist() == ["PASS"]


def test_unbalanced_sheet_fails():
    facts = make_facts(
        [fact("2025-12-31", 100_000_000, "2026-02-01")],
        [fact("2025-12-31", 60_000_000, "2026-02-01")],
        [fact("2025-12-31", 30_000_000, "2026-02-01")],
    )
    assert build_balance_sheet(facts)["dq_status"].tolist() == ["FAIL_BALANCE"]


def test_missing_metric_is_flagged():
    facts = make_facts(
        [fact("2025-12-31", 100, "2026-02-01")],
        [fact("2025-12-31", 60, "2026-02-01")],
        [fact("2024-12-31", 40, "2025-02-01"), fact("2025-12-31", 40, "2026-02-01")],
    )
    status = build_balance_sheet(facts).set_index("end")["dq_status"]
    assert status["2024-12-31"] == "FAIL_MISSING"
    assert status["2025-12-31"] == "PASS"
