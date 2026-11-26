import os
from typing import List, Optional

import pandas as pd
import yfinance as yf

from fingpt_agents.utils.logger_utils import logger

DEFAULT_TICKERS = [
    "AAPL", "GOOGL", "MSFT", "AMZN", "TSLA",
    "NVDA", "META", "NFLX", "INTC", "CSCO",
]
DEFAULT_STOCK_DIR = "data/stock_data"


def flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse yfinance's (Price, Ticker) MultiIndex columns to plain names."""
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = df.columns.get_level_values(0)
    df.columns.name = None
    df.index.name = "Date"
    return df


class DataIngestionAgent:
    def __init__(
        self,
        tickers: Optional[List[str]] = None,
        start_date: str = "2022-01-01",
        end_date: str = "2022-12-31",
        save_dir: str = DEFAULT_STOCK_DIR,
    ):
        if isinstance(tickers, str):
            tickers = [tickers]
        self.tickers = tickers or DEFAULT_TICKERS
        self.start_date = start_date
        self.end_date = end_date
        self.save_dir = save_dir
        os.makedirs(self.save_dir, exist_ok=True)
        logger.info(f"[INIT] DataIngestionAgent initialized with {len(self.tickers)} tickers.")

    def fetch_stock_data(self) -> List[str]:
        """Download prices for each ticker and save flat CSVs. Returns saved paths."""
        logger.info(f"[FETCH] Downloading stock data from {self.start_date} to {self.end_date}...")
        saved = []
        for ticker in self.tickers:
            try:
                data = yf.download(
                    ticker, start=self.start_date, end=self.end_date,
                    progress=False, auto_adjust=True,
                )
                if data is None or data.empty:
                    logger.warning(f"[WARN] No data found for {ticker}. Skipping.")
                    continue
                data = flatten_columns(data)
                filepath = os.path.join(self.save_dir, f"{ticker}.csv")
                data.to_csv(filepath)
                saved.append(filepath)
                logger.info(f"[SAVE] {ticker} data saved to {filepath}")
            except Exception as e:
                logger.error(f"[ERROR] Failed to download {ticker}: {e}")
        return saved
