import pandas as pd
import requests
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone

HEADERS = {"User-Agent": "Harshit harshitanand.dev@gmail.com"}
TOLERANCE_USD = 1_000_000
BALANCE_TAGS = ["Assets", "Liabilities", "StockholdersEquity"]
DB_PATH = "financial_ops.db"
TICKERS = ["AAPL", "MSFT", "JPM", "GOOGL", "NVDA", "AMZN", "GS", "BAC", "CSCO"]
SLA_SECONDS = {
    "Ingestion": 5,
    "DQ_Check": 1,
    "Load": 2,
    "Release_Fetch": 10,
    "GenAI_Extraction": 30,
}


def get_cik(ticker):
    """Look up a company's 10-digit CIK from its ticker."""
    response = requests.get(
        "https://www.sec.gov/files/company_tickers.json",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    tickers = pd.DataFrame.from_dict(response.json(), orient="index")
    tickers["cik_str"] = tickers["cik_str"].astype(str).str.zfill(10)

    matches = tickers.loc[tickers["ticker"] == ticker, "cik_str"]
    if matches.empty:
        raise ValueError(f"Ticker {ticker} was not found in the SEC ticker list")
    return matches.iloc[0]


def get_company_facts(cik):
    """Fetch every fact the company has reported to the SEC."""
    response = requests.get(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        headers=HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def get_concept_df(facts_json, tag, unit="USD"):
    """Return one latest-filed observation per reporting period for a fact."""
    df = pd.DataFrame(facts_json["facts"]["us-gaap"][tag]["units"][unit])

    # Income-statement facts need start and end; balance-sheet facts only need end.
    period_key = ["start", "end"] if "start" in df.columns else ["end"]
    df = df.sort_values("filed").drop_duplicates(subset=period_key, keep="last")
    df["metric"] = tag
    return df[period_key + ["val", "form", "filed", "accn", "metric"]]


def build_balance_sheet(facts_json):
    """Put balance-sheet values on one row per date and flag failed checks."""
    frames = [get_concept_df(facts_json, tag) for tag in BALANCE_TAGS]
    sheet = (
        pd.concat(frames)
        .pivot_table(index="end", columns="metric", values="val")
        .reset_index()
    )
    sheet.columns.name = None

    sheet["diff"] = sheet["Assets"] - (
        sheet["Liabilities"] + sheet["StockholdersEquity"]
    )
    sheet["dq_status"] = "PASS"
    sheet.loc[sheet["diff"].abs() > TOLERANCE_USD, "dq_status"] = "FAIL_BALANCE"
    # Checked last so a missing value is never reported as a balance failure.
    sheet.loc[sheet[BALANCE_TAGS].isna().any(axis=1), "dq_status"] = "FAIL_MISSING"
    return sheet


def utc_now():
    return datetime.now(timezone.utc)


def log_stage(conn, run_id, ticker, stage, start, records, status="Success", error=None):
    """Append one row to Fact_Pipeline_Logs describing how a stage went."""
    end = utc_now()
    duration = (end - start).total_seconds()
    if status == "Success" and duration > SLA_SECONDS[stage]:
        status = "SLA_Breach"
    row = {
        "run_id": run_id,
        "ticker": ticker,
        "stage": stage,
        "start_time": start.isoformat(timespec="seconds"),
        "end_time": end.isoformat(timespec="seconds"),
        "duration_sec": round(duration, 3),
        "records_processed": records,
        "status": status,
        "error": error,
    }
    pd.DataFrame([row]).to_sql(
        "Fact_Pipeline_Logs", conn, if_exists="append", index=False
    )


def save_for_ticker(conn, df, table, ticker):
    """Replace only this ticker's rows so other companies' rows are kept."""
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if table_exists:
        conn.execute(f"DELETE FROM {table} WHERE ticker = ?", (ticker,))
    df.to_sql(table, conn, if_exists="append", index=False)


def run_ticker(conn, run_id, ticker):
    """Run every stage for one company, logging each stage as it finishes."""
    stage, start = "Ingestion", utc_now()
    try:
        cik = get_cik(ticker)
        facts = get_company_facts(cik)
        log_stage(conn, run_id, ticker, stage, start, len(facts["facts"]["us-gaap"]))

        stage, start = "DQ_Check", utc_now()
        sheet = build_balance_sheet(facts).assign(ticker=ticker, cik=cik)
        log_stage(conn, run_id, ticker, stage, start, len(sheet))

        stage, start = "Load", utc_now()
        valid_rows = sheet[sheet["dq_status"] == "PASS"]
        exceptions = sheet[sheet["dq_status"] != "PASS"]
        save_for_ticker(conn, valid_rows, "Fact_Financials", ticker)
        save_for_ticker(conn, exceptions, "Fact_DQ_Audit_Log", ticker)
        log_stage(conn, run_id, ticker, stage, start, len(sheet))
        print(f"{ticker}: {len(valid_rows)} valid, {len(exceptions)} exceptions")
    except Exception as error:
        conn.rollback()
        log_stage(conn, run_id, ticker, stage, start, 0, status="Failed", error=repr(error))
        print(f"{ticker}: FAILED at {stage}: {error!r}")


def main(tickers=TICKERS):
    run_id = uuid.uuid4().hex[:8]
    print(f"Run {run_id}")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        for ticker in tickers:
            run_ticker(conn, run_id, ticker)
    print(f"Saved results to {DB_PATH}")


# Runs only when this file is executed directly, not when tests import it.
if __name__ == "__main__":
    main()
