import pandas as pd
import requests

HEADERS = {"User-Agent": "Harshit harshitanand.dev@gmail.com"}
TOLERANCE_USD = 1_000_000
BALANCE_TAGS = ["Assets", "Liabilities", "StockholdersEquity"]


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


def main(ticker="AAPL"):
    cik = get_cik(ticker)
    facts = get_company_facts(cik)
    sheet = build_balance_sheet(facts)

    valid_rows = sheet[sheet["dq_status"] == "PASS"]
    exceptions = sheet[sheet["dq_status"] != "PASS"]

    print(f"{facts['entityName']} ({ticker})")
    print(f"Valid rows: {len(valid_rows)}")
    print("\nException table:")
    print(exceptions)
    return valid_rows, exceptions


# Runs only when this file is executed directly, not when tests import it.
if __name__ == "__main__":
    main()
