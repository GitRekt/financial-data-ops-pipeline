import shutil
from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = PROJECT_ROOT / "src" / "genai_earnings_extractor" / "app.py"
DEMO_DB_PATH = PROJECT_ROOT / "demo" / "financial_ops_demo.db"


def test_dashboard_updates_kpis_for_selected_ticker(tmp_path, monkeypatch):
    db_path = tmp_path / "demo.db"
    shutil.copyfile(DEMO_DB_PATH, db_path)
    monkeypatch.setenv("FINANCIAL_OPS_DB", str(db_path))

    app = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
    assert not app.exception

    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Companies"] == "9"
    assert metrics["Earnings extractions"] == "9"
    assert metrics["Requiring analyst review"] == "1"
    assert metrics["On-time completed stages"] == "100%"
    assert metrics["Failed stage runs"] == "4"

    app.multiselect(key="ticker_filter").set_value(["CSCO"]).run()
    assert not app.exception

    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Companies"] == "1"
    assert metrics["Earnings extractions"] == "1"
    assert metrics["Requiring analyst review"] == "1"
    assert metrics["On-time completed stages"] == "100%"
    assert metrics["Failed stage runs"] == "1"


def test_saved_decision_stays_visible_in_review_queue(tmp_path, monkeypatch):
    db_path = tmp_path / "demo.db"
    shutil.copyfile(DEMO_DB_PATH, db_path)
    monkeypatch.setenv("FINANCIAL_OPS_DB", str(db_path))

    app = AppTest.from_file(str(APP_PATH), default_timeout=10).run()
    app.multiselect(key="ticker_filter").set_value(["CSCO"]).run()
    app.text_input[0].input("Analyst").run()
    app.text_area[0].input("Verified against the 8-K exhibit.").run()
    app.button[-1].click().run()
    assert not app.exception

    assert "Approved" in app.multiselect(key="review_status_filter").value
    assert not any("No extractions match" in info.value for info in app.info)
