"""The extraction pipeline.

Two calls, not one:

1. **gate** - a cheap binary decision: does this review contain any opportunity
   signal at all? On real Amazon data 60-70% of reviews are "works as described",
   so this call is what makes the pipeline affordable, and it is independently
   scored so a recall regression is visible.
2. **extract** - only for reviews that passed the gate, and only returning
   structured fields plus a verbatim quote.

A single mega-prompt was the first thing tried and it is worse on every axis:
fields contaminate each other, one bad field kills the whole JSON, and you cannot
tell whether an empty result means "no signal" or "model gave up".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import ROOT, Settings
from .llm import ChatClient, ChatResult, LLMError
from .schema import (
    Extraction,
    Review,
    SchemaError,
    Signal,
    signal_from_dict,
)
from .validate import validate_extraction

PROMPT_DIR = ROOT / "prompts"


class ParseError(ValueError):
    """The model answered with something that is not the requested JSON."""


@lru_cache(maxsize=8)
def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt not found: {path}")
    return path.read_text(encoding="utf-8")


def build_user_message(review: Review) -> str:
    rating = "unknown" if review.rating is None else f"{review.rating:g}"
    return (
        f"PRODUCT: {review.product}\n"
        f"RATING: {rating}\n\n"
        "<review>\n"
        f"{review.text}\n"
        "</review>"
    )


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_json_object(text: str) -> dict:
    """Tolerate fences and stray prose, reject everything else."""

    if not text or not text.strip():
        raise ParseError("empty response")
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ParseError(f"no JSON object in response: {text[:120]!r}")
    try:
        obj = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON ({exc.msg} at {exc.pos}): {text[:120]!r}") from exc
    if not isinstance(obj, dict):
        raise ParseError(f"expected an object, got {type(obj).__name__}")
    return obj


@dataclass
class RunConfig:
    gate: bool = True
    max_attempts: int = 2

    @property
    def stage2_tokens(self) -> int:
        return 900


_REPAIR_HINT = (
    "\n\nYour previous answer was not valid JSON matching the schema. "
    "Return ONLY the JSON object, with no prose and no code fences."
)


def _merge(result: ChatResult, extraction: Extraction, settings: Settings) -> None:
    extraction.prompt_tokens += result.prompt_tokens
    extraction.completion_tokens += result.completion_tokens
    extraction.latency_ms += result.latency_ms
    if result.model:
        extraction.model = result.model
    if result.billable:
        extraction.cost_usd += settings.cost_usd(
            result.prompt_tokens, result.completion_tokens
        )


def extract_review(
    review: Review,
    client: ChatClient,
    settings: Settings,
    config: RunConfig | None = None,
) -> Extraction:
    config = config or RunConfig()
    extraction = Extraction(review_id=review.review_id)
    user_message = build_user_message(review)

    # ---- stage 1: gate ---------------------------------------------------
    if config.gate:
        try:
            gate_result = client.chat(
                load_prompt("stage1"), user_message, json_mode=True, max_tokens=160
            )
        except LLMError as exc:
            extraction.error = f"stage1_error: {exc}"
            return extraction
        _merge(gate_result, extraction, settings)
        try:
            gate_obj = parse_json_object(gate_result.text)
            extraction.has_opportunity = bool(gate_obj.get("has_opportunity"))
            extraction.stage1_reason = str(gate_obj.get("reason", ""))[:160]
        except ParseError as exc:
            # Unparseable gate: run the expensive stage anyway. Missing a signal
            # is worse than paying for one extra call.
            extraction.has_opportunity = True
            extraction.stage1_reason = f"gate_parse_error: {exc}"
        if not extraction.has_opportunity:
            return extraction

    # ---- stage 2: structured extraction ----------------------------------
    system_prompt = load_prompt("stage2")
    attempt = 0
    while attempt < config.max_attempts:
        attempt += 1
        message = user_message if attempt == 1 else user_message + _REPAIR_HINT
        try:
            result = client.chat(
                system_prompt, message, json_mode=True, max_tokens=config.stage2_tokens
            )
        except LLMError as exc:
            extraction.error = f"stage2_error: {exc}"
            return extraction
        _merge(result, extraction, settings)
        try:
            obj = parse_json_object(result.text)
            raw_signals = obj.get("signals") or []
            if not isinstance(raw_signals, list):
                raise ParseError("'signals' is not a list")
        except ParseError as exc:
            extraction.error = f"stage2_parse_error: {exc}"
            continue

        signals: list[Signal] = []
        dropped = 0
        for item in raw_signals:
            try:
                signals.append(signal_from_dict(item))
            except SchemaError:
                dropped += 1
        extraction.signals = signals
        extraction.has_opportunity = extraction.has_opportunity or bool(signals)
        if dropped:
            extraction.error = f"dropped_invalid_signals: {dropped}"
        if attempt > 1:
            extraction.stage1_reason = (
                extraction.stage1_reason + f" | repaired_after_attempt_{attempt}"
            ).strip(" |")
        return validate_extraction(extraction, review)

    return extraction
