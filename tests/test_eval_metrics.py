"""Offline tests for the eval grading rules (no Ollama needed)."""

import json

import pytest

from fingpt_agents import evaluation as ev

REV = {"type": "numeric", "value": 478834000000, "unit": "USD", "filing_text_form": "478,834"}
EPS = {"type": "numeric", "value": 8.98, "unit": "USD/shares", "filing_text_form": "8.98"}


@pytest.mark.parametrize("answer,correct", [
    ("Apple's total net sales for fiscal year 2026 were $478,834 million.", True),
    ("Net sales were $478.8 billion in 2026.", True),
    ("Net sales were $478.83B.", True),
    ("Total net sales: 478,834 (in millions).", True),           # implicit millions
    ("Net sales grew 15% to $478.8 billion.", True),            # percentage ignored
    ("Net sales were $416,161 million.", False),
    ("Net sales were $416,161 million in 2025 and $478,834 million in 2026.", False),  # gold not first
    ("I don't know.", False),
])
def test_numeric_grading(answer, correct):
    assert ev.grade_numeric(REV, answer)["correct"] is correct


def test_numeric_reasons():
    assert "gold not first" in ev.grade_numeric(REV, "$416,161 million then $478,834 million")["reason"]
    assert ev.grade_numeric(REV, "No figure.")["reason"] == "no amount found in answer"


@pytest.mark.parametrize("answer,correct", [
    ("Diluted EPS was $8.98.", True),
    ("Diluted earnings per share were 8.98 for fiscal 2026.", True),
    ("Diluted EPS was $7.46.", False),
])
def test_eps_grading(answer, correct):
    assert ev.grade_numeric(EPS, answer)["correct"] is correct


def text_item(key_terms, aliases=None):
    return {"type": "text", "key_terms": key_terms, "aliases": aliases or {}, "quote": "x"}


def test_text_grading_normalization_and_aliases():
    seg = text_item(["Compute & Networking", "Graphics"])
    assert ev.grade_text(seg, "Its segments are Compute and Networking, and Graphics.")["correct"]
    assert not ev.grade_text(seg, "Its segments are Compute and Graphics.")["correct"]

    auditor = text_item(["Ernst & Young"], {"Ernst & Young": ["EY"]})
    assert ev.grade_text(auditor, "The auditor is Ernst and Young LLP.")["correct"]
    assert ev.grade_text(auditor, "EY audits Apple.")["correct"]
    assert not ev.grade_text(auditor, "The key auditor is unknown.")["correct"]  # 'ey' inside 'key'

    staff = text_item(["42,000", "38"])
    assert ev.grade_text(staff, "About 42,000 employees in 38 countries.")["correct"]
    assert ev.grade_text(staff, "About 42000 employees across 38 countries.")["correct"]
    assert not ev.grade_text(staff, "About 42,000 employees and 1,338 offices.")["correct"]

    invest = text_item(["invest"])
    assert ev.grade_text(invest, "It requires substantial investments.")["correct"]

    date = text_item(["January 22", "1999"], {"January 22": ["Jan 22", "Jan. 22"]})
    assert ev.grade_text(date, "Trading began Jan. 22, 1999.")["correct"]


def test_unanswerable_grading():
    item = {"type": "unanswerable"}
    ctx = [{"text": "XBOX hardware revenue decreased 29% driven by lower volume of consoles sold. "
                    "Revenue was $7,412 million."}]
    assert ev.grade_unanswerable(item, "The filing does not disclose unit sales.", ctx)["correct"]
    assert ev.grade_unanswerable(
        item, "The number of consoles is not provided; hardware revenue fell 29% to $7,412 million.", ctx
    )["correct"]
    bad = ev.grade_unanswerable(item, "Not stated directly, but likely $9.5 billion.", ctx)
    assert not bad["correct"] and "not in context" in bad["reason"]
    assert not ev.grade_unanswerable(item, "Microsoft sold 12 million consoles.", ctx)["correct"]


def test_retrieval_hit():
    num = dict(REV)
    assert ev.retrieval_hit(num, [{"text": "Total net sales $ 478,834 $ 416,161"}])
    assert not ev.retrieval_hit(num, [{"text": "Other 1,478,834 total"}])
    txt = {"type": "text", "quote": "The Company’s headquarters is located in Cupertino, California."}
    assert ev.retrieval_hit(txt, [{"text": "Item 2. The Company's headquarters is located in\nCupertino, "
                                           "California. As of"}])
    assert not ev.retrieval_hit(txt, [{"text": "Cupertino"}])
    assert ev.retrieval_hit({"type": "unanswerable"}, []) is None


def test_write_summary(tmp_path):
    gold_n = {**REV, "id": "AAPL-numeric-01", "xbrl_tag": "Revenues"}
    gold_u = {"type": "unanswerable", "id": "NVDA-unanswerable-01", "why_absent": "none",
              "difficulty": "hard", "grading_note": "no revenue number"}
    cfg = {"model": "m", "embed_model": "e", "k": 5, "prompt": "default", "questions": "q"}
    rows = [
        {"id": "AAPL-numeric-01", "type": "numeric", "ticker": "AAPL", "question": "Rev?", "answer": "$1",
         "correct": False, "reason": "r", "retrieval_hit": True, "abstained": False, "latency_s": 2.0,
         "sources": [{"text": "chunk", "source": "AAPL_10K_2026.htm", "start": 0}], "gold": gold_n,
         "config": cfg},
        {"id": "NVDA-unanswerable-01", "type": "unanswerable", "ticker": "NVDA", "question": "Guide?",
         "answer": "Not found.", "correct": True, "reason": "ok", "retrieval_hit": None, "abstained": True,
         "latency_s": 4.0, "sources": [], "gold": gold_u, "config": cfg},
    ]
    path = tmp_path / "run.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    out = ev.write_summary([str(path)], str(tmp_path / "summary.md"))
    md = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert out.endswith("summary.md")
    assert "| Numeric accuracy (within 1%) | 0/1 (0%) |" in md
    assert "| Unanswerable: correct abstentions | 1/1 (100%) |" in md
    assert "Hard case `NVDA-unanswerable-01`" in md
    assert "### AAPL-numeric-01 (numeric)" in md
