"""Persist one FAISS index per filing under data/indexes/<TICKER>_<YEAR>/.

Each index directory holds:
  index.faiss   the raw FAISS index (written with faiss.write_index)
  chunks.jsonl  one JSON object per chunk: text, source file, character offset
  meta.json     the hash of the inputs plus the settings that produced the index

The index is rebuilt only when the hash changes, i.e. when the filing bytes,
the chunking settings or the embedding model change. No pickle is involved, so
loading an index never executes code.
"""

import hashlib
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional

from fingpt_agents.utils.logger_utils import logger

DEFAULT_INDEX_ROOT = "data/indexes"
CHUNK_SIZE = 2000
CHUNK_OVERLAP = 200
FORMAT_VERSION = 1  # bump if the on-disk layout or chunking logic changes


def index_dir_for(filing_path: str, root: str = DEFAULT_INDEX_ROOT) -> Path:
    """AAPL_10K_2025.htm -> <root>/AAPL_2025."""
    stem = Path(filing_path).stem.upper().replace("10-K", "10K")
    parts = [p for p in stem.split("_") if p != "10K"]
    return Path(root) / "_".join(parts)


def input_hash(filing_path: str, chunk_size: int, overlap: int, embed_model: str) -> str:
    h = hashlib.sha256(Path(filing_path).read_bytes())
    settings = {
        "chunk_size": chunk_size,
        "overlap": overlap,
        "embed_model": embed_model,
        "format": FORMAT_VERSION,
    }
    h.update(json.dumps(settings, sort_keys=True).encode())
    return h.hexdigest()


def chunk_filing(filing_path: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[Dict]:
    """Extract a filing's text and split it into chunks with character offsets."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    from fingpt_agents.utils.rag_utils import extract_text

    text = "\n\n".join(extract_text(filing_path))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=overlap, add_start_index=True
    )
    name = Path(filing_path).name
    return [
        {"text": d.page_content, "source": name, "start": d.metadata["start_index"]}
        for d in splitter.create_documents([text])
    ]


def save_index(index_dir: Path, faiss_index, chunks: List[Dict], meta: Dict) -> None:
    import faiss

    index_dir.mkdir(parents=True, exist_ok=True)
    faiss.write_index(faiss_index, str(index_dir / "index.faiss"))
    with open(index_dir / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    # meta.json is written last so a half-written index is never treated as valid.
    (index_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def read_meta(index_dir: Path) -> Optional[Dict]:
    try:
        return json.loads((index_dir / "meta.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def load_chunks(index_dir: Path) -> List[Dict]:
    with open(index_dir / "chunks.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def to_vector_store(faiss_index, chunks: List[Dict], embeddings):
    """Wrap a raw FAISS index and its chunks in a LangChain FAISS vector store."""
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_community.vectorstores import FAISS
    from langchain_core.documents import Document

    # Ids include the source file so stores from several filings can be merged.
    ids = [f"{c['source']}:{i}" for i, c in enumerate(chunks)]
    docs = {
        doc_id: Document(page_content=c["text"], metadata={k: v for k, v in c.items() if k != "text"})
        for doc_id, c in zip(ids, chunks, strict=True)
    }
    return FAISS(
        embedding_function=embeddings,
        index=faiss_index,
        docstore=InMemoryDocstore(docs),
        index_to_docstore_id=dict(enumerate(ids)),
    )


def load_or_build(
    filing_path: str,
    embeddings,
    embed_model: str,
    root: str = DEFAULT_INDEX_ROOT,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
    chunker: Callable[[str, int, int], List[Dict]] = chunk_filing,
):
    """Return a LangChain FAISS store for one filing, reusing the on-disk index when valid."""
    import faiss
    import numpy as np

    index_dir = index_dir_for(filing_path, root)
    digest = input_hash(filing_path, chunk_size, overlap, embed_model)
    meta = read_meta(index_dir)
    if meta and meta.get("hash") == digest:
        logger.info(f"[INDEX] Loading {index_dir}")
        faiss_index = faiss.read_index(str(index_dir / "index.faiss"))
        return to_vector_store(faiss_index, load_chunks(index_dir), embeddings)

    logger.info(f"[INDEX] Building {index_dir} ({'stale' if meta else 'missing'})")
    chunks = chunker(filing_path, chunk_size, overlap)
    if not chunks:
        raise ValueError(f"No text could be extracted from {filing_path}.")
    vectors = np.array(embeddings.embed_documents([c["text"] for c in chunks]), dtype="float32")
    faiss_index = faiss.IndexFlatL2(vectors.shape[1])
    faiss_index.add(vectors)
    save_index(
        index_dir,
        faiss_index,
        chunks,
        {
            "hash": digest,
            "filing": Path(filing_path).name,
            "chunk_size": chunk_size,
            "overlap": overlap,
            "embed_model": embed_model,
            "n_chunks": len(chunks),
            "format": FORMAT_VERSION,
        },
    )
    return to_vector_store(faiss_index, chunks, embeddings)
