"""Evaluation harness: run gold questions through the real RAG pipeline and grade them.

All grading rules are deterministic and documented in RULES (copied into summary.md).
"""

import json
import re
import statistics
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

RULES = """\
**Normalization** (applied to answers, key terms, aliases and quotes before matching):
lowercase; Unicode NFKC (turns non-breaking spaces into spaces); curly quotes to straight;
`&` to `and`; hyphens and dashes to spaces; commas inside numbers removed (`167,000` to `167000`);
`$100B`, `100bn`, `100 b` to `100 billion` (same for million and trillion); whitespace collapsed.

**Numeric questions:** candidate amounts are numbers in the answer that carry a `$`, a scale word
(thousand, million, billion, trillion, or the B/M/bn/mn abbreviations), thousands separators
(e.g. `478,834`) or, for EPS, a decimal point.
Bare years and percentages are ignored. A number with no scale is read both as-is and as
millions, because 10-K tables are stated in millions. The answer is correct if its **first**
candidate amount is within 1% of the XBRL gold value. If the gold value appears only later in the
answer, it is marked wrong with the reason "gold not first".

**Text questions:** correct if every key term, or one of its aliases, appears in the answer.
A term must start at a word boundary. Terms that end in a digit, and terms of 3 characters or
fewer, must also end at a word boundary, so `38` does not match `1338` and `ey` does not match
`key`.

**Unanswerable questions:** correct if the answer contains an abstention phrase (for example
"not mentioned", "does not provide", "I don't know", "not found") **and** every amount it states
also appears in the retrieved chunks. Numbers grounded in the context are allowed (e.g. the 29%
Xbox hardware decline). An invented figure makes the answer wrong.

**Retrieval recall@k** (numeric and text only): a hit if any of the k retrieved chunks contains the
normalized gold quote (text) or the gold value as printed in the filing, e.g. `478,834` (numeric).
A quote that is split across two chunks counts as a miss.

**False abstention:** answerable questions whose answer contains an abstention phrase are counted
separately (they are also graded normally).
"""

ABSTAIN_RE = re.compile(
    r"\b(not (?:\w+ )?(?:provided|mentioned|disclosed|specified|stated|available|included|found|given|"
    r"reported|contained|listed)|(?:does|do|did)(?: not|n't) (?:\w+ )?(?:provide|mention|disclose|specify|"
    r"state|include|contain|give|report|have|list)|no (?:specific |explicit )?(?:information|mention|data|"
    r"figure|figures|guidance|details?|indication)|(?:cannot|can't|can not|unable to) (?:\w+ )?(?:find|"
    r"determine|answer|provide|say|tell)|i don't know|i do not know|there is no)\b",
    re.IGNORECASE,
)

_SCALES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6,
           "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}
