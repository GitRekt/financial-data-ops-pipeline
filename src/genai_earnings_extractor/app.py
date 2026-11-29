import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Hosted runs (e.g. Streamlit Community Cloud) execute this file directly without installing the package.
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from genai_earnings_extractor.review_store import (  # noqa: E402
    DECISIONS,
    EXTRACTION_COLUMNS,
    ensure_review_table,
    get_extractions,
    save_review,
)

LOCAL_DB_PATH = PROJECT_ROOT / "financial_ops.db"
DEMO_DB_PATH = PROJECT_ROOT / "demo" / "financial_ops_demo.db"


def create_sandbox() -> str:
    fd, path = tempfile.mkstemp(prefix="financial_ops_sandbox_", suffix=".db")
    os.close(fd)
    shutil.copyfile(DEMO_DB_PATH, path)
    return path


def resolve_db_path() -> tuple[Path, bool]:
    """Use the local pipeline database, or give each demo visitor a private copy of the seed data."""
    if os.getenv("FINANCIAL_OPS_DB"):
        return Path(os.environ["FINANCIAL_OPS_DB"]), False
    if LOCAL_DB_PATH.exists() or not DEMO_DB_PATH.exists():
        return LOCAL_DB_PATH, False
    if "sandbox_db" not in st.session_state:
        st.session_state.sandbox_db = create_sandbox()
    return Path(st.session_state.sandbox_db), True


st.set_page_config(page_title="Financial Data Ops Pipeline", page_icon="📊", layout="wide")
st.title("Financial Data Ops Pipeline")
st.caption(
    "SEC EDGAR ingestion → data-quality checks → Gemini earnings extraction → human analyst review."
)

DB_PATH, demo_mode = resolve_db_path()

if not DB_PATH.exists():
    st.error(f"Database not found: {DB_PATH}. Run the SEC and earnings extraction pipelines first.")
    st.stop()

if demo_mode:
    st.info(
        "**Live demo sandbox.** Data is a snapshot of public SEC filings processed by the pipeline. "
        "Decisions you save are private to your browser session and reset when it ends."
    )

with closing(sqlite3.connect(DB_PATH)) as conn:
    ensure_review_table(conn)
    records = get_extractions(conn)
    logs = pd.read_sql_query("SELECT * FROM Fact_Pipeline_Logs", conn)
    dq_exceptions = pd.read_sql_query("SELECT * FROM Fact_DQ_Audit_Log", conn)

if not records:
    st.info("No earnings extractions found. Run the EDGAR + Gemini extractor first.")
    st.stop()

df = pd.DataFrame(records, columns=EXTRACTION_COLUMNS)

with st.sidebar:
    st.header("Filter")
    all_tickers = sorted(set(df["ticker"].dropna()) | set(logs["ticker"].dropna()))
    selected_tickers = st.multiselect(
        "Ticker", all_tickers, default=all_tickers, key="ticker_filter"
    )
    # Fixed options keep the filter stable when a saved decision changes a filing's status.
    statuses = sorted(DECISIONS | {"Auto_Approved"} | set(df["current_status"].dropna()))
    selected_statuses = st.multiselect(
        "Current review status", statuses, default=statuses, key="review_status_filter"
    )
    if demo_mode and st.button("Reset demo sandbox"):
        Path(st.session_state.pop("sandbox_db")).unlink(missing_ok=True)
        st.rerun()

dashboard_tab, review_tab, ops_tab, dq_tab = st.tabs(
    ["Dashboard", "Analyst review", "Pipeline ops", "Data quality"]
)

with dashboard_tab:
    dashboard_logs = logs[logs["ticker"].isin(selected_tickers)]
    dashboard_extractions = df[df["ticker"].isin(selected_tickers)]
    counts = dashboard_logs["status"].value_counts()
    succeeded = int(counts.get("Success", 0))
    breached = int(counts.get("SLA_Breach", 0))
    failed = int(counts.get("Failed", 0))
    on_time_denominator = succeeded + breached
    companies = set(dashboard_logs["ticker"].dropna()) | set(
        dashboard_extractions["ticker"].dropna()
    )
    reviews_needed = dashboard_extractions[
        dashboard_extractions["current_status"] == "Needs_Analyst_Review"
    ]

    with st.container(horizontal=True):
        st.metric("Companies", len(companies), border=True)
        st.metric("Earnings extractions", len(dashboard_extractions), border=True)
        st.metric("Requiring analyst review", len(reviews_needed), border=True)
        st.metric(
            "On-time completed stages",
            f"{succeeded / on_time_denominator:.0%}" if on_time_denominator else "n/a",
            help="Success / (Success + SLA_Breach). Failed stages are shown separately.",
            border=True,
        )
        st.metric("Failed stage runs", failed, border=True)

    chart_col, review_col = st.columns(2)
    with chart_col:
        st.subheader("Stage outcomes by ticker")
        if not dashboard_logs.empty:
            outcomes = dashboard_logs.groupby(["ticker", "status"]).size().unstack(fill_value=0)
            st.bar_chart(
                outcomes,
                stack=True,
                alt="Pipeline stage outcomes by ticker, separated into success, SLA breach, and failure",
            )
        else:
            st.info("No pipeline runs match the selected ticker filter.")

    with review_col:
        st.subheader("Earnings requiring review")
        if not reviews_needed.empty:
            st.dataframe(
                reviews_needed[
                    ["ticker", "fiscal_quarter", "model_status", "current_status"]
                ],
                width="stretch",
                hide_index=True,
                alt="Earnings extractions awaiting analyst review",
            )
        else:
            st.info("No earnings extractions currently require analyst review.")

