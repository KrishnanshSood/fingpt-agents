import os
from pathlib import Path
from typing import Dict, Iterable, Optional

import pandas as pd

from fingpt_agents.agents.data_agent import DEFAULT_STOCK_DIR
from fingpt_agents.utils.logger_utils import logger

DEFAULT_PROCESSED_DIR = "data/processed_data"


class DataProcessingAgent:
    """Reads the CSVs written by DataIngestionAgent and adds daily returns."""

    def __init__(self, input_dir: str = DEFAULT_STOCK_DIR, output_dir: str = DEFAULT_PROCESSED_DIR):
        self.input_dir = input_dir
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)
        logger.info("[INIT] DataProcessingAgent initialized.")

    def load_data(self, tickers: Optional[Iterable[str]] = None) -> Dict[str, pd.DataFrame]:
        if tickers:
            csv_files = [Path(self.input_dir) / f"{t}.csv" for t in tickers]
            csv_files = [f for f in csv_files if f.exists()]
        else:
            csv_files = sorted(Path(self.input_dir).glob("*.csv"))
        if not csv_files:
            logger.warning(f"[WARN] No CSV files found in {self.input_dir}")
            return {}

        dataframes = {}
        for file in csv_files:
            df = pd.read_csv(file, index_col=0, parse_dates=True)
            dataframes[file.stem] = df
            logger.info(f"[LOAD] Loaded {file.name} with {len(df)} rows.")
        return dataframes

    def clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        if "Close" not in df.columns:
            raise ValueError(f"Expected a 'Close' column, got {list(df.columns)}")
        df_clean = df.apply(pd.to_numeric, errors="coerce").ffill().bfill()
        df_clean["Return"] = df_clean["Close"].pct_change()
        df_clean = df_clean.dropna()
        logger.info(f"[CLEAN] Rows after feature engineering: {len(df_clean)}")
        return df_clean

    def save_processed(self, dataframes: Dict[str, pd.DataFrame]):
        for name, df in dataframes.items():
            file_path = Path(self.output_dir) / f"{name}_processed.csv"
            df.to_csv(file_path)
            logger.info(f"[SAVE] Saved processed data to {file_path}")

    def run(self, tickers: Optional[Iterable[str]] = None) -> Dict[str, pd.DataFrame]:
        logger.info("[RUN] Starting data processing pipeline.")
        dataframes = self.load_data(tickers)
        if not dataframes:
            logger.error("[ERROR] No data to process.")
            return {}
        processed = {name: self.clean_data(df) for name, df in dataframes.items()}
        self.save_processed(processed)
        logger.info("[DONE] Data processing complete.")
        return processed
