# Financial Data Operations Pipeline

Portfolio project combining SEC EDGAR financial facts, data-quality checks,
Gemini earnings extraction, SQLite operational logs, and analyst review.
Power BI can consume local CSV snapshots; a Fabric deployment is not yet implemented.

## Setup and run

From the repository root on Windows:

```cmd
.venv\Scripts\python.exe -m pip install -r requirements.txt -e .
.venv\Scripts\python.exe src\etl_sec_edgar\sec_ingest.py
.venv\Scripts\python.exe -u -m genai_earnings_extractor.extractor
.venv\Scripts\python.exe -m streamlit run src\genai_earnings_extractor\app.py
```

The Gemini extractor needs `GEMINI_API_KEY` in a local `.env` file. Do not
commit or share the key. The SEC `User-Agent` in the ingestion script should
identify the person running it and provide a contact email.

## Live demo

- **Interactive app:** _add your Streamlit Community Cloud URL here_
- **Power BI dashboard:** _add your Publish-to-web URL here_

The hosted app reads `demo/financial_ops_demo.db`, a committed snapshot of
pipeline output from public SEC filings with reviewer names anonymized. It
does not call SEC or Gemini, so it needs no API key. Each visitor gets a
private copy of the database: their review decisions persist only for their
browser session, and **Reset demo sandbox** restores the seed data. When a
local `financial_ops.db` exists, the app uses it instead.

Refresh the demo snapshot after new pipeline runs:

```cmd
.venv\Scripts\python.exe -m genai_earnings_extractor.build_demo_db
```

To deploy on [Streamlit Community Cloud](https://share.streamlit.io), create an
app from this repository with the main file path
`src/genai_earnings_extractor/app.py` and Python 3.12.

Power BI **Publish to web** makes the report and its data visible to anyone
with the link. Before publishing, load the anonymized demo data instead of
your local review history:

```cmd
.venv\Scripts\python.exe -m genai_earnings_extractor.export_power_bi --db demo\financial_ops_demo.db
```

Then in Power BI Desktop, select **Refresh**, then **Publish** to a workspace.
In the Power BI service, choose **File > Embed report > Publish to web (public)**.
Afterwards, run the exporter without `--db` to restore your local snapshot.

## Power BI snapshots

After running the pipelines and opening the Streamlit app at least once:

```cmd
.venv\Scripts\python.exe -m genai_earnings_extractor.export_power_bi
```

This overwrites five CSV files under `data\power_bi\`, which is ignored by Git.
Import the files using **Get data > Text/CSV** in Power BI Desktop. To reflect
new pipeline runs or analyst decisions, run the export again and select
**Refresh** in Power BI Desktop. The CSVs are snapshots, not a live connection;
Power BI does not write decisions back to SQLite.

- `financials.csv`: balance-sheet rows passing the current check.
- `dq_exceptions.csv`: balance-sheet rows flagged by the check.
- `pipeline_logs.csv`: recorded stage outcomes and durations.
- `earnings_review.csv`: original model recommendation and latest analyst decision.
- `analyst_reviews.csv`: full analyst decision history.

Suggested DAX measures, using the imported table names:

```dax
On-time completed stages % =
DIVIDE(
    CALCULATE(COUNTROWS(pipeline_logs), pipeline_logs[status] = "Success"),
    CALCULATE(
        COUNTROWS(pipeline_logs),
        pipeline_logs[status] IN {"Success", "SLA_Breach"}
    )
)

Failed stages =
CALCULATE(COUNTROWS(pipeline_logs), pipeline_logs[status] = "Failed")

Balance-sheet exception rate =
DIVIDE(
    COUNTROWS(dq_exceptions),
    COUNTROWS(financials) + COUNTROWS(dq_exceptions)
)

Earnings requiring review =
CALCULATE(
    COUNTROWS(earnings_review),
    earnings_review[current_status] = "Needs_Analyst_Review"
)
```

Format the first and third measures as percentages. The on-time measure
excludes failed stages; show failures alongside it. Financials and exceptions
are the currently stored rows, while pipeline logs include historical runs.
Failed or missing issuers do not contribute balance-sheet rows to the rate.

## Limitations

The balance equation may flag valid issuer-specific accounting presentations.
The model's confidence and `Auto_Approved` label are not proof that an
extraction is correct; verify figures and evidence against the source filing.
The Streamlit app has no authentication. Locally, its analyst reviews are
stored separately in SQLite, and the CSV snapshots may contain reviewer
names and notes. Treat the local database and exports as private data.
