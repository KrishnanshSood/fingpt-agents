"""Download the inputs for the eval: the latest 10-K and XBRL companyfacts per company.

Reads the User-Agent from the SEC_USER_AGENT environment variable (must include a
contact email). Run from the repo root:

    python eval/fetch_sec_data.py

Writes data/filings/<TICKER>_10K_<FY>.htm and data/sec/companyfacts/<TICKER>.json.
"""

import json
import sys
from pathlib import Path

from fingpt_agents.filings import _get, download_10ks, lookup_cik
from fingpt_agents.utils.logger_utils import setup_logging

TICKERS = ["AAPL", "MSFT", "NVDA"]
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
FACTS_DIR = Path("data/sec/companyfacts")


def main() -> int:
    setup_logging()
    FACTS_DIR.mkdir(parents=True, exist_ok=True)
    for ticker in TICKERS:
        cik = lookup_cik(ticker)
        download_10ks(ticker, years_back=1, output_dir="data/filings", cik=cik)
        facts = _get(COMPANYFACTS_URL.format(cik=cik)).json()
        (FACTS_DIR / f"{ticker}.json").write_text(json.dumps(facts), encoding="utf-8")
        print(f"{ticker}: CIK {cik}, companyfacts saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
