import logging

import numpy as np
import pandas as pd
import pytest

from fingpt_agents.agents import data_agent
from fingpt_agents.agents.data_agent import DataIngestionAgent, flatten_columns
from fingpt_agents.agents.insights_agent import InsightsAgent
from fingpt_agents.agents.processing_agent import DataProcessingAgent
from fingpt_agents.agents.rag_agent import find_filings, is_10k_filing


def fake_yf_frame(ticker: str, rows: int = 5) -> pd.DataFrame:
    """Mimic yfinance>=0.2.48 output: (Price, Ticker) MultiIndex columns."""
    idx = pd.date_range("2022-01-03", periods=rows, freq="B", name="Date")
    cols = pd.MultiIndex.from_product(
        [["Close", "High", "Low", "Open", "Volume"], [ticker]], names=["Price", "Ticker"]
    )
    data = np.column_stack([np.arange(100, 100 + rows, dtype=float)] * 4 + [np.full(rows, 1e6)])
    return pd.DataFrame(data, index=idx, columns=cols)


@pytest.fixture
def fake_download(monkeypatch):
    calls = []

    def _download(ticker, **kwargs):
        calls.append((ticker, kwargs))
        return pd.DataFrame() if ticker == "EMPTY" else fake_yf_frame(ticker)

    monkeypatch.setattr(data_agent.yf, "download", _download)
    return calls


def test_flatten_columns_drops_ticker_level():
    flat = flatten_columns(fake_yf_frame("AAPL"))
    assert list(flat.columns) == ["Close", "High", "Low", "Open", "Volume"]


def test_ingestion_writes_flat_csv(tmp_path, fake_download):
    saved = DataIngestionAgent(["AAPL", "EMPTY"], save_dir=str(tmp_path)).fetch_stock_data()
    assert saved == [str(tmp_path / "AAPL.csv")]
    header = (tmp_path / "AAPL.csv").read_text().splitlines()[0]
    assert header == "Date,Close,High,Low,Open,Volume"


def test_ingestion_accepts_single_ticker_string(tmp_path, fake_download):
    agent = DataIngestionAgent("MSFT", save_dir=str(tmp_path))
    assert agent.tickers == ["MSFT"]


def test_end_to_end_ingest_process_insights(tmp_path, fake_download):
    stock, processed = tmp_path / "stock", tmp_path / "processed"
    DataIngestionAgent(["AAPL"], save_dir=str(stock)).fetch_stock_data()

    out = DataProcessingAgent(input_dir=str(stock), output_dir=str(processed)).run()
    df = out["AAPL"]
    assert "Return" in df.columns and len(df) == 4
    assert df["Return"].iloc[0] == pytest.approx(0.01)
    assert (processed / "AAPL_processed.csv").exists()

    insights = InsightsAgent(str(processed))
    insights.load_processed_data(["aapl"])
    summary = insights.generate_summary()
    assert len(summary) == 1 and summary[0].startswith("AAPL: Last Close = 104.00")


def test_processing_defaults_to_ingestion_output_dir():
    assert DataProcessingAgent.__init__.__defaults__[0] == data_agent.DEFAULT_STOCK_DIR


@pytest.mark.parametrize(
    "name,ticker,expected",
    [
        ("AAPL_10K_2023.pdf", None, True),
        ("APPLE_10K_2022.pdf", None, True),
        ("APPLE_10K_2022.pdf", "AAPL", True),
        ("AAPL_10K_2024.htm", "aapl", True),
        ("MSFT_10K_2024.htm", "AAPL", False),
        ("notes.pdf", None, False),
        ("AAPL_10K_2023.csv", None, False),
    ],
)
def test_is_10k_filing(name, ticker, expected):
    assert is_10k_filing(name, ticker) is expected


def test_find_filings_includes_apple_prefixed_file(tmp_path):
    for name in ["AAPL_10K_2023.pdf", "APPLE_10K_2022.pdf", "readme.txt"]:
        (tmp_path / name).write_text("x")
    names = sorted(p.split("\\")[-1].split("/")[-1] for p in find_filings(str(tmp_path), "AAPL"))
    assert names == ["AAPL_10K_2023.pdf", "APPLE_10K_2022.pdf"]


def test_html_extraction(tmp_path):
    from fingpt_agents.utils.rag_utils import extract_text

    f = tmp_path / "AAPL_10K_2024.htm"
    f.write_text("<html><style>x{}</style><body><p>Risk Factors</p><p>Supply chain</p></body></html>")
    assert extract_text(str(f)) == ["Risk Factors\nSupply chain"]


def test_importing_package_does_not_touch_root_logger():
    import importlib

    from fingpt_agents.utils import logger_utils

    root = logging.getLogger()
    before = list(root.handlers)
    importlib.reload(logger_utils)
    assert root.handlers == before
