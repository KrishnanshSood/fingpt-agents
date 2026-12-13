"""Offline tests for persisted per-filing FAISS indexes (no Ollama needed)."""

import pytest

pytest.importorskip("faiss")

from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402

from fingpt_agents import index_store  # noqa: E402
from fingpt_agents.agents.rag_agent import find_filings, is_10k_filing  # noqa: E402


class CountingEmbedding(DeterministicFakeEmbedding):
    calls: int = 0

    def embed_documents(self, texts):
        self.calls += 1
        return super().embed_documents(texts)


@pytest.fixture
def filing(tmp_path):
    path = tmp_path / "ACME_10K_2025.htm"
    paragraphs = [f"<p>Paragraph {i}: revenue was {i * 1000} million dollars.</p>" for i in range(60)]
    path.write_text("<html><body>" + "".join(paragraphs) + "</body></html>")
    return path


def build(filing, root, emb, chunk_size=300):
    return index_store.load_or_build(
        str(filing), emb, "fake-embed", root=str(root), chunk_size=chunk_size, overlap=50
    )


def test_index_dir_naming():
    assert index_store.index_dir_for("x/AAPL_10K_2025.htm", "r").as_posix() == "r/AAPL_2025"
    assert index_store.index_dir_for("APPLE_10-K_2022.pdf", "r").as_posix() == "r/APPLE_2022"


def test_save_then_load_round_trip(tmp_path, filing):
    root = tmp_path / "indexes"
    emb = CountingEmbedding(size=16)
    built = build(filing, root, emb)

    index_dir = root / "ACME_2025"
    assert {p.name for p in index_dir.iterdir()} == {"index.faiss", "chunks.jsonl", "meta.json"}
    meta = index_store.read_meta(index_dir)
    assert meta["n_chunks"] == built.index.ntotal > 1
    assert emb.calls == 1

    loaded = build(filing, root, emb)
    assert emb.calls == 1  # reloaded from disk, nothing re-embedded
    assert loaded.index.ntotal == built.index.ntotal

    query = "Paragraph 42: revenue was 42000 million dollars."
    a = built.similarity_search(query, k=3)
    b = loaded.similarity_search(query, k=3)
    assert [d.page_content for d in a] == [d.page_content for d in b]
    assert b[0].metadata["source"] == "ACME_10K_2025.htm"
    # Character offsets point back into the extracted filing text.
    from fingpt_agents.utils.rag_utils import extract_text

    full = "\n\n".join(extract_text(str(filing)))
    d = b[0]
    assert full[d.metadata["start"] : d.metadata["start"] + len(d.page_content)] == d.page_content


def test_rebuilds_when_chunking_or_filing_changes(tmp_path, filing):
    root = tmp_path / "indexes"
    emb = CountingEmbedding(size=16)
    build(filing, root, emb)
    build(filing, root, emb, chunk_size=400)
    assert emb.calls == 2  # chunk settings changed

    build(filing, root, emb, chunk_size=400)
    assert emb.calls == 2  # unchanged inputs: cache hit

    filing.write_text(filing.read_text().replace("Paragraph 3:", "Paragraph three:"))
    build(filing, root, emb, chunk_size=400)
    assert emb.calls == 3  # filing bytes changed


def test_corrupt_meta_triggers_rebuild(tmp_path, filing):
    root = tmp_path / "indexes"
    emb = CountingEmbedding(size=16)
    build(filing, root, emb)
    (root / "ACME_2025" / "meta.json").write_text("{not json")
    build(filing, root, emb)
    assert emb.calls == 2


def test_stores_from_two_filings_merge(tmp_path, filing):
    other = tmp_path / "ACME_10K_2024.htm"
    other.write_text("<html><body><p>Older filing text about employees.</p></body></html>")
    emb = CountingEmbedding(size=16)
    a = build(filing, tmp_path / "i", emb)
    n = a.index.ntotal
    a.merge_from(build(other, tmp_path / "i", emb))
    assert a.index.ntotal == n + 1


def test_year_filter(tmp_path):
    assert is_10k_filing("AAPL_10K_2025.htm", "AAPL", 2025)
    assert not is_10k_filing("AAPL_10K_2024.htm", "AAPL", 2025)
    for name in ["AAPL_10K_2025.htm", "AAPL_10K_2024.pdf", "MSFT_10K_2025.htm"]:
        (tmp_path / name).write_text("x")
    names = [p.replace("\\", "/").split("/")[-1] for p in find_filings(str(tmp_path), year=2025)]
    assert sorted(names) == ["AAPL_10K_2025.htm", "MSFT_10K_2025.htm"]
