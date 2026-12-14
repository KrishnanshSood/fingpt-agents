import os
from typing import Dict, List, Optional

from fingpt_agents.agents.base_agent import Agent
from fingpt_agents.index_store import DEFAULT_INDEX_ROOT, load_or_build
from fingpt_agents.utils.logger_utils import logger

DEFAULT_FILINGS_DIR = "data/filings"
DEFAULT_MODEL = "llama3.1"
DEFAULT_EMBED_MODEL = "nomic-embed-text"
DEFAULT_K = 5
NUM_CTX = 8192  # room for k=5 chunks of ~2000 chars plus the prompt; Ollama's default may be smaller

# "default" is LangChain's stock RetrievalQA prompt. "strict" is the single
# abstention change allowed by the eval plan: answer only from the context.
STRICT_PROMPT = (
    "Answer the question using only the context below. If the context does not contain "
    'the answer, reply exactly: "Not found in the filing."\n\n'
    "{context}\n\nQuestion: {question}\nAnswer:"
)
PROMPTS = ("default", "strict")
FILING_SUFFIXES = (".pdf", ".htm", ".html")

# Alternate filename prefixes that refer to the same company.
TICKER_ALIASES: Dict[str, List[str]] = {"AAPL": ["APPLE"]}


def is_10k_filing(filename: str, ticker: Optional[str] = None, year: Optional[int] = None) -> bool:
    """True for 10-K filing files such as AAPL_10K_2023.pdf or APPLE_10K_2022.pdf."""
    name = filename.upper()
    if not name.endswith(tuple(s.upper() for s in FILING_SUFFIXES)):
        return False
    if "10K" not in name and "10-K" not in name:
        return False
    if year is not None and not os.path.splitext(name)[0].endswith(f"_{year}"):
        return False
    if ticker is None:
        return True
    ticker = ticker.upper()
    prefixes = [ticker] + TICKER_ALIASES.get(ticker, [])
    return any(name.startswith(p + "_") for p in prefixes)


def find_filings(filings_dir: str, ticker: Optional[str] = None, year: Optional[int] = None) -> List[str]:
    if not os.path.isdir(filings_dir):
        return []
    return [
        os.path.join(filings_dir, f)
        for f in sorted(os.listdir(filings_dir), reverse=True)
        if is_10k_filing(f, ticker, year)
    ]


class RAGAgent(Agent):
    def __init__(
        self,
        filings_dir: str = DEFAULT_FILINGS_DIR,
        ticker: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        year: Optional[int] = None,
        embed_model: str = DEFAULT_EMBED_MODEL,
        k: int = DEFAULT_K,
        index_root: str = DEFAULT_INDEX_ROOT,
        prompt: str = "default",
    ):
        from langchain.chains import RetrievalQA
        from langchain_core.prompts import PromptTemplate
        from langchain_ollama import OllamaEmbeddings, OllamaLLM

        logger.info("[INIT] Initializing RAGAgent...")
        files = find_filings(filings_dir, ticker, year)
        if not files:
            raise FileNotFoundError(
                f"No 10-K filings found in {filings_dir}"
                + (f" for {ticker}" if ticker else "")
                + (f" for {year}" if year else "")
                + ". Run `fingpt ingest --ticker <TICKER>` first."
            )

        embeddings = OllamaEmbeddings(model=embed_model)
        vector_store = None
        for path in files:
            store = load_or_build(path, embeddings, embed_model, root=index_root)
            if vector_store is None:
                vector_store = store
            else:
                vector_store.merge_from(store)
        logger.info(f"[LOAD] {vector_store.index.ntotal} chunks from {len(files)} filings")

        if prompt not in PROMPTS:
            raise ValueError(f"prompt must be one of {PROMPTS}")
        chain_kwargs = {}
        if prompt == "strict":
            chain_kwargs["prompt"] = PromptTemplate.from_template(STRICT_PROMPT)
        self.k = k
        self.qa = RetrievalQA.from_chain_type(
            llm=OllamaLLM(model=model, temperature=0, num_ctx=NUM_CTX),
            retriever=vector_store.as_retriever(search_kwargs={"k": k}),
            return_source_documents=True,
            chain_type_kwargs=chain_kwargs,
        )
        logger.info("[BUILD] QA chain initialized")

    def ask(self, question: str) -> dict:
        """Answer a question and return the retrieved chunks used as context."""
        logger.info(f"[QUERY] {question}")
        out = self.qa.invoke({"query": question})
        sources = [{"text": d.page_content, **d.metadata} for d in out["source_documents"]]
        return {"answer": out["result"], "sources": sources}

    def query(self, question: str) -> str:
        return self.ask(question)["answer"]

    def run(self, context: dict) -> dict:
        query = context.get("query", "Summarize Apple's financials over the years.")
        return {**context, "answer": self.query(query)}