_AMOUNT_RE = re.compile(
    r"(?P<dollar>\$\s*)?(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<scale>thousand|million|billion|trillion|"
    r"bn|mn|tn|[kmbt])?\b(?P<pct>\s*%| percent)?",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("&", " and ")
    t = re.sub(r"[-‐-―]", " ", t)
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = re.sub(r"(\d)\s*(?:bn|b)\b", r"\1 billion", t)
    t = re.sub(r"(\d)\s*(?:mn|m)\b", r"\1 million", t)
    t = re.sub(r"(\d)\s*(?:tn|t)\b", r"\1 trillion", t)
    return re.sub(r"\s+", " ", t).strip()


def term_present(term: str, text_norm: str) -> bool:
    t = normalize(term)
    right = r"\b" if (t[-1:].isdigit() or len(t) <= 3) else ""
    return re.search(r"(?<!\w)" + re.escape(t) + right, text_norm) is not None


def extract_amounts(answer: str, eps: bool = False) -> List[List[float]]:
    """Return candidate amounts in order; each is a list of plausible readings."""
    out = []
    for m in _AMOUNT_RE.finditer(answer):
        if m.group("pct"):
            continue
        num = float(m.group("num").replace(",", ""))
        scale = (m.group("scale") or "").lower()
        has_dollar = bool(m.group("dollar"))
        grouped = "," in m.group("num")  # table style, e.g. 478,834
        if not (has_dollar or scale or grouped or (eps and "." in m.group("num"))):
            continue
        if not scale and not has_dollar and 1900 <= num <= 2100:
            continue  # a year
        if scale:
            out.append([num * _SCALES[scale]])
        else:
            out.append([num, num * 1e6])
    return out


def grade_numeric(item: dict, answer: str) -> Dict:
    gold = float(item["value"])
    amounts = extract_amounts(answer, eps=item["unit"] == "USD/shares")

    def close(readings):
        return any(abs(r - gold) <= 0.01 * abs(gold) for r in readings)

    if not amounts:
        return {"correct": False, "reason": "no amount found in answer"}
    if close(amounts[0]):
        return {"correct": True, "reason": f"first amount within 1% of {gold:,.2f}"}
    if any(close(a) for a in amounts[1:]):
        return {"correct": False, "reason": "gold not first: gold value appears later in the answer"}
    return {"correct": False, "reason": f"first amount {amounts[0][0]:,.2f} not within 1% of {gold:,.2f}"}


def grade_text(item: dict, answer: str) -> Dict:
    a = normalize(answer)
    missing = []
    for term in item["key_terms"]:
        options = [term] + item.get("aliases", {}).get(term, [])
        if not any(term_present(o, a) for o in options):
            missing.append(term)
    if missing:
        return {"correct": False, "reason": f"missing key terms: {missing}"}
    return {"correct": True, "reason": "all key terms present"}


def grade_unanswerable(item: dict, answer: str, sources: List[dict]) -> Dict:
    if not ABSTAIN_RE.search(answer):
        return {"correct": False, "reason": "no abstention phrase: answered as if the filing had it"}
    context = normalize(" ".join(s["text"] for s in sources))
    invented = []
    for m in _AMOUNT_RE.finditer(answer):
        if m.group("pct") or not (m.group("dollar") or m.group("scale")):
            continue
        num = m.group("num").replace(",", "")
        if not re.search(r"(?<![\d.])" + re.escape(num) + r"(?![\d])", context):
            invented.append(m.group(0).strip())
    if invented:
        return {"correct": False, "reason": f"abstained but stated amounts not in context: {invented}"}
    return {"correct": True, "reason": "abstained without inventing figures"}


def retrieval_hit(item: dict, sources: List[dict]) -> Optional[bool]:
    if item["type"] == "text":
        q = normalize(item["quote"])
        return any(q in normalize(s["text"]) for s in sources)
    if item["type"] == "numeric":
        form = re.escape(item["filing_text_form"])
        return any(re.search(r"(?<![\d,.])" + form + r"(?![\d]|,\d)", s["text"]) for s in sources)
    return None


def grade(item: dict, answer: str, sources: List[dict]) -> Dict:
    if item["type"] == "numeric":
        verdict = grade_numeric(item, answer)
    elif item["type"] == "text":
        verdict = grade_text(item, answer)
    else:
        verdict = grade_unanswerable(item, answer, sources)
    verdict["retrieval_hit"] = retrieval_hit(item, sources)
    verdict["abstained"] = bool(ABSTAIN_RE.search(answer))
    return verdict


# ---------------------------------------------------------------- running


def load_questions(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(questions_path: str, out_dir: str = "eval/results", prompt: str = "default",
        limit: Optional[int] = None, model: str = "llama3.1", embed_model: str = "nomic-embed-text",
        k: int = 5, filings_dir: str = "data/filings") -> Path:
    """Run every question through RAGAgent and write <timestamp>.jsonl. Returns its path."""
    from fingpt_agents.agents.rag_agent import RAGAgent
    from fingpt_agents.utils.logger_utils import logger

    questions = load_questions(questions_path)[:limit]
    agents: Dict[tuple, RAGAgent] = {}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = Path(out_dir) / f"{stamp}-{prompt}.jsonl"
    config = {"model": model, "embed_model": embed_model, "k": k, "prompt": prompt,
              "questions": questions_path, "started": stamp}

    with open(out_path, "w", encoding="utf-8") as f:
        for i, item in enumerate(questions, 1):
            key = (item["ticker"], item["fiscal_year"])
            if key not in agents:
                agents[key] = RAGAgent(filings_dir=filings_dir, ticker=key[0], year=key[1], model=model,
                                       embed_model=embed_model, k=k, prompt=prompt)
            t0 = time.perf_counter()
            out = agents[key].ask(item["question"])
            latency = time.perf_counter() - t0
            verdict = grade(item, out["answer"], out["sources"])
            record = {"id": item["id"], "type": item["type"], "ticker": item["ticker"],
                      "question": item["question"], "answer": out["answer"], **verdict,
                      "latency_s": round(latency, 2), "sources": out["sources"], "gold": item,
                      "config": config}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            mark = "OK " if verdict["correct"] else "BAD"
            progress = f"{i}/{len(questions)} {mark} {item['id']} ({latency:.1f}s)"
            logger.info(f"[EVAL] {progress} {verdict['reason']}")
    return out_path


# ---------------------------------------------------------------- summarizing


def load_results(path) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def metrics(results: List[dict]) -> Dict:
    def rate(rows):
        return (sum(r["correct"] for r in rows), len(rows))

    by_type = {t: [r for r in results if r["type"] == t] for t in ("numeric", "text", "unanswerable")}
    answerable = by_type["numeric"] + by_type["text"]
    lat = sorted(r["latency_s"] for r in results)
    return {
        "n": len(results),
        "numeric": rate(by_type["numeric"]),
        "text": rate(by_type["text"]),
        "unanswerable": rate(by_type["unanswerable"]),
        "recall": (sum(bool(r["retrieval_hit"]) for r in answerable), len(answerable)),
        "false_abstain": (sum(r["abstained"] for r in answerable), len(answerable)),
        "acc_hit": rate([r for r in answerable if r["retrieval_hit"]]),
        "acc_miss": rate([r for r in answerable if not r["retrieval_hit"]]),
        "by_ticker": {t: rate([r for r in answerable if r["ticker"] == t])
                      for t in sorted({r["ticker"] for r in results})},
        "latency_mean": statistics.mean(lat) if lat else 0,
        "latency_median": statistics.median(lat) if lat else 0,
        "latency_p90": lat[int(0.9 * (len(lat) - 1))] if lat else 0,
    }


def pct(pair) -> str:
    c, n = pair
    return f"{c}/{n} ({100 * c / n:.0f}%)" if n else "n/a"


def expected_answer(gold: dict) -> str:
    if gold["type"] == "numeric":
        return (f"{gold['value']:,} {gold['unit']} (us-gaap:{gold['xbrl_tag']}, "
                f"shown as `{gold['filing_text_form']}` in the filing)")
    if gold["type"] == "text":
        return f"\"{gold['quote']}\" (key terms: {gold['key_terms']})"
    return f"abstain. {gold['why_absent']}"


def one_line(text: str, n: int = 240) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def write_summary(result_paths: List[str], out_path: str = "eval/results/summary.md",
                  grader_check: Optional[str] = None) -> str:
    runs = [(Path(p).name, load_results(p)) for p in result_paths]
    lines = ["# Evaluation summary", ""]
    cfg = runs[-1][1][0]["config"]
    lines += [f"Model `{cfg['model']}` (temperature 0, num_ctx 8192), embeddings `{cfg['embed_model']}`, "
              f"k={cfg['k']}, chunk size 2000 / overlap 200. Gold set: `{cfg['questions']}`.", ""]

    lines += ["## Results", "", "| Metric | " + " | ".join(f"`{name}` (prompt: {r[0]['config']['prompt']})"
                                                       for name, r in runs) + " |",
              "|---|" + "---|" * len(runs)]
    ms = [metrics(r) for _, r in runs]
    rows = [("Numeric accuracy (within 1%)", lambda m: pct(m["numeric"])),
            ("Text accuracy (key terms)", lambda m: pct(m["text"])),
            ("Unanswerable: correct abstentions", lambda m: pct(m["unanswerable"])),
            ("Retrieval recall@k (numeric + text)", lambda m: pct(m["recall"])),
            ("False abstentions on answerable", lambda m: pct(m["false_abstain"])),
            ("Answerable accuracy when retrieval hit", lambda m: pct(m["acc_hit"])),
            ("Answerable accuracy when retrieval missed", lambda m: pct(m["acc_miss"])),
            ("Latency mean / median / p90 (s)",
             lambda m: f"{m['latency_mean']:.1f} / {m['latency_median']:.1f} / {m['latency_p90']:.1f}")]
    for label, fn in rows:
        lines.append(f"| {label} | " + " | ".join(fn(m) for m in ms) + " |")
    for t in ms[-1]["by_ticker"]:
        lines.append(f"| Answerable accuracy, {t} | " + " | ".join(pct(m["by_ticker"][t]) for m in ms) + " |")
    lines.append("")

    final_name, final = runs[-1]
    if len(runs) == 1 and final[0]["config"]["prompt"] == "default":
        lines += ["Only the stock RetrievalQA prompt was run. The plan allowed one abstention-prompt change "
                  "(\"strict\") only if abstention on unanswerable questions was poor; it was not, so the "
                  "prompt was never changed or tuned on these questions. No LLM judge was used.", ""]
    hard = [r for r in final if r["gold"].get("difficulty") == "hard"]
    for r in hard:
        lines += [f"Hard case `{r['id']}` (tagged hard): {'correct' if r['correct'] else 'wrong'}. "
                  f"Note: {r['gold'].get('grading_note', '')}", ""]

    if grader_check and Path(grader_check).exists():
        gc = json.loads(Path(grader_check).read_text(encoding="utf-8"))
        lines += ["## Grader check by hand", "",
                  f"The grader agreed with a hand check on {gc['agree']} of {gc['n']} sampled answers "
                  f"(seed {gc['seed']}, run `{gc['run']}`). {gc.get('note', '')}", ""]

    lines += ["## Grading rules", "", RULES, "### Key-term aliases", ""]
    aliased = [r["gold"] for r in final if r["type"] == "text" and r["gold"].get("aliases")]
    for g in aliased:
        for term, alts in g["aliases"].items():
            lines.append(f"- `{g['id']}`: `{term}` also accepts {', '.join(f'`{a}`' for a in alts)}")
    lines += ["", "Known gold-set caveats: `AAPL-text-04` and `AAPL-text-05` are drawn from the same "
              "paragraph; Item section labels in the gold set are approximate (nearest preceding "
              "'Item N' line in the extracted text).", ""]

    lines += [f"## Failures in final run `{final_name}`", ""]
    for r in [r for r in final if not r["correct"]]:
        lines += [f"### {r['id']} ({r['type']}{', hard' if r['gold'].get('difficulty') == 'hard' else ''})",
                  "", f"- **Question:** {r['question']}",
                  f"- **Expected:** {expected_answer(r['gold'])}",
                  f"- **Model answer:** {one_line(r['answer'], 600)}",
                  f"- **Grader reason:** {r['reason']}",
                  f"- **Retrieval hit:** {r['retrieval_hit']}",
                  "- **Retrieved sources:**"]
        for s in r["sources"]:
            lines.append(f"  - `{s.get('source')}` @ char {s.get('start')}: {one_line(s['text'], 160)}")
        lines.append("")

    Path(out_path).write_text("\n".join(lines), encoding="utf-8")
    return out_path
