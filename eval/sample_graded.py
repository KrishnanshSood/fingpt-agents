"""Print a seeded, stratified sample of graded answers for checking the grader by hand.

    python eval/sample_graded.py eval/results/<run>.jsonl            # 4 numeric, 4 text, 2 unanswerable
    python eval/sample_graded.py eval/results/<run>.jsonl --seed 1

Record the outcome in eval/results/grader_check.json as
{"run": "<run>.jsonl", "seed": 0, "n": 10, "agree": <count>, "note": "..."}
and `fingpt eval --summarize <run>.jsonl` adds it to summary.md.
"""

import argparse
import json
import random
import re
import sys

PER_TYPE = {"numeric": 4, "text": 4, "unanswerable": 2}


def short(text: str, n: int = 400) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    with open(args.run, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    rng = random.Random(args.seed)
    sample = []
    for qtype, n in PER_TYPE.items():
        pool = [r for r in rows if r["type"] == qtype]
        sample += rng.sample(pool, min(n, len(pool)))

    for i, r in enumerate(sample, 1):
        g = r["gold"]
        if r["type"] == "numeric":
            expected = f"{g['value']:,} {g['unit']} (shown as {g['filing_text_form']} in the filing)"
        elif r["type"] == "text":
            expected = f"key terms {g['key_terms']} aliases {g.get('aliases') or {}}"
        else:
            expected = "abstain"
            if g.get("difficulty") == "hard":
                expected += f" [hard] {g.get('grading_note', '')}"
        print(f"\n{i}. [{r['id']}] {r['question']}")
        print(f"   expected: {expected}")
        print(f"   answer:   {short(r['answer'])}")
        print(f"   verdict:  {'CORRECT' if r['correct'] else 'WRONG'} ({r['reason']}); "
              f"retrieval hit: {r['retrieval_hit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
