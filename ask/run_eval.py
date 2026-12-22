"""Score the "ask the warehouse" tool against ask/eval_questions.yaml.

For each question:
  * run the hand-written gold SQL to get the expected result
  * ask Claude, run its SQL, and compare results (ask/scoring.py)
  * for questions marked expect_unanswerable, pass only if the model declines

Prints one line per question and the overall accuracy, and saves details to
ask/results/eval_<timestamp>.json (git-ignored).

Usage:
    export ANTHROPIC_API_KEY=...
    uv run python -m ask.run_eval              # all questions
    uv run python -m ask.run_eval --only q03   # questions whose id starts with q03
Needs the full warehouse (make pipeline), not the CI sample.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

from ask.ask_warehouse import MODEL, WarehouseAsker
from ask.scoring import results_match
from ask.sql_guard import validate

EVAL_FILE = Path(__file__).parent / "eval_questions.yaml"
RESULTS_DIR = Path(__file__).parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="run only questions whose id starts with this prefix")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set. Export it (or put it in .env and `set -a; source .env`).")

    items = yaml.safe_load(EVAL_FILE.read_text())
    if args.only:
        items = [i for i in items if i["id"].startswith(args.only)]

    asker = WarehouseAsker()
    results = []
    started = time.time()
    for item in items:
        ans = asker.ask(item["question"])
        if item.get("expect_unanswerable"):
            passed = ans.declined  # a failed API call also has no SQL, but is not a pass
            expected_preview = "(should decline)"
        else:
            gold_cur = asker.con.execute(validate(item["gold_sql"], asker.allowed_tables))
            gold_rows = gold_cur.fetchall()
            gold_cols = [d[0] for d in gold_cur.description]
            passed = ans.error is None and results_match(gold_cols, gold_rows, ans.columns, ans.rows)
            expected_preview = str(gold_rows[:3])
        results.append(
            {
                "id": item["id"],
                "question": item["question"],
                "passed": passed,
                "expected_preview": expected_preview,
                "model_sql": ans.sql,
                "model_rows_preview": str(ans.rows[:3]),
                "error": ans.error,
                "attempts": ans.attempts,
                "input_tokens": ans.input_tokens,
                "cache_write_tokens": ans.cache_write_tokens,
                "cache_read_tokens": ans.cache_read_tokens,
                "output_tokens": ans.output_tokens,
            }
        )
        mark = "PASS" if passed else "FAIL"
        print(f"[{mark}] {item['id']}: {item['question']}")
        if not passed:
            print(f"        expected: {expected_preview}")
            print(f"        got:      {str(ans.rows[:3]) if ans.sql else '(no SQL)'}  {ans.error or ''}")

    n_pass = sum(r["passed"] for r in results)
    tokens_in = sum(r["input_tokens"] for r in results)
    cache_write = sum(r["cache_write_tokens"] for r in results)
    cache_read = sum(r["cache_read_tokens"] for r in results)
    tokens_out = sum(r["output_tokens"] for r in results)
    print(
        f"\nScore: {n_pass}/{len(results)} = {n_pass / len(results):.0%} execution accuracy "
        f"(model {MODEL}, {time.time() - started:.0f}s, "
        f"tokens: {tokens_in:,} input, {cache_write:,} cache write, {cache_read:,} cache read, {tokens_out:,} output)"
    )

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"model": MODEL, "score": n_pass / len(results), "results": results}, indent=2, default=str))
    print(f"Details saved to {out.relative_to(Path.cwd()) if out.is_relative_to(Path.cwd()) else out}")


if __name__ == "__main__":
    main()
