"""Command-line interface: `fingpt ingest | ask | market`."""

import argparse
import sys
from typing import List, Optional

from fingpt_agents.utils.logger_utils import logger, setup_logging


def cmd_ingest(args: argparse.Namespace) -> int:
    from fingpt_agents.agents.data_agent import DataIngestionAgent
    from fingpt_agents.agents.processing_agent import DataProcessingAgent

    tickers = [t.upper() for t in args.ticker]
    DataIngestionAgent(
        tickers, start_date=args.start, end_date=args.end, save_dir=args.stock_dir
    ).fetch_stock_data()
    DataProcessingAgent(input_dir=args.stock_dir, output_dir=args.processed_dir).run(tickers)

    if not args.skip_filings:
        from fingpt_agents.filings import download_10ks

        for ticker in tickers:
            download_10ks(ticker, years_back=args.years, output_dir=args.filings_dir)
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    from fingpt_agents.agents.rag_agent import RAGAgent

    agent = RAGAgent(
        filings_dir=args.filings_dir,
        ticker=args.ticker,
        model=args.model,
        year=args.year,
        embed_model=args.embed_model,
        k=args.k,
    )
    print(agent.query(args.question))
    return 0


def cmd_market(args: argparse.Namespace) -> int:
    from fingpt_agents.agents.insights_agent import InsightsAgent

    agent = InsightsAgent(processed_data_path=args.processed_dir)
    agent.load_processed_data([t.upper() for t in args.ticker] if args.ticker else None)
    summary = agent.generate_summary()
    if not summary:
        logger.error("No processed market data found. Run `fingpt ingest --ticker <TICKER>`.")
        return 1
    for line in summary:
        print(line)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fingpt", description="Grounded Q&A over SEC 10-K filings.")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", help="fetch stock data and 10-K filings for tickers")
    p.add_argument("--ticker", action="append", required=True, help="ticker symbol (repeatable)")
    p.add_argument("--start", default="2022-01-01", help="price history start date")
    p.add_argument("--end", default="2022-12-31", help="price history end date")
    p.add_argument("--years", type=int, default=10, help="number of 10-K filings to download")
    p.add_argument("--skip-filings", action="store_true", help="only fetch market data")
    p.add_argument("--filings-dir", default="data/filings")
    p.add_argument("--stock-dir", default="data/stock_data")
    p.add_argument("--processed-dir", default="data/processed_data")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("ask", help="ask a question about ingested 10-K filings")
    p.add_argument("question")
    p.add_argument("--ticker", default=None, help="restrict to one ticker's filings")
    p.add_argument("--year", type=int, default=None, help="restrict to one fiscal year's filing")
    p.add_argument("--model", default="llama3.1", help="Ollama chat model")
    p.add_argument("--embed-model", default="nomic-embed-text", help="Ollama embedding model")
    p.add_argument("-k", type=int, default=5, help="number of chunks to retrieve")
    p.add_argument("--filings-dir", default="data/filings")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("market", help="summarize processed market data")
    p.add_argument("--ticker", action="append", default=None, help="ticker symbol (repeatable)")
    p.add_argument("--processed-dir", default="data/processed_data")
    p.set_defaults(func=cmd_market)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(10 if args.verbose else 20)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        logger.error(str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
