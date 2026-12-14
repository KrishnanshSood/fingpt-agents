"""Run the gold eval set through the real pipeline. Same as `fingpt eval`.

    python eval/run_eval.py                       # baseline prompt
    python eval/run_eval.py --prompt strict --compare eval/results/<baseline>.jsonl
"""

import sys

from fingpt_agents.cli import main

if __name__ == "__main__":
    sys.exit(main(["eval", *sys.argv[1:]]))
