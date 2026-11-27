"""Rendering metrics into something a human reads once and understands."""

from __future__ import annotations

from typing import Any, Iterable, Sequence


def pct(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.1f}%"


def money(value: float | None) -> str:
    if value is None:
        return "-"
    if value and value < 0.01:
        return f"${value:.5f}"
    return f"${value:.4f}"


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    rows = [list(map(str, row)) for row in rows]
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("|" + "|".join("---" for _ in headers) + "|")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def headline(result: dict[str, Any], meta: dict[str, Any]) -> str:
    gate = result["gate"]
    detection = result["detection"]
    span = result["span"]
    rel = result["reliability"]
    cost = result["cost"]
    return table(
        ["metric", "value", "notes"],
        [
            ["reviews", meta.get("n", gate["n"]), f"coverage {pct(result['coverage'])}"],
            ["gate F1", pct(gate["f1"]), f"P {pct(gate['precision'])} / R {pct(gate['recall'])}"],
            [
                "signal micro-F1",
                pct(detection["f1"]),
                f"P {pct(detection['precision'])} / R {pct(detection['recall'])}",
            ],
            ["macro-F1 (category)", pct(result["macro_f1"]), ""],
            ["span exact match", pct(span["exact_match"]), f"token F1 {pct(span['token_f1'])}"],
            [
                "unsupported signals",
                pct(rel["unsupported_signal_rate"]),
                "quote not found in source",
            ],
            ["JSON valid", pct(rel["json_valid_rate"]), ""],
            [
                "cost",
                money(cost["cost_per_1k_reviews"]),
                f"per 1k reviews, {cost['tokens_per_review']:.0f} tok/review",
            ],
            ["p95 latency", f"{cost['latency_p95_ms']:.0f} ms", ""],
        ],
    )


def _confusion_lines(result: dict[str, Any], limit: int = 8) -> list[str]:
    confusion = result["confusion"]
    if not confusion:
        return ["_no aligned signal pairs_"]
    wrong = {
        key: count
        for key, count in confusion.items()
        if key.split("->")[0] != key.split("->")[1]
    }
    if not wrong:
        return ["_no category confusions on the aligned pairs_"]
    top = sorted(wrong.items(), key=lambda item: -item[1])[:limit]
    return [f"- `{key}` x{count}" for key, count in top]


