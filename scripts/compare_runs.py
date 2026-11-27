"""Score several prediction files against one gold set and print one table.

This is the file the resume number comes from. Every row is a real experiment:

    python scripts/compare_runs.py --gold data/gold/gold_v1.jsonl \
        --reviews data/out/real/reviews.jsonl \
        --run baseline=data/out/base/predictions.jsonl \
        --run zero-shot=data/out/zero/predictions.jsonl \
        --run few-shot=data/out/few/predictions.jsonl

Writes reports/comparison.md and prints the same table.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oppintel import storage  # noqa: E402
from oppintel.config import Settings  # noqa: E402
from oppintel.evaluation.metrics import evaluate_all  # noqa: E402

COLUMNS = ["run", "model", "n", "gate F1", "detection F1", "det P", "det R", "macro F1",
           "span EM", "span tokF1", "unsupported", "$/1k"]


def parse_run(spec: str) -> tuple[str, Path]:
    if "=" not in spec:
        raise argparse.ArgumentTypeError(f"--run expects name=path, got {spec!r}")
    name, path = spec.split("=", 1)
    return name.strip(), Path(path.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", required=True)
    parser.add_argument("--reviews", required=True)
    parser.add_argument("--run", action="append", required=True, type=parse_run)
    parser.add_argument("--out", default=str(ROOT / "reports/comparison.md"))
    args = parser.parse_args()

    reviews = storage.read_reviews(args.reviews)
    gold, problems = storage.load_gold(args.gold, reviews)
    prices = Settings.from_env()
    if problems:
        print(f"[compare] {len(problems)} gold problem(s); scores will be affected")
        for problem in problems[:5]:
            print(f"  - {problem}")

    rows = []
    for name, path in args.run:
        pred = storage.read_extractions(path)
        if not pred:
            print(f"[compare] {name}: no predictions at {path}")
            continue
        result = evaluate_all(gold, pred)
        model = next((e.model for e in pred.values() if e.model), "unknown")
        # Recompute the unit cost from tokens instead of trusting the recorded
        # cost_usd: a re-run that hits the prompt cache pays nothing but still
        # costs the same per review, and the raw column would hide that.
        prompt_tokens = sum(e.prompt_tokens for e in pred.values())
        completion_tokens = sum(e.completion_tokens for e in pred.values())
        unit_cost = prices.cost_usd(prompt_tokens, completion_tokens) / max(1, len(pred)) * 1000
        if model.startswith(("heuristic", "tfidf")):
            # Local methods: the keyword rules and the TF-IDF model train and run
            # on this machine, so their token counts are only a size proxy.
            unit_cost = 0.0
        rows.append(
            {
                "run": name,
                "model": model,
                "n": result["gate"]["n"],
                "gate F1": f"{result['gate']['f1']:.3f}",
                "detection F1": f"{result['detection']['f1']:.3f}",
                "det P": f"{result['detection']['precision']:.3f}",
                "det R": f"{result['detection']['recall']:.3f}",
                "macro F1": f"{result['macro_f1']:.3f}",
                "span EM": f"{result['span']['exact_match']:.3f}",
                "span tokF1": f"{result['span']['token_f1']:.3f}",
                "unsupported": f"{result['reliability']['unsupported_signal_rate']:.3f}",
                "$/1k": f"${unit_cost:.4f}",
            }
        )

    if not rows:
        print("[compare] nothing to compare")
        return 1

    header = "| " + " | ".join(COLUMNS) + " |"
    divider = "|" + "|".join("---" for _ in COLUMNS) + "|"
    lines = [header, divider]
    for row in rows:
        lines.append("| " + " | ".join(str(row[column]) for column in COLUMNS) + " |")
    table = "\n".join(lines)

    footnote = (
        "\n\n> `$/1k` is recomputed from tokens at the configured unit prices, so a run "
        "that hit the prompt cache still shows its true per-review cost.\n"
    )

    print()
    print(table)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "# Run comparison\n\n"
        f"gold: `{args.gold}` · reviews: `{args.reviews}`\n\n{table}{footnote}\n",
        encoding="utf-8",
    )
    print(f"\n[compare] -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
