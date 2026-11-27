"""Export a labeling sheet (CSV) that opens in Excel / WPS / Numbers.

One row per review, N slots for gold signals. The cells are **pre-filled with the
model's current guesses**, so the common case is "nothing to do": if a guess is
right, leave it; if it is wrong, fix it; if it is nonsense, clear the row. That
turns 10 minutes of typing per 50 reviews into 3 minutes of reading.

    python scripts/make_label_sheet.py --limit 60 --out data/gold/label_sheet.csv

Three slots by default because that covers ~93% of reviews in practice. A review
with more real problems than slots will be under-labelled, which makes the model
look *worse* than it is, never better - the safe direction for an evaluation.

Anchoring warning: pre-filled cells bias you. Always label a **blind** subset
(``--blind``) without suggestions and compute kappa on that, or the agreement
number is measuring how much you trusted the model, not how good the schema is.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oppintel import storage  # noqa: E402

SLOT_FIELDS = ("type", "category", "severity", "evidence")


def columns(slots: int) -> list[str]:
    cols = ["review_id", "product", "rating", "text"]
    for index in range(1, slots + 1):
        cols.extend(f"s{index}_{field}" for field in SLOT_FIELDS)
    cols.append("note")
    return cols


def flatten(text: str) -> str:
    return " ".join(text.split())


def _read_sheet_ids(path: Path):
    """Read review_ids from a sheet, tolerating whatever encoding Excel saved."""

    import csv
    import io

    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gbk", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return []
    first = text.splitlines()[0] if text else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delimiter))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", default=str(ROOT / "data/out/deepseek/reviews.jsonl"))
    parser.add_argument("--pred", default=str(ROOT / "data/out/deepseek/predictions.jsonl"))
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--slots", type=int, default=3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--blind", action="store_true", help="leave gold cells empty")
    parser.add_argument(
        "--exclude",
        default="",
        help="a previous sheet whose review_ids must not be sampled again (keeps sets disjoint)",
    )
    parser.add_argument("--out", default=str(ROOT / "data/gold/label_sheet.csv"))
    args = parser.parse_args()

    reviews = storage.read_reviews(args.reviews)
    predictions = storage.read_extractions(args.pred)

    # Sample from reviews that the model actually predicted. Otherwise a gold
    # row can point at a review no run covers, coverage drops below 100% and
    # every score is computed on a smaller set than you think.
    review_ids = sorted(set(reviews) & set(predictions)) if predictions else sorted(reviews)
    if args.exclude:
        excluded = {
            row.get("review_id", "").strip()
            for row in _read_sheet_ids(Path(args.exclude))
        }
        review_ids = [rid for rid in review_ids if rid not in excluded]
    if not review_ids:
        print(f"[labels] no overlap between {args.reviews} and {args.pred}")
        return 1
    random.Random(args.seed).shuffle(review_ids)
    chosen = review_ids[: args.limit]

    fieldnames = columns(args.slots)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    truncated = 0
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for review_id in chosen:
            review = reviews[review_id]
            row = {column: "" for column in fieldnames}
            row.update(
                {
                    "review_id": review_id,
                    "product": review.product,
                    "rating": "" if review.rating is None else review.rating,
                    "text": flatten(review.text),
                }
            )
            if not args.blind:
                signals = predictions[review_id].signals if review_id in predictions else []
                if len(signals) > args.slots:
                    truncated += 1
                for index, signal in enumerate(signals[: args.slots], start=1):
                    row[f"s{index}_type"] = signal.type.value
                    row[f"s{index}_category"] = signal.category.value
                    row[f"s{index}_severity"] = signal.severity
                    row[f"s{index}_evidence"] = flatten(signal.evidence_span)
            writer.writerow(row)

    print(f"[labels] {len(chosen)} rows x {args.slots} slots -> {out}")
    if truncated:
        print(f"[labels] note: {truncated} review(s) had more than {args.slots} signals and were cut")
    print("[labels] fill the s1_*/s2_* cells from the text, then run scripts/import_labels.py")
    if not args.blind:
        print("[labels] cells are pre-filled with model guesses: keep / fix / clear")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
