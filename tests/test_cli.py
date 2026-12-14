import sys
import types

import pytest

from fingpt_agents import cli, filings
from fingpt_agents.agents import data_agent
from tests.test_data_flow import fake_yf_frame


def test_parser_has_expected_commands():
    parser = cli.build_parser()
    assert parser.parse_args(["ingest", "--ticker", "AAPL"]).func is cli.cmd_ingest
    assert parser.parse_args(["ask", "What?"]).func is cli.cmd_ask
    assert parser.parse_args(["market"]).func is cli.cmd_market
    assert parser.parse_args(["eval", "--prompt", "strict"]).func is cli.cmd_eval
    with pytest.raises(SystemExit):
        parser.parse_args(["ingest"])  # --ticker is required


def test_ingest_runs_market_pipeline_and_filings(tmp_path, monkeypatch):
    monkeypatch.setattr(data_agent.yf, "download", lambda t, **k: fake_yf_frame(t))
    downloaded = []
    monkeypatch.setattr(
        filings, "download_10ks",
        lambda ticker, years_back, output_dir: downloaded.append((ticker, years_back, output_dir)),
    )
    rc = cli.main([
        "ingest", "--ticker", "aapl", "--years", "2",
        "--stock-dir", str(tmp_path / "s"), "--processed-dir", str(tmp_path / "p"),
        "--filings-dir", str(tmp_path / "f"),
    ])
    assert rc == 0
    assert (tmp_path / "s" / "AAPL.csv").exists()
    assert (tmp_path / "p" / "AAPL_processed.csv").exists()
    assert downloaded == [("AAPL", 2, str(tmp_path / "f"))]


def test_market_prints_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(data_agent.yf, "download", lambda t, **k: fake_yf_frame(t))
    cli.main(["ingest", "--ticker", "AAPL", "--skip-filings",
              "--stock-dir", str(tmp_path / "s"), "--processed-dir", str(tmp_path / "p")])
    capsys.readouterr()
    assert cli.main(["market", "--ticker", "AAPL", "--processed-dir", str(tmp_path / "p")]) == 0
    assert "AAPL: Last Close" in capsys.readouterr().out


def test_market_without_data_fails(tmp_path):
    assert cli.main(["market", "--processed-dir", str(tmp_path)]) == 1


def test_ask_wires_rag_agent(monkeypatch, capsys):
    seen = {}

    class FakeRAG:
        def __init__(self, filings_dir, ticker, model, year, embed_model, k):
            seen.update(filings_dir=filings_dir, ticker=ticker, model=model, year=year, k=k)

        def query(self, q):
            return f"answer to {q}"

    monkeypatch.setitem(sys.modules, "fingpt_agents.agents.rag_agent",
                        types.SimpleNamespace(RAGAgent=FakeRAG))
    assert cli.main(["ask", "Top risks?", "--ticker", "AAPL", "--model", "m"]) == 0
    assert capsys.readouterr().out.strip() == "answer to Top risks?"
    assert seen == {"filings_dir": "data/filings", "ticker": "AAPL", "model": "m", "year": None, "k": 5}


def test_ask_with_no_filings_reports_error(tmp_path):
    pytest.importorskip("langchain_ollama")
    assert cli.main(["ask", "q", "--filings-dir", str(tmp_path)]) == 1


def test_sec_user_agent_from_env(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(RuntimeError):
        filings.sec_headers()
    monkeypatch.setenv("SEC_USER_AGENT", "no-contact-info")
    with pytest.raises(RuntimeError):
        filings.sec_headers()
    monkeypatch.setenv("SEC_USER_AGENT", "tester test@example.com")
    assert filings.sec_headers() == {"User-Agent": "tester test@example.com"}


def test_download_10ks_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "tester test@example.com")
    monkeypatch.setattr(filings, "REQUEST_DELAY_S", 0)
    submissions = {"filings": {"recent": {
        "form": ["8-K", "10-K", "10-K"],
        "accessionNumber": ["0-0-0", "0000320193-24-000123", "0000320193-23-000106"],
        "filingDate": ["2024-01-01", "2025-02-01", "2023-11-03"],
        "reportDate": ["", "2024-09-28", "2023-09-30"],
        "primaryDocument": ["x.htm", "aapl-20240928.htm", "aapl-20230930.htm"],
    }}}
    requested = []

    class Resp:
        def __init__(self, url):
            self.url, self.content = url, b"<html>10-K</html>"

        def raise_for_status(self):
            pass

        def json(self):
            if "company_tickers" in self.url:
                return {"0": {"ticker": "AAPL", "cik_str": 320193}}
            return submissions

    def fake_get(url, headers, timeout):
        assert headers["User-Agent"] == "tester test@example.com"
        requested.append(url)
        return Resp(url)

    monkeypatch.setattr(filings.requests, "get", fake_get)
    saved = filings.download_10ks("aapl", years_back=1, output_dir=str(tmp_path))
    assert [p.replace("\\", "/").split("/")[-1] for p in saved] == ["AAPL_10K_2024.htm"]
    assert requested[-1].endswith("/320193/000032019324000123/aapl-20240928.htm")