with ops_tab:
    ops = logs[logs["ticker"].isin(selected_tickers)]
    counts = ops["status"].value_counts()
    succeeded = int(counts.get("Success", 0))
    breached = int(counts.get("SLA_Breach", 0))
    failed = int(counts.get("Failed", 0))
    ops_cols = st.columns(3)
    ops_cols[0].metric("Logged stage runs", len(ops))
    ops_cols[1].metric(
        "On-time completed stages",
        f"{succeeded / (succeeded + breached):.0%}" if succeeded + breached else "n/a",
        help="Success / (Success + SLA_Breach). Failed stages are shown separately.",
    )
    ops_cols[2].metric("Failed stage runs", failed)
    st.subheader("Stage outcomes")
    if not ops.empty:
        st.bar_chart(ops.groupby(["stage", "status"]).size().unstack(fill_value=0))
    st.subheader("Failures")
    st.caption(
        "Every attempt is logged for auditability. Gemini 503/429 failures succeeded on retry; "
        "AMZN's DQ check fails because its SEC facts lack a `Liabilities` tag."
    )
    st.dataframe(
        ops.loc[ops["status"] == "Failed", ["ticker", "stage", "start_time", "error"]],
        width="stretch",
        hide_index=True,
    )

with dq_tab:
    dq = dq_exceptions[dq_exceptions["ticker"].isin(selected_tickers)]
    st.metric("Balance-sheet exceptions", len(dq))
    st.caption(
        "Rows where Assets ≠ Liabilities + Equity (±$1M) or a required tag is missing. "
        "An exception flags data for review; issuer presentation (e.g. noncontrolling interests) "
        "can also cause it."
    )
    if not dq.empty:
        st.bar_chart(dq.groupby(["ticker", "dq_status"]).size().unstack(fill_value=0))
    st.dataframe(dq, width="stretch", hide_index=True)

with review_tab:
    filtered = df[
        df["ticker"].isin(selected_tickers) & df["current_status"].isin(selected_statuses)
    ].copy()

    needs_review = int((df["current_status"] == "Needs_Analyst_Review").sum())
    reviewed = int(df["analyst_decision"].notna().sum())
    metric_cols = st.columns(3)
    metric_cols[0].metric("Extractions", len(df))
    metric_cols[1].metric("Needs analyst review", needs_review)
    metric_cols[2].metric("Reviewed", reviewed)

    st.subheader("Extraction queue")
    st.dataframe(
        filtered[
            [
                "ticker",
                "fiscal_quarter",
                "gaap_eps",
                "non_gaap_eps",
                "revenue_usd_millions",
                "model_status",
                "analyst_decision",
                "current_status",
            ]
        ],
        width="stretch",
        hide_index=True,
    )

    if filtered.empty:
        st.info("No extractions match the selected filters.")
        st.stop()

    labels = {
        row["accession"]: (
            f"{row['ticker']} | {row['fiscal_quarter']} | "
            f"{row['filing_date']} | {row['current_status']}"
        )
        for _, row in filtered.iterrows()
    }
    selected_accession = st.selectbox(
        "Select a filing to review",
        list(labels),
        format_func=lambda accession: labels[accession],
    )
    selected = filtered.loc[filtered["accession"] == selected_accession].iloc[0]

    st.subheader(f"{selected['ticker']} — {selected['fiscal_quarter']}")
    details = st.columns(4)
    details[0].metric(
        "GAAP EPS", selected["gaap_eps"] if pd.notna(selected["gaap_eps"]) else "Not reported"
    )
    details[1].metric(
        "Non-GAAP EPS",
        selected["non_gaap_eps"] if pd.notna(selected["non_gaap_eps"]) else "Not reported",
    )
    details[2].metric(
        "Revenue (USD millions)",
        f"{selected['revenue_usd_millions']:,.0f}"
        if pd.notna(selected["revenue_usd_millions"])
        else "Not reported",
    )
    details[3].metric("Model confidence", f"{selected['confidence_score']:.0%}")

    st.write(f"**Model recommendation:** `{selected['model_status']}`")
    with st.expander("Evidence quoted by Gemini", expanded=True):
        st.text(selected["evidence"] or "No evidence was returned.")
    st.link_button("Open source SEC filing", selected["source_url"])

    if pd.notna(selected["analyst_decision"]):
        st.info(
            f"Latest analyst decision: **{selected['analyst_decision']}** "
            f"by {selected['reviewer']} at {selected['reviewed_at']}. "
            f"{selected['analyst_notes']}"
        )

    st.subheader("Record analyst decision")
    with st.form("analyst_review"):
        reviewer = st.text_input("Reviewer name")
        decision = st.selectbox(
            "Decision",
            sorted(DECISIONS),
            index=sorted(DECISIONS).index("Approved"),
            help="This decision is saved separately; Gemini's original recommendation is preserved.",
        )
        notes = st.text_area("Notes / reason for override")
        submitted = st.form_submit_button("Save decision")

    if submitted:
        if decision != selected["model_status"] and not notes.strip():
            st.error("Add a short reason when your decision differs from the model recommendation.")
        else:
            try:
                with closing(sqlite3.connect(DB_PATH)) as conn:
                    ensure_review_table(conn)
                    save_review(
                        conn,
                        selected["accession"],
                        selected["ticker"],
                        reviewer,
                        decision,
                        notes,
                    )
                st.success("Decision saved to Fact_Analyst_Reviews.")
                st.rerun()
            except ValueError as error:
                st.error(str(error))