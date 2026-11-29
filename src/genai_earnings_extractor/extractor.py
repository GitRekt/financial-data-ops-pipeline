import os
import sqlite3
import time
import uuid
from contextlib import closing

import pandas as pd
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from etl_sec_edgar.sec_ingest import DB_PATH, TICKERS, get_cik, log_stage, utc_now
from genai_earnings_extractor.edgar_releases import fetch_latest_release

TABLE = "Fact_Earnings_Extractions"
EPS_GAP_LIMIT = 0.25
MIN_CONFIDENCE = 0.7
# Headline EPS and revenue sit near the top of a release; the rest is mostly tables.
MAX_INPUT_CHARS = 20_000
TIMEOUT_MS = 60_000
RETRYABLE_STATUS = [429, 500, 503, 504]
# The Gemini free tier allows 5 requests per minute per model; stay just under it.
SECONDS_BETWEEN_CALLS = 13

PROMPT = """You extract figures from a company earnings press release.
Use only numbers stated in the text. If a value is not stated, return null; never guess.
Revenue is total revenue for the quarter (for banks, total net revenue), in millions of USD.
Use the company's own fiscal calendar for the quarter label.
In evidence, copy the exact sentence(s) the EPS and revenue values came from.

Press release:
"""


class EarningsExtraction(BaseModel):
    fiscal_quarter: str = Field(
        pattern=r"^FY\d{4}-Q[1-4]$",
        description="Company's own fiscal year and quarter as FYyyyy-Qn, e.g. FY2027-Q1",
    )
    gaap_eps: float | None = Field(description="Diluted GAAP EPS for the quarter, in USD")
    non_gaap_eps: float | None = Field(description="Diluted non-GAAP / adjusted EPS, in USD")
    revenue_usd_millions: float | None
    revenue_guidance: str | None = Field(description="Next-period revenue outlook, quoted")
    confidence_score: float = Field(ge=0, le=1, description="Confidence the values are correct")
    evidence: str


def review_status(extraction):
    """Decide whether an analyst must check this extraction before it is trusted."""
    gaap, non_gaap = extraction.gaap_eps, extraction.non_gaap_eps
    if extraction.confidence_score < MIN_CONFIDENCE or gaap is None:
        return "Needs_Analyst_Review"
    # Many issuers (e.g. Apple) report GAAP EPS only, so there is nothing to compare.
    if non_gaap is None:
        return "Auto_Approved"
    if gaap == 0 or abs(non_gaap - gaap) / abs(gaap) > EPS_GAP_LIMIT:
        return "Needs_Analyst_Review"
    return "Auto_Approved"


def model_names():
    """Primary model first, then a lighter fallback for when the primary is overloaded."""
    # Read at call time so a GEMINI_MODEL value loaded from .env is picked up.
    return [os.getenv("GEMINI_MODEL", "gemini-3.6-flash"), "gemini-3.5-flash-lite"]


def extract(client, text):
    """Ask Gemini for JSON matching EarningsExtraction, then validate it with Pydantic.

    Returns the extraction and the model that produced it.
    """
    for model in model_names():
        try:
            response = client.models.generate_content(
                model=model,
                contents=PROMPT + text[:MAX_INPUT_CHARS],
                config={
                    "response_mime_type": "application/json",
                    "response_json_schema": EarningsExtraction.model_json_schema(),
                    # Copying figures out of text needs little reasoning, and thinking is slow.
                    "thinking_config": {"thinking_level": "LOW"},
                },
            )
            return EarningsExtraction.model_validate_json(response.text), model
        except genai_errors.ClientError as error:
            # Other 4xx errors mean our request is wrong (bad key, bad model), so another
            # model won't help. 429 is a per-model rate limit, so the next model may work.
            if error.code != 429:
                raise
            print(f"  {model} rate-limited (429), trying next model")
            last_error = error
        except Exception as error:
            print(f"  {model} failed ({type(error).__name__}), trying next model")
            last_error = error
    raise last_error


def already_extracted(conn, accession):
    """Skip filings we have already paid an LLM call for."""
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (TABLE,)
    ).fetchone()
    return bool(table_exists) and conn.execute(
        f"SELECT 1 FROM {TABLE} WHERE accession = ?", (accession,)
    ).fetchone() is not None


def process_ticker(conn, client, run_id, ticker):
    """Fetch and extract one ticker. Returns True if an LLM call was made."""
    stage, start = "Release_Fetch", utc_now()
    try:
        release = fetch_latest_release(ticker, get_cik(ticker))
        log_stage(conn, run_id, ticker, stage, start, 1)
        if already_extracted(conn, release["accession"]):
            print(f"{ticker}: {release['accession']} already extracted, skipped")
            return False

        stage, start = "GenAI_Extraction", utc_now()
        extraction, model = extract(client, release["path"].read_text(encoding="utf-8"))
        status = review_status(extraction)
        row = {
            "ticker": ticker,
            "accession": release["accession"],
            "filing_date": release["filing_date"],
            "source_url": release["source_url"],
            **extraction.model_dump(),
            "review_status": status,
            "model": model,
            "run_id": run_id,
        }
        pd.DataFrame([row]).to_sql(TABLE, conn, if_exists="append", index=False)
        log_stage(conn, run_id, ticker, stage, start, 1)
        print(f"{ticker} {extraction.fiscal_quarter}: GAAP EPS {extraction.gaap_eps}, "
              f"non-GAAP {extraction.non_gaap_eps}, revenue ${extraction.revenue_usd_millions}M "
              f"-> {status}")
    except Exception as error:
        conn.rollback()
        log_stage(conn, run_id, ticker, stage, start, 0, status="Failed", error=repr(error))
        print(f"{ticker}: FAILED at {stage}: {str(error)[:150]}")
    return stage == "GenAI_Extraction"


def main(tickers=TICKERS):
    load_dotenv()
    # Without a timeout a stalled request blocks the run forever; retries absorb
    # temporary rate limits (429) and "model overloaded" (503) responses.
    client = genai.Client(http_options=types.HttpOptions(
        timeout=TIMEOUT_MS,
        retry_options=types.HttpRetryOptions(
            attempts=2, initial_delay=2, max_delay=10, http_status_codes=RETRYABLE_STATUS
        ),
    ))
    run_id = uuid.uuid4().hex[:8]
    print(f"Run {run_id}")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        for i, ticker in enumerate(tickers):
            called_llm = process_ticker(conn, client, run_id, ticker)
            if called_llm and i < len(tickers) - 1:
                time.sleep(SECONDS_BETWEEN_CALLS)
    print(f"Saved results to {DB_PATH}")


if __name__ == "__main__":
    main()
