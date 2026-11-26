from pathlib import Path
from typing import Iterable, List, Optional

import pandas as pd

from fingpt_agents.agents.processing_agent import DEFAULT_PROCESSED_DIR
from fingpt_agents.utils.logger_utils import logger


class InsightsAgent:
    def __init__(self, processed_data_path: str = DEFAULT_PROCESSED_DIR):
        self.processed_data_path = Path(processed_data_path)
        self.dataframes = {}
        logger.info("[INIT] InsightsAgent initialized.")

    def load_processed_data(self, tickers: Optional[Iterable[str]] = None):
        wanted = {t.upper() for t in tickers} if tickers else None
        for file in sorted(self.processed_data_path.glob("*_processed.csv")):
            ticker = file.stem[: -len("_processed")]
            if wanted is not None and ticker.upper() not in wanted:
                continue
            df = pd.read_csv(file, parse_dates=True, index_col=0)
            if "Return" not in df.columns or "Close" not in df.columns:
                logger.warning(f"[LOAD] {file.name} lacks Close/Return columns; skipping.")
                continue
            self.dataframes[ticker] = df
            logger.info(f"[LOAD] Loaded {ticker} with {len(df)} rows.")

    def generate_summary(self) -> List[str]:
        summaries = []
        for ticker, df in self.dataframes.items():
            avg_return = df["Return"].mean() * 100
            volatility = df["Return"].std() * 100
            last_close = df["Close"].iloc[-1]
            summaries.append(
                f"{ticker}: Last Close = {last_close:.2f}, "
                f"Avg Daily Return = {avg_return:.2f}%, Volatility = {volatility:.2f}%"
            )
        return summaries
