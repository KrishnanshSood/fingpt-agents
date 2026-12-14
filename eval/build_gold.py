"""Build the gold eval set eval/questions.jsonl from SEC data, reproducibly.

Inputs (download once with `python eval/fetch_sec_data.py`):
  data/filings/<TICKER>_10K_<FY>.htm        the 10-K primary documents
  data/sec/companyfacts/<TICKER>.json       SEC XBRL companyfacts
  eval/text_questions.json                  hand-written text + unanswerable questions

Numeric gold values come only from XBRL companyfacts: form 10-K, fiscal year FY,
and the period ending on that filing's balance-sheet date (companyfacts tags the
prior-year comparatives with the same fy, so `fy` alone is not enough). Each
value must also appear in the filing text in the filing's "in millions" form.

Text quotes must be exact substrings of the extracted filing text. Unanswerable
questions must not contain any of their absent_terms. Any failed check aborts.

Usage:
  python eval/build_gold.py                 # write eval/questions.jsonl
  python eval/build_gold.py --spot-check 10 # also print 10 random items (seeded)
"""

import argparse
import hashlib
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

from fingpt_agents.utils.rag_utils import extract_text

FILINGS_DIR = Path("data/filings")
FACTS_DIR = Path("data/sec/companyfacts")
SPEC_PATH = Path("eval/text_questions.json")
OUT_PATH = Path("eval/questions.jsonl")

COMPANIES = {
    "AAPL": {"name": "Apple", "fy": 2026},
    "MSFT": {"name": "Microsoft", "fy": 2026},
    "NVDA": {"name": "NVIDIA", "fy": 2026},
}

# (metric id, candidate XBRL tags in order of preference, period kind, question label per ticker)
METRICS = [
    ("revenue", ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"], "duration",
     {"AAPL": "total net sales", "MSFT": "total revenue", "NVDA": "total revenue"}),
    ("net_income", ["NetIncomeLoss"], "duration", "net income"),
    ("rd_expense", ["ResearchAndDevelopmentExpense"], "duration", "research and development expense"),
    ("operating_income", ["OperatingIncomeLoss"], "duration", "operating income"),
    ("gross_profit", ["GrossProfit"], "duration",
     {"AAPL": "total gross margin in dollars", "MSFT": "gross margin in dollars", "NVDA": "gross profit"}),
    ("eps_diluted", ["EarningsPerShareDiluted"], "duration", "diluted earnings per share"),
    ("total_assets", ["Assets"], "instant", "total assets"),
]


def filing_path(ticker: str, fy: int) -> Path:
    return FILINGS_DIR / f"{ticker}_10K_{fy}.htm"


def filing_text(path: Path) -> str:
    # Same extraction and joining as the pipeline's chunker (index_store.chunk_filing).
    return "\n\n".join(extract_text(str(path)))


def section_at(text: str, offset: int) -> str:
    """Nearest preceding 'Item N' heading, e.g. 'Item 1A'."""
    matches = list(re.finditer(r"(?m)^(?:Item|ITEM)\s*(\d+[A-C]?)", text[:offset]))
    return f"Item {matches[-1].group(1)}" if matches else "cover/front matter"


def period_days(row: dict) -> int:
    return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days


def xbrl_fact(facts: dict, tags: list, kind: str, fy: int) -> dict:
    """Return the single current-period FY value from the 10-K for the first tag that has one."""
    gaap = facts["facts"]["us-gaap"]
    for tag in tags:
        for unit, rows in gaap.get(tag, {}).get("units", {}).items():
            rows = [r for r in rows if r.get("form") == "10-K" and r.get("fy") == fy and r.get("fp") == "FY"]
            if kind == "duration":
                rows = [r for r in rows if r.get("start") and 350 <= period_days(r) <= 380]
            else:
                rows = [r for r in rows if not r.get("start")]
            if not rows:
                continue
            period_end = max(r["end"] for r in rows)  # current year, not the comparatives
            current = [r for r in rows if r["end"] == period_end]
            values = {r["val"] for r in current}
            if len(values) != 1:
                raise ValueError(f"{tag}: ambiguous values {values} for period ending {period_end}")
            r = current[0]
            return {"value": r["val"], "unit": unit, "xbrl_tag": tag, "period_start": r.get("start"),
                    "period_end": r["end"], "accession": r["accn"], "filed": r["filed"]}
    raise ValueError(f"No FY{fy} 10-K value for any of {tags}")


