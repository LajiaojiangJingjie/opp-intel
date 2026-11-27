"""Model access.

Deliberately dependency free: one ``urllib`` POST against an OpenAI-compatible
endpoint plus a file cache. That keeps the repository runnable on a fresh machine
with nothing but Python, which matters more for a portfolio demo than wrapping an
SDK. Swap in the official SDK later without touching the pipeline: only ``chat``
is used anywhere else.

Two implementations ship here:

* ``DeepSeekClient`` - real calls, retries, on-disk cache (cached calls are free).
* ``HeuristicClient`` - deterministic keyword rules. It is both the offline test
  double and the rule-based baseline that the LLM has to beat.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .config import Settings


class LLMError(RuntimeError):
    """Any unrecoverable failure from the model endpoint."""


@dataclass
class ChatResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    model: str = ""
    cached: bool = False
    # False for the local baseline: it still reports token counts as a size proxy
    # but must not be billed at API prices, or the cost table becomes a lie.
    billable: bool = True


class ChatClient(Protocol):
    name: str

    def chat(self, system: str, user: str, *, json_mode: bool = True) -> ChatResult: ...


class ResponseCache:
    """Content-addressed cache. Makes reruns free and experiments reproducible."""

    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory)

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def put(self, key: str, payload: dict[str, Any]) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._path(key).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            # A cache failure must never fail a run.
            pass


def cache_key(payload: dict[str, Any]) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class DeepSeekClient:
    def __init__(self, settings: Settings, cache: ResponseCache | None = None) -> None:
        if not settings.api_key:
            raise LLMError(
                "DEEPSEEK_API_KEY is empty. Copy .env.example to .env and fill it in, "
                "or run with --client heuristic for an offline pass."
            )
        self.settings = settings
        self.cache = cache if cache is not None else ResponseCache(settings.cache_dir)
        self.name = f"deepseek:{settings.model}"
        self.url = settings.base_url.rstrip("/") + "/chat/completions"

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"), method="POST"
        )
        request.add_header("Content-Type", "application/json")
        request.add_header("Authorization", f"Bearer {self.settings.api_key}")
        with urllib.request.urlopen(request, timeout=self.settings.timeout_s) as response:
            return json.loads(response.read().decode("utf-8"))

    def chat(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = True,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.settings.temperature if temperature is None else temperature,
            "max_tokens": self.settings.max_tokens if max_tokens is None else max_tokens,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        key = cache_key(payload)
        hit = self.cache.get(key)
        if hit is not None:
            return ChatResult(
                text=hit["text"],
                prompt_tokens=hit.get("prompt_tokens", 0),
                completion_tokens=hit.get("completion_tokens", 0),
                latency_ms=0.0,
                model=payload["model"],
                cached=True,
                # A cache hit costs nothing. Billing it again would inflate the
                # cost table by however many times the run was repeated.
                billable=False,
            )

        attempts = max(1, self.settings.retries)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            try:
                data = self._post(payload)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")[:400]
                # Some models reject response_format; degrade instead of failing.
                if exc.code == 400 and "response_format" in body and json_mode:
                    payload.pop("response_format", None)
                    json_mode = False
                    continue
                if exc.code in (408, 409, 429, 500, 502, 503, 504) and attempt < attempts:
                    time.sleep(min(2**attempt, 8))
                    last_error = LLMError(f"HTTP {exc.code}: {body}")
                    continue
                raise LLMError(f"HTTP {exc.code}: {body}") from exc
            except urllib.error.URLError as exc:
                if attempt < attempts:
                    time.sleep(min(2**attempt, 8))
                    last_error = LLMError(f"network error: {exc.reason}")
                    continue
                raise LLMError(f"network error: {exc.reason}") from exc

            latency_ms = (time.perf_counter() - started) * 1000
            usage = data.get("usage") or {}
            try:
                text = data["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMError(f"malformed response: {str(data)[:300]}") from exc

            result = ChatResult(
                text=text,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=latency_ms,
                model=data.get("model", payload["model"]),
            )
            self.cache.put(
                key,
                {
                    "text": result.text,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                },
            )
            return result

        raise last_error or LLMError("exhausted retries")


# ---------------------------------------------------------------------------
# Offline baseline / test double
# ---------------------------------------------------------------------------

_REVIEW_RE = re.compile(r"<review>(.*?)</review>", re.DOTALL)

_CATEGORY_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("battery", re.compile(r"batter|charg|\bpower bank\b", re.I)),
    ("shipping", re.compile(r"\bship|deliver|arriv|late\b", re.I)),
    ("packaging", re.compile(r"\bbox\b|packag|crush", re.I)),
    ("durability", re.compile(r"fray|worn|after \w+ (week|month|day)s?\b", re.I)),
    ("sizing", re.compile(r"\bsize|runs small|\bfit\b|\bmedium\b|\blarge\b", re.I)),
    ("setup", re.compile(r"instruction|set ?up|manual", re.I)),
    ("app_ux", re.compile(r"\bapp\b|software|\beq\b|update", re.I)),
    ("compatibility", re.compile(r"usb|\bport\b|compatib|pair", re.I)),
    ("customer_service", re.compile(r"support|customer service|warrant|refund", re.I)),
    ("quality", re.compile(r"broke|broken|flimsy|cheap|defect|mushy|rip|loose", re.I)),
    ("price", re.compile(r"\bprice\b|expensive|value", re.I)),
)

_NEGATIVE_CUE = re.compile(
    r"\bnot\b|n't\b|never|nowhere|broke|died|cheap|flimsy|late|crush|useless|hard|"
    r"wish|return|fray|stop|mushy|small|poor|worse|disappoint|disconnect|leak|"
    r"drop|crack|unacceptable|refus|defect|torn|rip|stain|dead",
    re.I,
)

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE_SPLIT = re.compile(r",\s+|\s+and\s+|\s+but\s+")


def _detect_category(sentence: str) -> str:
    for name, pattern in _CATEGORY_CUES:
        if pattern.search(sentence):
            return name
    return "other"


def _detect_type(sentence: str) -> str:
    lowered = sentence.lower()
    if re.search(r"\bwish\b|should (have|come)|\bwould be (nice|better)\b|needs? to|better if", lowered):
        return "feature_request"
    if re.search(r"\breturn(ing)?\b|going back to|switch(ed|ing)? to|sending it back", lowered):
        return "switching_intent"
    if re.search(r"compared to|better than|my old\b|instead of", lowered):
        return "competitor_praise"
    return "pain_point"


def _detect_severity(sentence: str) -> int:
    lowered = sentence.lower()
    if re.search(r"\breturn|\brefund\b|would not buy|waste|unusable|could not|died\b", lowered):
        return 3
    if re.search(r"\bwish\b|slightly|minor|a bit\b", lowered):
        return 1
    return 2


class HeuristicClient:
    """Keyword rules over sentence boundaries. Baseline, not a real competitor.

    It exists so that (a) tests and demos run offline and (b) every LLM number in
    the report has something honest to be compared against.
    """

    name = "heuristic-baseline"

    def chat(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = True,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        match = _REVIEW_RE.search(user)
        text = match.group(1).strip() if match else user.strip()

        signals = []
        seen_spans: set[str] = set()
        for sentence in _SENTENCE_RE.split(text):
            # Clause level, not sentence level: one sentence often carries two
            # separate complaints ("arrived late and the box was crushed") and a
            # sentence-wide span would merge them.
            for clause in _CLAUSE_SPLIT.split(sentence):
                clause = clause.strip()
                if len(clause) < 8 or clause in seen_spans:
                    continue
                if not _NEGATIVE_CUE.search(clause):
                    continue
                seen_spans.add(clause)
                # Never append an ellipsis: the span has to stay a verbatim
                # substring or the validator will (correctly) call it a hallucination.
                span = clause[:120]
                signals.append(
                    {
                        "type": _detect_type(clause),
                        "category": _detect_category(clause),
                        "summary": clause[:60],
                        "evidence_span": span,
                        "severity": _detect_severity(clause),
                        "sentiment": "negative",
                        "competitor": None,
                    }
                )

        if "has_opportunity" in system:
            payload: dict[str, Any] = {
                "has_opportunity": bool(signals),
                "reason": f"{len(signals)} sentence(s) with negative cue",
            }
        else:
            payload = {"signals": signals}

        return ChatResult(
            text=json.dumps(payload, ensure_ascii=False),
            prompt_tokens=len(system) // 4 + len(user) // 4,
            completion_tokens=len(json.dumps(payload)) // 4,
            latency_ms=0.0,
            model=self.name,
            billable=False,
        )


def build_client(kind: str, settings: Settings) -> ChatClient:
    kind = (kind or "").lower()
    if kind in {"heuristic", "baseline", "fake", "offline"}:
        return HeuristicClient()
    if kind in {"deepseek", "api", "llm"}:
        return DeepSeekClient(settings)
    raise LLMError(f"unknown client kind: {kind!r}")
