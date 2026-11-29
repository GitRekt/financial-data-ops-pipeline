# Financial Data Operations Pipeline

[Live interactive demo](https://financial-data-ops.streamlit.app/) | SEC EDGAR | Python | SQLite | Gemini | Streamlit | Power BI

[![Product demo: ops dashboard, data-quality gates, analyst review and sandbox reset](docs/assets/streamlit_demo.gif)](https://financial-data-ops.streamlit.app/)

[Watch the full-speed 1080p demo (MP4)](docs/assets/streamlit_demo.mp4)

A financial-data pipeline that ingests SEC filings, checks balance-sheet
quality, extracts earnings figures with Gemini, and supports analyst review.
The dashboard shows review status and historical pipeline outcomes.

## Try the demo

The hosted app uses a saved snapshot, not live SEC or Gemini calls. Filter by
ticker, explore pipeline and quality checks, and try the analyst review form.
Go bonkers and explore every feature! Your browser session has its own sandbox,
and **Reset demo sandbox** restores the snapshot.

## How it works

[![Pipeline flow: SEC ingestion, DQ gate, Gemini extraction, SQLite, analyst review and Power BI](docs/assets/pipeline_flow.gif)](docs/assets/pipeline_flow.mp4)

One AAPL run through every stage, with real figures from the demo database.
[Watch in 1080p (MP4)](docs/assets/pipeline_flow.mp4)

## Run locally

From the repository root on Windows:

```cmd
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -e .
.venv\Scripts\python.exe -m streamlit run src\genai_earnings_extractor\app.py
.venv\Scripts\python.exe -m pytest -q
```

Without a local database, the app uses the demo snapshot. To run the pipeline
against SEC data and Gemini, set `GEMINI_API_KEY` in a local `.env`, configure
an SEC `User-Agent` with your contact details, then run:

```cmd
.venv\Scripts\python.exe src\etl_sec_edgar\sec_ingest.py
.venv\Scripts\python.exe -m genai_earnings_extractor.extractor
```

Local analyst decisions are stored in SQLite. To refresh the shareable demo,
run `.venv\Scripts\python.exe -m genai_earnings_extractor.build_demo_db`;
review the resulting database for sensitive notes and logs before publishing.

## Power BI

[![Power BI demo: ticker slicer, cross-highlighting failed stages, SLA and review KPIs](docs/assets/powerbi_demo.gif)](docs/assets/powerbi_demo.mp4)

The Desktop project is in `reports/financial_ops.pbip`. Export CSV snapshots
with `.venv\Scripts\python.exe -m genai_earnings_extractor.export_power_bi`,
update the CSV paths in Power BI to match your machine, and refresh. Power BI
does not write reviews back to SQLite; Fabric deployment is not implemented.

## Limitations

- Balance-sheet exceptions can reflect missing tags or issuer-specific reporting.
- Model confidence and `Auto_Approved` do not guarantee correctness; check the SEC source.
- On-time completed stages excludes failed runs; failures are shown separately.
- The public demo has no authentication and is not for confidential data.