def text_form(value: float, unit: str) -> str:
    """How the value is printed in the filing's tables (USD in millions, EPS to 2 decimals)."""
    if unit == "USD/shares":
        return f"{value:.2f}"
    if value % 1_000_000:
        raise ValueError(f"{value} is not a whole number of millions")
    return f"{value / 1_000_000:,.0f}"


def build() -> list:
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    items, errors = [], []
    texts, hashes = {}, {}
    for ticker, info in COMPANIES.items():
        path = filing_path(ticker, info["fy"])
        if not path.exists():
            sys.exit(f"Missing {path}. Run `python eval/fetch_sec_data.py` first.")
        texts[ticker] = filing_text(path)
        hashes[ticker] = hashlib.sha256(path.read_bytes()).hexdigest()

    def base(ticker: str, qtype: str, n: int, question: str) -> dict:
        fy = COMPANIES[ticker]["fy"]
        return {"id": f"{ticker}-{qtype}-{n:02d}", "type": qtype, "ticker": ticker, "fiscal_year": fy,
                "filing": filing_path(ticker, fy).name, "filing_sha256": hashes[ticker], "question": question}

    for ticker, info in COMPANIES.items():
        facts = json.loads((FACTS_DIR / f"{ticker}.json").read_text(encoding="utf-8"))
        for n, (metric, tags, kind, label) in enumerate(METRICS, 1):
            label = label[ticker] if isinstance(label, dict) else label
            if kind == "instant":
                question = f"What were {info['name']}'s {label} at the end of fiscal year {info['fy']}?"
            else:
                question = f"What was {info['name']}'s {label} for fiscal year {info['fy']}?"
            gold = xbrl_fact(facts, tags, kind, info["fy"])
            form = text_form(gold["value"], gold["unit"])
            offset = texts[ticker].find(form)
            if offset < 0:
                errors.append(f"{ticker} {metric}: value text {form!r} not found in filing")
            items.append({**base(ticker, "numeric", n, question), "metric": metric, **gold,
                          "filing_text_form": form, "occurrences_in_filing": texts[ticker].count(form),
                          "location": {"char_offset": offset, "section": section_at(texts[ticker], offset)}})

    counters = {}
    for q in spec["text"]:
        t = q["ticker"]
        counters[t] = counters.get(t, 0) + 1
        offset = texts[t].find(q["quote"])
        if offset < 0:
            errors.append(f"{t} text: quote not found verbatim: {q['quote'][:80]!r}")
        missing = [k for k in q["key_terms"] if k.lower() not in q["quote"].lower()]
        if missing:
            errors.append(f"{t} text: key terms {missing} not in quote")
        items.append({**base(t, "text", counters[t], q["question"]), "quote": q["quote"],
                      "key_terms": q["key_terms"], "aliases": q.get("aliases", {}),
                      "location": {"char_offset": offset, "section": section_at(texts[t], offset)}})

    counters = {}
    for q in spec["unanswerable"]:
        t = q["ticker"]
        counters[t] = counters.get(t, 0) + 1
        present = [a for a in q["absent_terms"] if a.lower() in texts[t].lower()]
        if present:
            errors.append(f"{t} unanswerable: terms present in filing: {present}")
        items.append({**base(t, "unanswerable", counters[t], q["question"]), "why_absent": q["why_absent"],
                      "absent_terms": q["absent_terms"], "difficulty": q.get("difficulty", "normal"),
                      "grading_note": q.get("grading_note", "")})

    if errors:
        sys.exit("Gold set checks failed:\n  " + "\n  ".join(errors))
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spot-check", type=int, default=0, help="print N random items")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    items = build()
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    counts = {t: sum(i["type"] == t for i in items) for t in ("numeric", "text", "unanswerable")}
    print(f"Wrote {len(items)} items to {OUT_PATH}: {counts}. All checks passed.")

    for item in random.Random(args.seed).sample(items, min(args.spot_check, len(items))):
        print("\n" + json.dumps(item, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
