"""Turn a filled labeling sheet back into a gold jsonl file.

Every evidence quote is checked against the source review before it is accepted.
A quote that cannot be located is reported and dropped, because a gold span that
does not exist in the text would punish the model for a typo in the label.

    python scripts/import_labels.py --sheet data/gold/label_sheet.csv \
        --reviews data/out/real/reviews.jsonl --out data/gold/gold_v1.jsonl
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oppintel import storage  # noqa: E402
from oppintel.schema import SchemaError, signal_from_dict  # noqa: E402
from oppintel.validate import locate_span  # noqa: E402


def read_sheet(path: str) -> tuple[list[dict], str, str]:
    """Read a sheet that Excel may have re-saved.

    Excel on a Chinese Windows writes CSV as GBK without a BOM, and on some
    locales uses ';' as the separator. Both are recoverable, so detect instead
    of insisting on utf-8 and failing with a confusing UnicodeDecodeError.
    """

    raw = Path(path).read_bytes()
    encoding = ""
    text = ""
    for candidate in ("utf-8-sig", "gbk", "cp1252"):
        try:
            text = raw.decode(candidate)
            encoding = candidate
            break
        except UnicodeDecodeError:
            continue
    if not encoding:
        raise SystemExit(f"[import] cannot decode {path}; save it as CSV UTF-8 and retry")

    first_line = text.splitlines()[0] if text else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
    return rows, encoding, delimiter


def parse_severity(raw: str) -> int:
    try:
        return max(1, min(3, int(float(raw))))
    except (TypeError, ValueError):
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", required=True)
    parser.add_argument("--reviews", required=True)
    parser.add_argument("--out", default=str(ROOT / "data/gold/gold_v1.jsonl"))
    args = parser.parse_args()

    reviews = storage.read_reviews(args.reviews)
    sheet_rows, encoding, delimiter = read_sheet(args.sheet)
    print(f"[import] sheet: {len(sheet_rows)} rows, encoding={encoding}, delimiter={delimiter!r}")
    rows = []
    problems: list[str] = []

    for line_number, row in enumerate(sheet_rows, start=2):
            review_id = (row.get("review_id") or "").strip()
            if not review_id:
                continue
            review = reviews.get(review_id)
            if review is None:
                problems.append(f"line {line_number}: review {review_id} not in {args.reviews}")
                continue

            signals = []
            # Slot count is whatever the sheet has, so 2-slot and 4-slot sheets
            # both import without editing this script.
            slot_numbers = sorted(
                {
                    int(key[1:].split("_")[0])
                    for key in row
                    if key and key[0] == "s" and key[1:2].isdigit() and key.endswith("_type")
                }
            )
            for slot in slot_numbers:
                raw_type = (row.get(f"s{slot}_type") or "").strip()
                raw_evidence = (row.get(f"s{slot}_evidence") or "").strip()
                if not raw_type and not raw_evidence:
                    continue
                if not raw_type or not raw_evidence:
                    problems.append(
                        f"{review_id}: slot {slot} has type={raw_type!r} evidence={raw_evidence!r}, "
                        "both are required"
                    )
                    continue
                try:
                    signal = signal_from_dict(
                        {
                            "type": raw_type,
                            "category": (row.get(f"s{slot}_category") or "other").strip(),
                            "summary": "",
                            "evidence_span": raw_evidence,
                            "severity": parse_severity(row.get(f"s{slot}_severity") or ""),
                            "sentiment": "negative",
                        }
                    )
                except SchemaError as exc:
                    problems.append(f"{review_id}: slot {slot}: {exc}")
                    continue

                found = locate_span(review.text, signal.evidence_span)
                if found is None:
                    problems.append(
                        f"{review_id}: slot {slot}: quote not found in source -> {signal.evidence_span!r}"
                    )
                    continue
                signals.append(signal)

            rows.append(
                {
                    "review_id": review_id,
                    "has_opportunity": bool(signals),
                    "signals": [
                        {
                            "type": s.type.value,
                            "category": s.category.value,
                            "summary": s.summary,
                            "evidence_span": s.evidence_span,
                            "severity": s.severity,
                            "sentiment": s.sentiment.value,
                            "competitor": s.competitor,
                        }
                        for s in signals
                    ],
                }
            )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    storage.write_jsonl(out, rows)

    positives = sum(1 for row in rows if row["has_opportunity"])
    total_signals = sum(len(row["signals"]) for row in rows)
    print(f"[import] {len(rows)} reviews, {positives} with signals, {total_signals} signals -> {out}")

    if problems:
        print(f"[import] {len(problems)} problem(s) - fix these or those rows are under-labelled:")
        for problem in problems[:20]:
            print(f"  - {problem}")
        if len(problems) > 20:
            print(f"  ... and {len(problems) - 20} more")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
