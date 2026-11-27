"""Cleaning and de-duplication.

Dirty input is the most under-budgeted cost in these projects. Amazon exports
contain HTML entities, duplicated reviews across product variants, and rows whose
entire body is "The media could not be loaded." All three silently inflate
metrics if you leave them in.
"""

from __future__ import annotations

import hashlib
import html
import re
from typing import Iterable, Iterator

from .schema import Review

_TAG_RE = re.compile(r"<[^>]{1,200}>")
_WS_RE = re.compile(r"[ \t\u00a0]+")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\ufeff]")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

# Whole-body boilerplate that survives cleaning and carries no signal.
BOILERPLATE = (
    "the media could not be loaded",
    "add a review",
    "this review was collected as part of a promotion",
    "translated from",
)

MIN_USEFUL_CHARS = 20


def clean_text(raw: str) -> str:
    text = html.unescape(raw or "")
    text = _TAG_RE.sub(" ", text)
    text = _ZERO_WIDTH_RE.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RE.sub(" ", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def is_useless(text: str, min_chars: int = MIN_USEFUL_CHARS) -> bool:
    if len(text) < min_chars:
        return True
    lowered = text.lower()
    if lowered in {"", "-", "n/a"}:
        return True
    return any(marker in lowered for marker in BOILERPLATE) and len(text) < 120


def dedupe_key(text: str) -> str:
    """Hash over lowercased, whitespace-free text so cosmetic edits collapse."""

    squeezed = re.sub(r"\s+", "", text.lower())
    return hashlib.sha1(squeezed.encode("utf-8")).hexdigest()


def truncate(text: str, max_chars: int) -> tuple[str, bool]:
    """Cut to a prefix, never to a middle slice.

    A prefix keeps every character offset valid against the original string, so
    spans validated on the truncated text still point at the right place in the
    source. Any other cut breaks that invariant.
    """

    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    cut = text[:max_chars]
    # Back off to the last sentence or word boundary so the model does not read
    # half a word and start guessing.
    for sep in (". ", "! ", "? ", "\n", " "):
        pos = cut.rfind(sep)
        if pos > max_chars * 0.6:
            cut = cut[: pos + len(sep)]
            break
    return cut.rstrip(), True


def prepare_review(review: Review, *, max_chars: int = 3000) -> Review | None:
    """Clean, truncate and annotate one review. Returns ``None`` if it is useless."""

    cleaned = clean_text(review.text)
    if is_useless(cleaned):
        return None
    truncated_text, truncated = truncate(cleaned, max_chars)
    return Review(
        review_id=review.review_id,
        product=review.product,
        text=truncated_text,
        rating=review.rating,
        source=review.source,
        raw_text=review.raw_text or review.text,
        truncated=truncated,
        meta=dict(review.meta),
    )


def prepare_reviews(
    reviews: Iterable[Review], *, max_chars: int = 3000, verbose: bool = False
) -> list[Review]:
    """Clean, drop useless rows, and collapse duplicates (first occurrence wins)."""

    seen: dict[str, str] = {}
    kept: list[Review] = []
    dropped_empty = 0
    dropped_dupe = 0

    for review in reviews:
        prepared = prepare_review(review, max_chars=max_chars)
        if prepared is None:
            dropped_empty += 1
            continue
        key = dedupe_key(prepared.text)
        if key in seen:
            dropped_dupe += 1
            continue
        seen[key] = prepared.review_id
        kept.append(prepared)

    if verbose:
        print(
            f"[normalize] kept={len(kept)} dropped_empty={dropped_empty} "
            f"dropped_duplicate={dropped_dupe}"
        )
    return kept


def stream_jsonl(path: str) -> Iterator[str]:
    """Read plain or gzipped jsonl without loading the file into memory."""

    import gzip
    import json

    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            yield line
