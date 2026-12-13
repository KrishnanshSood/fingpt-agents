"""Download 10-K filings from SEC EDGAR.

SEC requires a descriptive User-Agent with contact details; set it via the
SEC_USER_AGENT environment variable, e.g. "fingpt-agents you@example.com".
"""

import os
from pathlib import Path
from time import sleep
from typing import Dict, List, Optional, Tuple

import requests

from fingpt_agents.utils.logger_utils import logger

ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
REQUEST_DELAY_S = 0.2  # well under SEC's 10 requests/second limit


def sec_headers() -> Dict[str, str]:
    user_agent = os.environ.get("SEC_USER_AGENT", "").strip()
    if "@" not in user_agent:
        raise RuntimeError(
            "SEC_USER_AGENT is not set or has no contact email. SEC EDGAR requires a "
            'User-Agent with contact info, e.g. SEC_USER_AGENT="fingpt-agents you@example.com".'
        )
    return {"User-Agent": user_agent}


def _get(url: str) -> requests.Response:
    resp = requests.get(url, headers=sec_headers(), timeout=30)
    resp.raise_for_status()
    sleep(REQUEST_DELAY_S)
    return resp


def lookup_cik(ticker: str) -> str:
    data = _get(TICKERS_URL).json()
    for entry in data.values():
        if entry["ticker"].upper() == ticker.upper():
            return f"{int(entry['cik_str']):010d}"
    raise ValueError(f"Ticker {ticker} not found in SEC company list.")


def get_10k_documents(cik: str, years_back: int = 10) -> List[Tuple[str, str]]:
    """Return (fiscal year, document URL) for recent 10-Ks, newest first.

    The fiscal year is the year of the period the filing reports on (EDGAR's
    reportDate), falling back to the filing date when reportDate is missing.
    """
    filings = _get(SUBMISSIONS_URL.format(cik=cik)).json()["filings"]["recent"]
    docs = []
    for i, form in enumerate(filings["form"]):
        if form != "10-K":
            continue
        acc_no = filings["accessionNumber"][i].replace("-", "")
        report_dates = filings.get("reportDate") or [""] * len(filings["form"])
        year = (report_dates[i] or filings["filingDate"][i])[:4]
        doc = filings["primaryDocument"][i]
        docs.append((year, f"{ARCHIVES_URL}/{int(cik)}/{acc_no}/{doc}"))
        if len(docs) >= years_back:
            break
    return docs


def download_10ks(
    ticker: str,
    years_back: int = 10,
    output_dir: str = "data/filings",
    cik: Optional[str] = None,
) -> List[str]:
    """Download a ticker's 10-K primary documents as {TICKER}_10K_{fiscal year}.<ext>."""
    ticker = ticker.upper()
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    cik = cik or lookup_cik(ticker)
    logger.info(f"[FILINGS] Fetching 10-K list for {ticker} (CIK {cik})")
    saved = []
    for year, url in get_10k_documents(cik, years_back):
        ext = Path(url).suffix.lower() or ".htm"
        path = Path(output_dir) / f"{ticker}_10K_{year}{ext}"
        if path.exists() or path.with_suffix(".pdf").exists():
            logger.info(f"[FILINGS] {path.stem} already present; skipping.")
            continue
        try:
            path.write_bytes(_get(url).content)
            saved.append(str(path))
            logger.info(f"[FILINGS] Saved {path}")
        except Exception as e:
            logger.error(f"[FILINGS] Failed to download {year} filing: {e}")
    return saved
