# FinGPT-Agents

**Evaluated on 47 questions across the AAPL, MSFT and NVDA FY2026 10-Ks: 57% numeric accuracy (12/21), 67% text accuracy (14/21), 55% retrieval recall@5 (23/42), abstained correctly on 5 of 5 unanswerable questions.** Every miss traced back to retrieval: when the right chunk was retrieved, the answer was correct 23 of 23 times. Details in [Evaluation](#evaluation).

A staged RAG pipeline for asking questions about SEC 10-K filings using local LLMs.

Built as a study in **grounded financial Q&A**: answering questions about long, dense regulatory documents with answers grounded in retrieved filing text, using a fully local stack (no API costs, no data leakage). See [Evaluation](#evaluation) for how often that holds.

## The problem with single-shot LLM analysis of 10-Ks

A single Apple 10-K is 100 to 200 pages. You cannot stuff all of it into one LLM call:

- **Context dilution:** even with long context windows, retrieval precision drops sharply when the model has to find a specific fact in a sea of unrelated content.
- **Cost / latency:** long contexts are expensive on commercial APIs and slow on local models.
- **No source attribution:** when the model answers, you can't tell which page or section it pulled from.

FinGPT-Agents splits the work into a staged pipeline: ingestion, indexing, retrieval and answering.

## Architecture

```
Raw 10-K filings (HTML or PDF)
    ↓
[Filings download]     → 10-K primary documents from SEC EDGAR
    ↓
[Text extraction]      → BeautifulSoup for HTML, PyPDF2 + OCR fallback for scanned PDFs
    ↓
[RAGAgent index]       → Chunk text, embed with nomic-embed-text, build FAISS index,
                         saved per filing in data/indexes/ and reused until inputs change
    ↓
[RAGAgent]             → For each question:
                          1. Embed the question
                          2. Retrieve top-k relevant chunks from FAISS
                          3. Send chunks + question to local LLM
                          4. Return grounded answer
    ↓
Answer + retrieved source chunks
```

**Key design choices:**

- **Local-first stack** (Ollama + FAISS). No API costs, no data leaving the machine. Important for financial filings in a production setting where firms can't send their analysis queries to external APIs.
- **Separate ingestion, indexing, retrieval and answering stages.** Each stage is independently testable and swappable. Want a different embedding model? Replace one stage.
- **FAISS for vector storage**: a single 10-K produces about 160 to 230 chunks of 2,000 characters here, so FAISS is not needed for speed at this size, but it keeps the door open for indexing many filings.
- **Retrieval before generation:** the LLM only sees the chunks most relevant to the question, not the whole filing. This is what keeps the answers grounded and cheap.

## Stack

Python 3.11+ · Ollama (answers: `llama3.1`, embeddings: `nomic-embed-text`) · FAISS (vector store) · LangChain (RAG orchestration) · PyPDF2 / BeautifulSoup (text extraction) · yfinance (market data)

## Quick start

```bash
git clone https://github.com/KrishnanshSood/fingpt-agents
cd fingpt-agents

python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Install Ollama from https://ollama.com and pull the models
ollama pull llama3.1
ollama pull nomic-embed-text

# SEC EDGAR requires a User-Agent with contact info
export SEC_USER_AGENT="fingpt-agents you@example.com"

fingpt ingest --ticker AAPL          # prices -> data/stock_data, returns -> data/processed_data, 10-Ks -> data/filings
fingpt market --ticker AAPL          # summary of processed price data
fingpt ask "What were Apple's top risk factors?" --ticker AAPL --year 2026
```

`fingpt ingest --skip-filings` fetches market data only. Filings are saved as
`<TICKER>_10K_<year>.htm` (or `.pdf`); any `*10K*` PDF/HTML file you drop into
`data/filings/` is also picked up. OCR of scanned PDFs is optional and needs the
Tesseract and Poppler binaries on your PATH.

Run the offline test suite with `pytest` and the linter with `ruff check .`.

The first `fingpt ask` for a filing builds its FAISS index and saves it to
`data/indexes/<TICKER>_<YEAR>/`. Later runs load it from disk. It is rebuilt only
when the filing, the chunk settings or the embedding model change (a SHA-256 of
those inputs is stored in `meta.json`).

## Evaluation

The gold set (`eval/questions.jsonl`) has 47 questions about the FY2026 10-Ks of
Apple, Microsoft and NVIDIA (`data/filings/*_10K_2026.htm`):

- **21 numeric** (revenue, net income, R&D, operating income, gross profit, diluted
  EPS, total assets). Gold values come from SEC's XBRL companyfacts API for form
  10-K and the current fiscal-year period, not from any model, and each value is
  checked to appear in the filing text.
- **21 text** (segments, headquarters, auditor, headcount, named risk factors and
  so on). Each has a verbatim supporting quote, checked programmatically as an
  exact substring of the extracted filing text. The questions, quotes and key terms
  were written with AI assistance and spot-checked by hand.
- **5 unanswerable** (facts a 10-K does not contain, such as iPhone unit sales or
  NVIDIA's FY2027 revenue guidance, the last one tagged as a hard case).

Every question runs through the real pipeline (`RAGAgent`, k=5). Grading is
rule-based and documented in full in
[`eval/results/summary.md`](eval/results/summary.md): numeric answers must be within
1% of the XBRL value, text answers must contain the key terms (with a few listed
aliases such as "PwC"), and unanswerable questions must be declined without
inventing figures. Retrieval recall@5 checks whether a retrieved chunk contains the
gold quote or value.

| Metric | Result |
|---|---|
| Numeric accuracy (within 1%) | 12/21 (57%) |
| Text accuracy (key terms) | 14/21 (67%) |
| Retrieval recall@5 | 23/42 (55%) |
| Correct abstentions on unanswerable | 5/5 |
| Answer accuracy when the right chunk was retrieved | 23/23 |
| Answer accuracy when it was not | 3/19 |
| Latency per question (RTX 5060 laptop GPU) | median 1.5 s, p90 2.8 s |

The grader agreed with my hand check on 10 of 10 sampled answers (4 numeric, 4
text, 2 unanswerable; see the limitations below for what that check did not cover).

Settings were fixed before the first run: `llama3.1` at temperature 0 with an
8,192-token context, `nomic-embed-text` embeddings, k=5, 2,000-character chunks.
The prompt is LangChain's stock RetrievalQA prompt. The plan allowed one change to
it (answer only from the context) if abstention was poor; abstention was 5/5, so
the prompt was never changed or tuned on these questions. Results are from a single
run (`eval/results/20261216-114125-default.jsonl`).

Small notes on the gold set: two Apple questions (the April 2026 buyback and the
dividend raise) are drawn from the same paragraph, and the "Item" section recorded
for each gold quote is approximate (the nearest preceding "Item N" line in the
extracted text).

### How to reproduce

With Ollama running and both models pulled:

```bash
fingpt eval
```

This writes raw results to `eval/results/<timestamp>-default.jsonl` and regenerates
`eval/results/summary.md`, which lists every failure with the question, expected
answer, model answer and retrieved sources. The filings and gold set are committed;
to rebuild the gold set from SEC data, run `python eval/fetch_sec_data.py` (needs
`SEC_USER_AGENT`) and then `python eval/build_gold.py`.

### Failure analysis

All 16 wrong answers on answerable questions had a retrieval miss: the chunk with
the answer was not in the top 5.

1. **Retrieval miss, then "I don't know" (12 of 16).** The model correctly refuses
   to answer from irrelevant chunks. Example: asked for NVIDIA's employee count, it
   replied "The provided text does not mention the number of employees", while the
   filing states "approximately 42,000 employees in 38 countries".
2. **Retrieval miss, then a nearby wrong figure (4 of 16).** The retrieved chunks
   contain a related number that the model reports instead. Example: asked for
   Apple's FY2026 operating income ($158,063M), it answered $123,216M, which is
   Apple's FY2024 operating income from the comparative columns. Asked for
   Microsoft's total assets, it reported a "long-lived assets" figure.

So the measured bottleneck is retrieval. The likely causes (table chunks with little
surrounding text, a single dense retriever) have not been tested yet.

## Limitations (honest ones)

- **Retrieval recall is 55%.** It is the main weakness and the cause of every measured wrong answer (see the failure analysis).
- **Small eval.** 47 questions, one fiscal year, three companies, a single run. Treat the percentages as rough.
- **Text grading is lenient.** Text answers are graded on key terms, not meaning. For example, the Microsoft cloud and AI question passes on the substring "invest", and a negated answer that still contains the key terms would pass too.
- **The 1% numeric tolerance was not hand-checked.** The hand-checked sample had no borderline numeric answers, so the human check did not test the tolerance rule.
- **The unanswerable check is simple.** An answer counts as a correct abstention if it contains a refusal phrase and states no figure that is absent from the retrieved chunks.
- **Older AAPL files.** The AAPL files for 2020 to 2024 were exhibits rather than 10-Ks and have been removed. The remaining 2016 to 2019 PDFs and the scanned 2022 PDF are not part of the evaluation.
- **No cross-filing reasoning yet.** The RAG retrieval is per-question; comparing "How did Apple's R&D spend change from 2016 to 2019?" still relies on the LLM stitching together separately-retrieved chunks.

## What's next

- **Cross-filing comparison agent** for year-over-year and multi-company queries
- **Skeptic-validation agent** that flags low-confidence answers before returning them (drawing on the verifier pattern from a separate research project)
- **Web UI** (Streamlit) so non-technical users can ingest filings and ask questions without setting up Ollama themselves
- **Better retrieval**, the measured bottleneck: for example hybrid keyword plus vector search, or table-aware chunking, judged against the same gold set

## Author

[Krishnansh Sood](https://github.com/KrishnanshSood) · BITS Pilani · AI/ML