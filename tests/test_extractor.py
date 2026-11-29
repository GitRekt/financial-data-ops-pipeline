import json

import pytest
from google.genai import errors as genai_errors
from pydantic import ValidationError

from genai_earnings_extractor.edgar_releases import find_exhibit_url
from genai_earnings_extractor.extractor import EarningsExtraction, extract, review_status


def extraction(**overrides):
    values = dict(fiscal_quarter="FY2027-Q1", gaap_eps=3.00, non_gaap_eps=3.10,
                  revenue_usd_millions=70000, revenue_guidance=None,
                  confidence_score=0.95, evidence="...")
    return EarningsExtraction(**(values | overrides))


def test_close_eps_is_auto_approved():
    assert review_status(extraction()) == "Auto_Approved"


def test_gaap_only_issuer_is_auto_approved():
    assert review_status(extraction(non_gaap_eps=None)) == "Auto_Approved"


def test_large_eps_gap_needs_review():
    assert review_status(extraction(non_gaap_eps=4.00)) == "Needs_Analyst_Review"


def test_low_confidence_needs_review():
    assert review_status(extraction(confidence_score=0.5)) == "Needs_Analyst_Review"


def test_missing_gaap_eps_needs_review():
    assert review_status(extraction(gaap_eps=None)) == "Needs_Analyst_Review"


def test_rejects_non_standard_quarter_label():
    with pytest.raises(ValidationError):
        extraction(fiscal_quarter="3Q26")


INDEX_HTML = """
<table>
  <tr><td>1</td><td>8-K</td><td><a href="/Archives/x/form8k.htm">form8k.htm</a></td><td>8-K</td></tr>
  <tr><td>2</td><td>Press release</td><td><a href="/Archives/x/q3fy27pr.htm">q3fy27pr.htm</a></td><td>EX-99.1</td></tr>
  <tr><td>3</td><td>CFO commentary</td><td><a href="/Archives/x/cfo.htm">cfo.htm</a></td><td>EX-99.2</td></tr>
</table>
"""


def test_finds_press_release_by_exhibit_type_not_filename():
    assert find_exhibit_url(INDEX_HTML) == "https://www.sec.gov/Archives/x/q3fy27pr.htm"


def test_missing_exhibit_raises():
    with pytest.raises(ValueError):
        find_exhibit_url(INDEX_HTML, exhibit_type="EX-99.9")


class FakeModels:
    """Stands in for client.models: the first model is overloaded, the next one answers."""

    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        if len(self.calls) == 1:
            raise genai_errors.ServerError(503, {"error": {"message": "overloaded"}})
        return type("Response", (), {"text": json.dumps(extraction().model_dump())})()


def test_falls_back_to_next_model_when_primary_is_overloaded():
    client = type("Client", (), {"models": FakeModels()})()
    result, model = extract(client, "press release text")
    assert result.gaap_eps == 3.00
    assert model == client.models.calls[1] != client.models.calls[0]
