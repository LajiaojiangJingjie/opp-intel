"""Evaluation.

Three scoring layers, kept separate on purpose:

* **gate** - binary: did the review contain an opportunity at all?
* **detection** - set level: did we find the right (type, category) issues?
* **extraction** - span and summary quality for the signals we did produce.

Collapsing these into one number hides the only thing worth knowing: whether a low
score comes from missing reviews, mislabelling issues, or quoting the wrong text.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean
from typing import Iterable

from ..schema import CATEGORIES, Extraction, Signal


def _div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = _div(tp, tp + fp)
    recall = _div(tp, tp + fn)
    f1 = _div(2 * precision * recall, precision + recall)
    return {"precision": precision, "recall": recall, "f1": f1}


def binary_metrics(gold: dict[str, bool], pred: dict[str, bool]) -> dict:
    ids = sorted(set(gold) & set(pred))
    tp = sum(1 for i in ids if gold[i] and pred[i])
    tn = sum(1 for i in ids if not gold[i] and not pred[i])
    fp = sum(1 for i in ids if not gold[i] and pred[i])
    fn = sum(1 for i in ids if gold[i] and not pred[i])
    result = prf(tp, fp, fn)
    result.update(
        {
            "n": len(ids),
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "accuracy": _div(tp + tn, len(ids)),
            "positive_rate_gold": _div(sum(1 for i in ids if gold[i]), len(ids)),
            "positive_rate_pred": _div(sum(1 for i in ids if pred[i]), len(ids)),
        }
    )
    return result


def _tuple_sets(extractions: dict[str, Extraction]) -> dict[str, set[tuple[str, str]]]:
    return {rid: extraction.keys() for rid, extraction in extractions.items()}


def set_metrics(
    gold: dict[str, Extraction], pred: dict[str, Extraction]
) -> dict:
    """Set-level (type, category) micro scores.

    A review with one wrong category contributes one FP and one FN: the model was
    confident about the wrong thing, which is worse than staying silent.
    """

    gold_sets = _tuple_sets(gold)
    pred_sets = _tuple_sets(pred)
    ids = sorted(set(gold_sets) & set(pred_sets))
    tp = fp = fn = 0
    for rid in ids:
        g, p = gold_sets[rid], pred_sets[rid]
        tp += len(g & p)
        fp += len(p - g)
        fn += len(g - p)
    result = prf(tp, fp, fn)
    result.update(
        {
            "n": len(ids),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "gold_signals": sum(len(gold_sets[i]) for i in ids),
            "pred_signals": sum(len(pred_sets[i]) for i in ids),
        }
    )
    return result


def per_category_metrics(
    gold: dict[str, Extraction], pred: dict[str, Extraction]
) -> list[dict]:
    ids = sorted(set(gold) & set(pred))
    rows: list[dict] = []
    for category in CATEGORIES:
        tp = fp = fn = 0
        for rid in ids:
            g = {s.category.value for s in gold[rid].signals}
            p = {s.category.value for s in pred[rid].signals}
            if category in g and category in p:
                tp += 1
            elif category in p:
                fp += 1
            elif category in g:
                fn += 1
        if tp + fp + fn == 0:
            continue
        row = {"category": category, "support": tp + fn, **prf(tp, fp, fn)}
        rows.append(row)
    return rows


def macro_f1(rows: Iterable[dict]) -> float:
    values = [row["f1"] for row in rows]
    return mean(values) if values else 0.0


def _ordered(signals: list[Signal]) -> list[Signal]:
    return sorted(
        signals,
        key=lambda s: (s.char_start if s.char_start is not None else 10**9, s.evidence_span),
    )


def align_pairs(gold: Extraction, pred: Extraction) -> list[tuple[Signal, Signal]]:
    """Match signals inside one review by type, then by order of appearance.

    Chosen over span-overlap matching because a broken span should not also erase
    the credit for a correctly identified category. The consequence is that a
    missing signal shifts the pairing, which shows up as a category error - the
    report says so explicitly.
    """

    gold_by_type: dict[str, list[Signal]] = defaultdict(list)
    pred_by_type: dict[str, list[Signal]] = defaultdict(list)
    for signal in gold.signals:
        gold_by_type[signal.type.value].append(signal)
    for signal in pred.signals:
        pred_by_type[signal.type.value].append(signal)

    pairs: list[tuple[Signal, Signal]] = []
    for signal_type in set(gold_by_type) | set(pred_by_type):
        for gold_signal, pred_signal in zip(
            _ordered(gold_by_type.get(signal_type, [])),
            _ordered(pred_by_type.get(signal_type, [])),
        ):
            pairs.append((gold_signal, pred_signal))
    return pairs


def category_confusion(
    gold: dict[str, Extraction], pred: dict[str, Extraction]
) -> dict[str, int]:
    matrix: Counter[tuple[str, str]] = Counter()
    for rid in set(gold) & set(pred):
        for gold_signal, pred_signal in align_pairs(gold[rid], pred[rid]):
            matrix[(gold_signal.category.value, pred_signal.category.value)] += 1
    return {f"{g}->{p}": count for (g, p), count in matrix.items()}


def token_f1(pred: str, gold: str) -> float:
    pred_tokens = pred.lower().split()
    gold_tokens = gold.lower().split()
    if not pred_tokens or not gold_tokens:
        return 0.0
    overlap = sum((Counter(pred_tokens) & Counter(gold_tokens)).values())
    precision = overlap / len(pred_tokens)
    recall = overlap / len(gold_tokens)
    return _div(2 * precision * recall, precision + recall)


def span_metrics(
    gold: dict[str, Extraction], pred: dict[str, Extraction]
) -> dict:
    exact = 0
    f1_scores: list[float] = []
    pairs = 0
    for rid in set(gold) & set(pred):
        for gold_signal, pred_signal in align_pairs(gold[rid], pred[rid]):
            pairs += 1
            if gold_signal.evidence_span.strip() == pred_signal.evidence_span.strip():
                exact += 1
            f1_scores.append(token_f1(pred_signal.evidence_span, gold_signal.evidence_span))
    return {
        "pairs": pairs,
        "exact_match": _div(exact, pairs),
        "token_f1": mean(f1_scores) if f1_scores else 0.0,
    }


def reliability(pred: dict[str, Extraction]) -> dict:
    extractions = list(pred.values())
    n = len(extractions)
    parse_failures = sum(
        1 for e in extractions if (e.error or "").startswith(("stage1_parse_error", "stage2_parse_error"))
    )
    api_failures = sum(
        1 for e in extractions if (e.error or "").startswith(("stage1_error", "stage2_error"))
    )
    dropped = sum(
        int(e.error.split(":")[1])
        for e in extractions
        if (e.error or "").startswith("dropped_invalid_signals")
    )
    signals = [s for e in extractions for s in e.signals]
    verified = sum(1 for s in signals if s.span_verified)
    repaired = sum(1 for e in extractions if "repaired_after_attempt" in (e.stage1_reason or ""))
    return {
        "n": n,
        "json_valid_rate": _div(n - parse_failures, n),
        "api_error_rate": _div(api_failures, n),
        "gate_pass_rate": _div(sum(1 for e in extractions if e.has_opportunity), n),
        "signals": len(signals),
        "span_verified_rate": _div(verified, len(signals)),
        "unsupported_signal_rate": _div(len(signals) - verified, len(signals)),
        "dropped_signals": dropped,
        "repaired_json": repaired,
    }


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = int(round(q * (len(ordered) - 1)))
    return ordered[max(0, min(index, len(ordered) - 1))]


def cost_metrics(pred: dict[str, Extraction]) -> dict:
    extractions = list(pred.values())
    n = len(extractions) or 1
    prompt_tokens = sum(e.prompt_tokens for e in extractions)
    completion_tokens = sum(e.completion_tokens for e in extractions)
    cost = sum(e.cost_usd for e in extractions)
    latencies = [e.latency_ms for e in extractions if e.latency_ms > 0]
    return {
        "n": len(extractions),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "tokens_per_review": (prompt_tokens + completion_tokens) / n,
        "cost_usd": cost,
        "cost_per_review": cost / n,
        "cost_per_1k_reviews": cost / n * 1000,
        "latency_p50_ms": percentile(latencies, 0.5),
        "latency_p95_ms": percentile(latencies, 0.95),
    }


def evaluate_all(gold: dict[str, Extraction], pred: dict[str, Extraction]) -> dict:
    gold_binary = {rid: e.has_opportunity for rid, e in gold.items()}
    pred_binary = {rid: e.has_opportunity for rid, e in pred.items()}
    categories = per_category_metrics(gold, pred)
    return {
        "gate": binary_metrics(gold_binary, pred_binary),
        "detection": set_metrics(gold, pred),
        "categories": categories,
        "macro_f1": macro_f1(categories),
        "confusion": category_confusion(gold, pred),
        "span": span_metrics(gold, pred),
        "reliability": reliability(pred),
        "cost": cost_metrics(pred),
        "coverage": _div(len(set(gold) & set(pred)), len(gold)),
    }