def render_markdown(result: dict[str, Any], meta: dict[str, Any]) -> str:
    gate = result["gate"]
    detection = result["detection"]
    span = result["span"]
    rel = result["reliability"]
    cost = result["cost"]

    parts: list[str] = []
    parts.append("# Opportunity extraction - evaluation report\n")
    parts.append(f"- **model**: `{meta.get('model', 'unknown')}`")
    parts.append(f"- **client**: `{meta.get('client', 'unknown')}`")
    parts.append(f"- **gate**: {meta.get('gate', True)}")
    parts.append(f"- **dataset**: `{meta.get('dataset', 'n/a')}`")
    parts.append(f"- **run at**: {meta.get('timestamp', '')}")
    parts.append(f"- **build**: `{meta.get('git_commit', 'uncommitted')}`\n")

    parts.append("## Headline\n")
    parts.append(headline(result, meta))
    parts.append("")

    parts.append("## 1. Gate (binary decision)\n")
    parts.append(
        table(
            ["metric", "value"],
            [
                ["n", gate["n"]],
                ["TP / TN / FP / FN", f"{gate['tp']} / {gate['tn']} / {gate['fp']} / {gate['fn']}"],
                ["precision", pct(gate["precision"])],
                ["recall", pct(gate["recall"])],
                ["F1", pct(gate["f1"])],
                ["accuracy", pct(gate["accuracy"])],
                [
                    "positive rate gold / pred",
                    f"{pct(gate['positive_rate_gold'])} / {pct(gate['positive_rate_pred'])}",
                ],
            ],
        )
    )
    parts.append("")

    parts.append("## 2. Signal detection (set level)\n")
    parts.append("Scored on distinct `(type, category)` pairs per review.\n")
    parts.append(
        table(
            ["metric", "value"],
            [
                ["TP / FP / FN", f"{detection['tp']} / {detection['fp']} / {detection['fn']}"],
                ["precision", pct(detection["precision"])],
                ["recall", pct(detection["recall"])],
                ["F1", pct(detection["f1"])],
                ["gold signals", detection["gold_signals"]],
                ["predicted signals", detection["pred_signals"]],
            ],
        )
    )
    parts.append("")

    parts.append("## 3. Category quality\n")
    rows = [
        [
            row["category"],
            row["support"],
            pct(row["precision"]),
            pct(row["recall"]),
            pct(row["f1"]),
        ]
        for row in result["categories"]
    ]
    parts.append(table(["category", "support", "P", "R", "F1"], rows) if rows else "_no data_")
    parts.append("")
    parts.append(f"**macro-F1**: {pct(result['macro_f1'])}\n")
    parts.append("Top confusions (gold -> predicted, aligned pairs):\n")
    parts.extend(_confusion_lines(result))
    parts.append("")

    parts.append("## 4. Evidence span\n")
    parts.append(
        table(
            ["metric", "value"],
            [
                ["aligned pairs", span["pairs"]],
                ["exact match", pct(span["exact_match"])],
                ["token F1", pct(span["token_f1"])],
            ],
        )
    )
    parts.append("")

    parts.append("## 5. Reliability\n")
    parts.append(
        table(
            ["metric", "value"],
            [
                ["JSON valid rate", pct(rel["json_valid_rate"])],
                ["API error rate", pct(rel["api_error_rate"])],
                ["gate pass rate", pct(rel["gate_pass_rate"])],
                ["signals produced", rel["signals"]],
                ["span verified", pct(rel["span_verified_rate"])],
                ["unsupported (hallucinated)", pct(rel["unsupported_signal_rate"])],
                ["dropped invalid signals", rel["dropped_signals"]],
                ["JSON repaired on retry", rel["repaired_json"]],
            ],
        )
    )
    parts.append("")

    parts.append("## 6. Cost and latency\n")
    parts.append(
        table(
            ["metric", "value"],
            [
                ["tokens per review", f"{cost['tokens_per_review']:.0f}"],
                ["cost per review", money(cost["cost_per_review"])],
                ["cost per 1k reviews", money(cost["cost_per_1k_reviews"])],
                ["total tokens", cost["prompt_tokens"] + cost["completion_tokens"]],
                ["latency p50", f"{cost['latency_p50_ms']:.0f} ms"],
                ["latency p95", f"{cost['latency_p95_ms']:.0f} ms"],
            ],
        )
    )
    parts.append("")
    parts.append(
        "> Prices come from `oppintel/config.py`; verify them against the provider's "
        "current pricing page before quoting a cost figure.\n"
    )

    if result.get("notes"):
        parts.append("## Notes\n")
        for note in result["notes"]:
            parts.append(f"- {note}")
        parts.append("")

    return "\n".join(parts)


def console_summary(result: dict[str, Any], meta: dict[str, Any]) -> str:
    gate = result["gate"]
    detection = result["detection"]
    span = result["span"]
    rel = result["reliability"]
    cost = result["cost"]
    return "\n".join(
        [
            f"model        {meta.get('model', 'unknown')}  ({meta.get('client', '')})",
            f"reviews      {meta.get('n', gate['n'])}",
            f"gate         F1 {gate['f1']:.3f}  P {gate['precision']:.3f}  R {gate['recall']:.3f}",
            (
                f"detection    F1 {detection['f1']:.3f}  P {detection['precision']:.3f}  "
                f"R {detection['recall']:.3f}"
            ),
            f"category     macro-F1 {result['macro_f1']:.3f}",
            f"span         EM {span['exact_match']:.3f}  token-F1 {span['token_f1']:.3f}",
            f"unsupported  {rel['unsupported_signal_rate']:.3f}",
            f"cost/1k      ${cost['cost_per_1k_reviews']:.4f}",
            f"p95 latency  {cost['latency_p95_ms']:.0f} ms",
        ]
    )
