"""Span validation: turn "trust me" into a boolean.

The model is asked for a verbatim quote. We never ask it for character offsets,
because models count characters badly and a wrong offset is harder to debug than
a missing one. Offsets are derived here by searching the source text, which also
gives us the cheapest possible hallucination detector: if the quote is not in the
review, the signal is unsupported.

Three match levels, recorded on the signal so the report can show how much slack
the model needs:

* ``exact``                  - character for character
* ``case_insensitive``       - only capitalisation differs
* ``whitespace_normalized``  - line breaks or double spaces differ

Anything else is a hallucination and is counted as such.
"""

from __future__ import annotations

import re
from typing import Iterable

from .schema import Extraction, Review, Signal

MATCH_LEVELS = ("exact", "case_insensitive", "whitespace_normalized")


def locate_span(text: str, span: str) -> tuple[int, int, str] | None:
    """Find ``span`` in ``text``; return ``(start, end, level)`` or ``None``."""

    if not span:
        return None

    start = text.find(span)
    if start >= 0:
        return start, start + len(span), "exact"

    lowered_text = text.lower()
    lowered_span = span.lower()
    start = lowered_text.find(lowered_span)
    if start >= 0:
        return start, start + len(span), "case_insensitive"

    # Map whitespace-free positions back to original indices so a quote that
    # differs only by line wrapping still resolves.
    index_map = [(i, ch) for i, ch in enumerate(text) if not ch.isspace()]
    if not index_map:
        return None
    squeezed_text = "".join(ch for _, ch in index_map).lower()
    squeezed_span = re.sub(r"\s+", "", span).lower()
    if not squeezed_span:
        return None
    pos = squeezed_text.find(squeezed_span)
    if pos < 0:
        return None
    start = index_map[pos][0]
    end = index_map[pos + len(squeezed_span) - 1][0] + 1
    return start, end, "whitespace_normalized"


def attach_offsets(signal: Signal, text: str) -> Signal:
    """Fill in ``char_start``/``char_end`` or leave them ``None`` when unsupported."""

    found = locate_span(text, signal.evidence_span)
    if found is None:
        signal.char_start = None
        signal.char_end = None
        signal.span_match = None
        return signal
    signal.char_start, signal.char_end, signal.span_match = found
    return signal


def validate_extraction(extraction: Extraction, review: Review) -> Extraction:
    for signal in extraction.signals:
        attach_offsets(signal, review.text)
    if extraction.signals and not extraction.has_opportunity:
        # Signals contradict the stage-1 verdict. The signals are the more
        # specific evidence, so trust them and record the disagreement instead of
        # silently dropping work we already paid for.
        extraction.has_opportunity = True
        extraction.stage1_reason = (extraction.stage1_reason + " | repaired: signals present").strip(" |")
    return extraction


def duplicate_spans(signals: Iterable[Signal]) -> list[str]:
    """Spans reused across two signals usually mean one issue was split in two."""

    seen: dict[str, int] = {}
    for signal in signals:
        if signal.char_start is None:
            continue
        key = f"{signal.char_start}:{signal.char_end}"
        seen[key] = seen.get(key, 0) + 1
    return [key for key, count in seen.items() if count > 1]
