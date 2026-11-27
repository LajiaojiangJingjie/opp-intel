"""Dataset loaders.

Loaders are deliberately dumb: read a line, map it to :class:`Review`, yield. All
cleaning happens downstream, so a new data source only needs a field mapping here
and nothing else in the pipeline changes.

Supported out of the box:

* Amazon Reviews 2023 (McAuley Lab) - ``rating``, ``title``, ``text``, ``asin``,
  ``parent_asin``, ``user_id``, ``timestamp``, one JSON object per line, plain or
  gzipped.
* Amazon Reviews 2018 - ``overall``, ``reviewText``, ``summary``, ``asin``,
  ``reviewerID``, ``unixReviewTime``.
* Any jsonl with ``review_id`` / ``product`` / ``text`` (+ optional ``rating``).

Download the real data (a few GB per category) from the McAuley Lab site, slice
one category, and point ``--input`` at it. Do not scrape to get review text: the
public dataset is bigger, licensed, and reproducible, which is what an evaluation
needs anyway.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

from ..schema import Review


def _open(path: str | Path):
    path = str(path)
    opener = gzip.open if path.endswith(".gz") else open
    # utf-8-sig: exports round-tripped through Excel or Notepad often carry a BOM,
    # which would otherwise break the first line's json.loads and silently drop it.
    return opener(path, "rt", encoding="utf-8-sig", errors="replace")


def _normalise_for_compare(text: str) -> str:
    return " ".join(str(text).lower().split())


def combine_title_body(title: str, body: str) -> str:
    """Join a review title to its body without repeating it.

    Amazon exports frequently use the first body sentence as the title. Naively
    prefixing it doubles that sentence, which costs tokens and - observed in
    practice - makes the model count one complaint twice.
    """

    title = (title or "").strip()
    body = (body or "").strip()
    if not title:
        return body
    if not body:
        return title
    if _normalise_for_compare(body).startswith(_normalise_for_compare(title).rstrip(".!? ")):
        return body
    return f"{title}. {body}"


def _short_hash(*parts: Any) -> str:
    blob = "|".join(str(part) for part in parts)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def _to_review(obj: dict[str, Any], index: int, source: str) -> Review | None:
    # Amazon 2023
    if "text" in obj and ("parent_asin" in obj or "asin" in obj):
        asin = obj.get("parent_asin") or obj.get("asin") or "unknown"
        body = obj.get("text") or ""
        title = obj.get("title") or ""
        text = combine_title_body(title, body)
        return Review(
            review_id=str(obj.get("review_id") or _short_hash(asin, obj.get("user_id"), index)),
            product=str(asin),
            text=text,
            rating=_as_float(obj.get("rating")),
            source=source,
        )

    # Amazon 2018
    if "reviewText" in obj:
        asin = obj.get("asin") or "unknown"
        title = obj.get("summary") or ""
        body = obj.get("reviewText") or ""
        text = combine_title_body(title, body)
        return Review(
            review_id=str(obj.get("review_id") or _short_hash(asin, obj.get("reviewerID"), index)),
            product=str(asin),
            text=text,
            rating=_as_float(obj.get("overall")),
            source=source,
        )

    # Generic
    if "text" in obj and ("review_id" in obj or "product" in obj):
        return Review(
            review_id=str(obj.get("review_id") or _short_hash(obj.get("product"), index)),
            product=str(obj.get("product") or "unknown"),
            text=str(obj.get("text") or ""),
            rating=_as_float(obj.get("rating")),
            source=source,
        )

    return None


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_reviews(
    path: str | Path,
    *,
    limit: int | None = None,
    min_chars: int = 40,
    max_chars: int = 6000,
) -> Iterator[Review]:
    """Stream reviews from a jsonl file, auto-detecting the source format."""

    source = Path(path).name
    emitted = 0
    with _open(path) as handle:
        for index, line in enumerate(handle):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            review = _to_review(obj, index, source)
            if review is None:
                continue
            if not (min_chars <= len(review.text) <= max_chars):
                continue
            yield review
            emitted += 1
            if limit is not None and emitted >= limit:
                return


def load_generic_jsonl(path: str | Path, *, limit: int | None = None) -> Iterator[Review]:
    return load_reviews(path, limit=limit)
