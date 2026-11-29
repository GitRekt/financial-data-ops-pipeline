from pathlib import Path

import requests
from bs4 import BeautifulSoup

from etl_sec_edgar.sec_ingest import HEADERS

RELEASES_DIR = Path("data/earnings_releases")
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data"


def get(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response


def latest_earnings_filing(cik):
    """Return the newest 8-K that reports results of operations (Item 2.02)."""
    recent = get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()["filings"]["recent"]
    rows = zip(recent["form"], recent["items"], recent["accessionNumber"], recent["filingDate"])
    for form, items, accession, filing_date in rows:
        if form == "8-K" and "2.02" in items.split(","):
            return {"accession": accession, "filing_date": filing_date}
    raise ValueError(f"No earnings 8-K (Item 2.02) found for CIK {cik}")


def find_exhibit_url(index_html, exhibit_type="EX-99.1"):
    """Find the document labelled EX-99.1 in the Type column of a filing index page."""
    soup = BeautifulSoup(index_html, "html.parser")
    for row in soup.find_all("tr"):
        cells = [cell.get_text(strip=True) for cell in row.find_all("td")]
        link = row.find("a", href=True)
        if link and exhibit_type in cells:
            return "https://www.sec.gov" + link["href"].replace("/ix?doc=", "")
    raise ValueError(f"No {exhibit_type} document in filing index")


def html_to_text(html):
    return BeautifulSoup(html, "html.parser").get_text("\n", strip=True)


def fetch_latest_release(ticker, cik):
    """Download the latest earnings press release, caching the text under data/."""
    filing = latest_earnings_filing(cik)
    folder = f"{ARCHIVES_URL}/{int(cik)}/{filing['accession'].replace('-', '')}"
    index_url = f"{folder}/{filing['accession']}-index.htm"
    path = RELEASES_DIR / f"{ticker}_{filing['accession']}.txt"

    if not path.exists():
        exhibit_url = find_exhibit_url(get(index_url).text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html_to_text(get(exhibit_url).text), encoding="utf-8")
    return filing | {"source_url": index_url, "path": path}
