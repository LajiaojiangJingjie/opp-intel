"""Reading and writing the pipeline's own file formats."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Iterator

from .schema import Extraction, Review, extraction_from_dict, signal_from_dict
from .validate import attach_offsets


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


def append_jsonl(path: str | Path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def iter_jsonl(path: str | Path) -> Iterator[dict]:
    path = Path(path)
    if not path.exists():
        return
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def read_extractions(path: str | Path) -> dict[str, Extraction]:
    result: dict[str, Extraction] = {}
    for obj in iter_jsonl(path):
        try:
            extraction = extraction_from_dict(obj)
        except (KeyError, ValueError):
            continue
        result[extraction.review_id] = extraction
    return result


def read_reviews(path: str | Path) -> dict[str, Review]:
    """Read reviews written by the sampler (``review_id``, ``product``, ``text``)."""

    result: dict[str, Review] = {}
    for obj in iter_jsonl(path):
        review_id = obj.get("review_id")
        if not review_id:
            continue
        result[str(review_id)] = Review(
            review_id=str(review_id),
            product=str(obj.get("product", "unknown")),
            text=str(obj.get("text", "")),
            rating=obj.get("rating"),
            source=str(obj.get("source", "unknown")),
        )
    return result


def load_gold(
    path: str | Path, reviews: dict[str, Review]
) -> tuple[dict[str, Extraction], list[str]]:
    """Load human labels and verify every gold span against its source text.

    A gold span that is not a verbatim substring of the review is an annotation
    bug, not a model error. Catching it here keeps a typo from silently costing
    the model recall it actually earned.
    """

    gold: dict[str, Extraction] = {}
    problems: list[str] = []

    for obj in iter_jsonl(path):
        review_id = str(obj.get("review_id", ""))
        if not review_id:
            continue
        raw_signals = obj.get("signals") or []
        signals = []
        for index, item in enumerate(raw_signals):
            try:
                signal = signal_from_dict(item)
            except ValueError as exc:
                problems.append(f"{review_id}#{index}: {exc}")
                continue
            review = reviews.get(review_id)
            if review is not None:
                attach_offsets(signal, review.text)
                if not signal.span_verified:
                    problems.append(
                        f"{review_id}#{index}: gold span not found in source: "
                        f"{signal.evidence_span!r}"
                    )
            signals.append(signal)

        gold[review_id] = Extraction(
            review_id=review_id,
            has_opportunity=bool(obj.get("has_opportunity", bool(signals))),
            signals=signals,
            stage1_reason=str(obj.get("note", "")),
        )

    return gold, problems
