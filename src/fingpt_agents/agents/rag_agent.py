import os
from typing import Dict, List, Optional

from fingpt_agents.agents.base_agent import Agent
from fingpt_agents.utils.logger_utils import logger
from fingpt_agents.utils.rag_utils import extract_text

DEFAULT_FILINGS_DIR = "data/filings"
DEFAULT_MODEL = "llama3"
FILING_SUFFIXES = (".pdf", ".htm", ".html")

# Alternate filename prefixes that refer to the same company.
TICKER_ALIASES: Dict[str, List[str]] = {"AAPL": ["APPLE"]}


def is_10k_filing(filename: str, ticker: Optional[str] = None) -> bool:
    """True for 10-K filing files such as AAPL_10K_2023.pdf or APPLE_10K_2022.pdf."""
    name = filename.upper()
    if not name.endswith(tuple(s.upper() for s in FILING_SUFFIXES)):
        return False
    if "10K" not in name and "10-K" not in name:
        return False
    if ticker is None:
        return True
    ticker = ticker.upper()
    prefixes = [ticker] + TICKER_ALIASES.get(ticker, [])
    return any(name.startswith(p + "_") for p in prefixes)


def find_filings(filings_dir: str, ticker: Optional[str] = None) -> List[str]:
    if not os.path.isdir(filings_dir):
        return []
    return [
        os.path.join(filings_dir, f)
        for f in sorted(os.listdir(filings_dir), reverse=True)
        if is_10k_filing(f, ticker)
    ]


def split_text(texts: List[str], chunk_size: int = 2000, overlap: int = 200) -> List[str]:
    """Split long page/document texts into overlapping chunks for embedding."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
    return splitter.split_text("\n\n".join(texts)) if texts else []


class RAGAgent(Agent):
    def __init__(
        self,
        filings_dir: str = DEFAULT_FILINGS_DIR,
        ticker: Optional[str] = None,
        model: str = DEFAULT_MODEL,
    ):
        from langchain.chains import RetrievalQA
        from langchain_community.vectorstores import FAISS
        from langchain_ollama import OllamaEmbeddings, OllamaLLM

        logger.info("[INIT] Initializing RAGAgent...")
        files = find_filings(filings_dir, ticker)
        if not files:
            raise FileNotFoundError(
                f"No 10-K filings found in {filings_dir}"
                + (f" for {ticker}" if ticker else "")
                + ". Run `fingpt ingest --ticker <TICKER>` first."
            )

        texts: List[str] = []
        for path in files:
            texts.extend(extract_text(path))
        chunks = split_text(texts)
        logger.info(f"[LOAD] {len(chunks)} chunks from {len(files)} filings")
        if not chunks:
            raise ValueError("No text could be extracted from the filings.")

        vector_store = FAISS.from_texts(texts=chunks, embedding=OllamaEmbeddings(model=model))
        self.qa = RetrievalQA.from_chain_type(
            llm=OllamaLLM(model=model), retriever=vector_store.as_retriever()
        )
        logger.info("[BUILD] QA chain initialized")

    def query(self, question: str) -> str:
        logger.info(f"[QUERY] {question}")
        return self.qa.invoke({"query": question})["result"]

    def run(self, context: dict) -> dict:
        query = context.get("query", "Summarize Apple's financials over the years.")
        return {**context, "answer": self.query(query)}
