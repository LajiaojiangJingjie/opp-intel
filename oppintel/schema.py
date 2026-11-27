"""Typed contract for opportunity signals.

This schema is the agreement between three parties: the prompt, the validator and
the evaluation harness. Keep it closed. Every open-ended field is a field two
annotators will disagree about, and disagreement you cannot measure is noise.

Design notes:

* ``evidence_span`` is the anchor. Every signal must point at characters that
  exist in the source review, otherwise it is a hallucination and the validator
  says so mechanically (see ``validate.py``).
* ``type`` and ``category`` are orthogonal. ``type`` says what kind of signal it
  is, ``category`` says where the problem lives. Collapsing them loses the
  two-dimensional aggregate that makes this "intelligence" instead of "labels".
* ``has_opportunity`` lives at the top level so stage 1 can be scored on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable


class SchemaError(ValueError):
    """Raised when a payload cannot be coerced into the schema."""


class SignalType(str, Enum):
    PAIN_POINT = "pain_point"
    FEATURE_REQUEST = "feature_request"
    COMPETITOR_PRAISE = "competitor_praise"
    SWITCHING_INTENT = "switching_intent"


class Category(str, Enum):
    QUALITY = "quality"
    DURABILITY = "durability"
    BATTERY = "battery"
    SIZING = "sizing"
    SHIPPING = "shipping"
    PACKAGING = "packaging"
    CUSTOMER_SERVICE = "customer_service"
    PRICE = "price"
    SETUP = "setup"
    COMPATIBILITY = "compatibility"
    APP_UX = "app_ux"
    OTHER = "other"


class Sentiment(str, Enum):
    NEGATIVE = "negative"
    MIXED = "mixed"
    NEUTRAL = "neutral"
    POSITIVE = "positive"


CATEGORIES: tuple[str, ...] = tuple(c.value for c in Category)
SIGNAL_TYPES: tuple[str, ...] = tuple(t.value for t in SignalType)
SENTIMENTS: tuple[str, ...] = tuple(s.value for s in Sentiment)

# Models drift. These aliases are cheap insurance: without them a single
# "battery_life" turns into an ``other`` label and silently deflates the metric.
_CATEGORY_ALIASES: dict[str, Category] = {
    "battery_life": Category.BATTERY,
    "battery": Category.BATTERY,
    "charging": Category.BATTERY,
    "power": Category.BATTERY,
    "build_quality": Category.QUALITY,
    "material": Category.QUALITY,
    "defect": Category.QUALITY,
    "reliability": Category.DURABILITY,
    "longevity": Category.DURABILITY,
    "wear": Category.DURABILITY,
    "fit": Category.SIZING,
    "size": Category.SIZING,
    "delivery": Category.SHIPPING,
    "logistics": Category.SHIPPING,
    "shipping_speed": Category.SHIPPING,
    "packaging_quality": Category.PACKAGING,
    "box": Category.PACKAGING,
    "support": Category.CUSTOMER_SERVICE,
    "service": Category.CUSTOMER_SERVICE,
    "warranty": Category.CUSTOMER_SERVICE,
    "returns": Category.CUSTOMER_SERVICE,
    "cost": Category.PRICE,
    "value": Category.PRICE,
    "instructions": Category.SETUP,
    "installation": Category.SETUP,
    "pairing": Category.COMPATIBILITY,
    "fitment": Category.COMPATIBILITY,
    "app": Category.APP_UX,
    "software": Category.APP_UX,
    "usability": Category.APP_UX,
    "design": Category.OTHER,
}

_TYPE_ALIASES: dict[str, SignalType] = {
    "pain": SignalType.PAIN_POINT,
    "problem": SignalType.PAIN_POINT,
    "complaint": SignalType.PAIN_POINT,
    "issue": SignalType.PAIN_POINT,
    "feature": SignalType.FEATURE_REQUEST,
    "request": SignalType.FEATURE_REQUEST,
    "suggestion": SignalType.FEATURE_REQUEST,
    "competitor": SignalType.COMPETITOR_PRAISE,
    "comparison": SignalType.COMPETITOR_PRAISE,
    "switching": SignalType.SWITCHING_INTENT,
    "churn": SignalType.SWITCHING_INTENT,
}

_SENTIMENT_ALIASES: dict[str, Sentiment] = {
    "neg": Sentiment.NEGATIVE,
    "bad": Sentiment.NEGATIVE,
    "positive_review": Sentiment.POSITIVE,
    "pos": Sentiment.POSITIVE,
    "neutral_mixed": Sentiment.MIXED,
}


def _token(raw: Any) -> str:
    return re.sub(r"[\s\-/]+", "_", str(raw).strip().lower())


def coerce_type(raw: Any) -> SignalType:
    tok = _token(raw)
    if tok in SignalType._value2member_map_:
        return SignalType(tok)
    if tok in _TYPE_ALIASES:
        return _TYPE_ALIASES[tok]
    raise SchemaError(f"unknown signal type: {raw!r}")


def coerce_category(raw: Any) -> Category:
    tok = _token(raw)
    if tok in Category._value2member_map_:
        return Category(tok)
    if tok in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[tok]
    # Unknown categories are not dropped: dropping them would hide model drift
    # from the evaluation and inflate precision. They become ``other`` and the
    # report counts how often that happens.
    return Category.OTHER


def coerce_sentiment(raw: Any) -> Sentiment:
    tok = _token(raw)
    if tok in Sentiment._value2member_map_:
        return Sentiment(tok)
    return _SENTIMENT_ALIASES.get(tok, Sentiment.NEGATIVE)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Review:
    """One unit of input. ``text`` is what the model sees and what spans index into."""

    review_id: str
    product: str
    text: str
    rating: float | None = None
    source: str = "unknown"
    raw_text: str = ""
    truncated: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def text_len(self) -> int:
        return len(self.text)


@dataclass
class Signal:
    type: SignalType
    category: Category
    summary: str
    evidence_span: str
    severity: int = 2
    sentiment: Sentiment = Sentiment.NEGATIVE
    competitor: str | None = None
    confidence: float | None = None
    # Filled in by the validator, never by the model: model-produced offsets are
    # wrong often enough to be worse than useless.
    char_start: int | None = None
    char_end: int | None = None
    span_match: str | None = None

    def __post_init__(self) -> None:
        # ``or 2`` would silently turn a legitimate 0 into the default; handle
        # only None as "missing" and let clamp do the rest.
        raw = 2 if self.severity is None else self.severity
        self.severity = int(clamp(float(raw), 1, 3))

    @property
    def span_verified(self) -> bool:
        return self.char_start is not None and self.char_end is not None

    def key(self) -> tuple[str, str]:
        return (self.type.value, self.category.value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "category": self.category.value,
            "summary": self.summary,
            "evidence_span": self.evidence_span,
            "severity": self.severity,
            "sentiment": self.sentiment.value,
            "competitor": self.competitor,
            "confidence": self.confidence,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "span_match": self.span_match,
            "span_verified": self.span_verified,
        }


@dataclass
class Extraction:
    """Everything produced for one review, plus the accounting needed for the report."""

    review_id: str
    has_opportunity: bool = False
    signals: list[Signal] = field(default_factory=list)
    stage1_reason: str = ""
    error: str | None = None
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0

    @property
    def n_signals(self) -> int:
        return len(self.signals)

    @property
    def unverified(self) -> int:
        return sum(1 for s in self.signals if not s.span_verified)

    def keys(self) -> set[tuple[str, str]]:
        return {s.key() for s in self.signals}

    def to_dict(self) -> dict[str, Any]:
        return {
            "review_id": self.review_id,
            "has_opportunity": self.has_opportunity,
            "signals": [s.to_dict() for s in self.signals],
            "stage1_reason": self.stage1_reason,
            "error": self.error,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": round(self.cost_usd, 8),
            "latency_ms": round(self.latency_ms, 1),
            "n_signals": self.n_signals,
            "n_unverified": self.unverified,
        }


def signal_from_dict(data: dict[str, Any]) -> Signal:
    if not isinstance(data, dict):
        raise SchemaError(f"signal must be an object, got {type(data).__name__}")
    missing = [k for k in ("type", "category", "evidence_span") if not data.get(k)]
    if missing:
        raise SchemaError(f"signal missing required field(s): {', '.join(missing)}")
    competitor = data.get("competitor")
    if isinstance(competitor, str) and competitor.strip().lower() in {"", "null", "none", "n/a"}:
        competitor = None
    return Signal(
        type=coerce_type(data["type"]),
        category=coerce_category(data["category"]),
        summary=str(data.get("summary") or data["evidence_span"])[:200],
        evidence_span=str(data["evidence_span"]),
        severity=data.get("severity", 2),
        sentiment=coerce_sentiment(data.get("sentiment", "negative")),
        competitor=competitor,
        confidence=data.get("confidence"),
        # Offsets are carried through when reading back a prediction file, so
        # the report can be rebuilt without re-running (or re-paying for) the model.
        char_start=data.get("char_start"),
        char_end=data.get("char_end"),
        span_match=data.get("span_match"),
    )


def extraction_from_dict(data: dict[str, Any]) -> Extraction:
    return Extraction(
        review_id=str(data["review_id"]),
        has_opportunity=bool(data.get("has_opportunity", False)),
        signals=[signal_from_dict(s) for s in data.get("signals") or []],
        stage1_reason=str(data.get("stage1_reason", "")),
        error=data.get("error"),
        model=str(data.get("model", "")),
        prompt_tokens=int(data.get("prompt_tokens", 0)),
        completion_tokens=int(data.get("completion_tokens", 0)),
        cost_usd=float(data.get("cost_usd", 0.0)),
        latency_ms=float(data.get("latency_ms", 0.0)),
    )


def iter_categories(signals: Iterable[Signal]) -> Iterable[str]:
    for signal in signals:
        yield signal.category.value
