"""Aggregation: from per-review signals to something a product team can read.

This is the step that separates "labelling" from "intelligence". A signal says one
customer complained. A card says: this category, on this product, has this many
complaints, at this severity, with these quotes - which is a decision.
"""

from __future__ import annotations

import html
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

from .schema import Extraction, Review, Signal


def build_cards(
    extractions: Iterable[Extraction],
    reviews: dict[str, Review],
    *,
    min_signals: int = 1,
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[tuple[Signal, Review | None]]] = defaultdict(list)
    for extraction in extractions:
        review = reviews.get(extraction.review_id)
        for signal in extraction.signals:
            product = review.product if review else "unknown"
            groups[(product, signal.category.value)].append((signal, review))

    cards: list[dict[str, Any]] = []
    for (product, category), items in groups.items():
        if len(items) < min_signals:
            continue
        severities = [signal.severity for signal, _ in items]
        review_ids = {review.review_id if review else "" for _, review in items}
        top = sorted(
            items,
            key=lambda pair: (-pair[0].severity, len(pair[0].evidence_span)),
        )[:3]
        cards.append(
            {
                "product": product,
                "category": category,
                "n_signals": len(items),
                "n_reviews": len(review_ids),
                "priority": float(sum(severities)),
                "severity_avg": sum(severities) / len(severities),
                "severity_max": max(severities),
                "types": dict(Counter(signal.type.value for signal, _ in items)),
                "evidence": [
                    {
                        "review_id": review.review_id if review else "",
                        "type": signal.type.value,
                        "severity": signal.severity,
                        "span": signal.evidence_span,
                        "verified": signal.span_verified,
                    }
                    for signal, review in top
                ],
            }
        )

    cards.sort(key=lambda card: (-card["priority"], -card["n_signals"], card["category"]))
    return cards


def render_brief(cards: list[dict[str, Any]], *, top_n: int = 15) -> str:
    lines = ["# Opportunity brief\n"]
    lines.append(
        "Ranked by severity-weighted volume: every signal contributes its severity "
        "(1-3), so three 'would not buy again' complaints outrank ten minor ones.\n"
    )
    if not cards:
        lines.append("_No signals extracted._")
        return "\n".join(lines)

    lines.append("| # | product | category | signals | reviews | priority | max sev |")
    lines.append("|---|---|---|---|---|---|---|")
    for index, card in enumerate(cards[:top_n], start=1):
        lines.append(
            f"| {index} | {card['product']} | {card['category']} | {card['n_signals']} | "
            f"{card['n_reviews']} | {card['priority']:.0f} | {card['severity_max']} |"
        )
    lines.append("")

    for card in cards[:5]:
        lines.append(f"## {card['product']} - {card['category']}")
        lines.append(
            f"{card['n_signals']} signals across {card['n_reviews']} reviews, "
            f"avg severity {card['severity_avg']:.1f}, types {card['types']}\n"
        )
        for evidence in card["evidence"]:
            flag = "" if evidence["verified"] else " `[unverified span]`"
            lines.append(
                f"> \"{evidence['span']}\"  \n> — {evidence['review_id']}, "
                f"{evidence['type']}, severity {evidence['severity']}{flag}"
            )
            lines.append("")
    return "\n".join(lines)


_CSS = """
:root { --bg:#0f1115; --panel:#171a21; --line:#262b35; --text:#e6e9ef; --muted:#8b93a3;
        --accent:#6ea8fe; --warn:#ffb454; --bad:#ff6b6b; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",sans-serif; }
header { padding:28px 32px 16px; border-bottom:1px solid var(--line); }
h1 { margin:0 0 6px; font-size:22px; letter-spacing:.2px; }
.sub { color:var(--muted); font-size:13px; }
.stats { display:flex; gap:28px; padding:16px 32px; border-bottom:1px solid var(--line); flex-wrap:wrap; }
.stat b { display:block; font-size:20px; }
.stat span { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }
main { padding:24px 32px 60px; display:grid; gap:16px;
       grid-template-columns:repeat(auto-fill,minmax(360px,1fr)); }
.card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px 18px; }
.card h2 { margin:0 0 4px; font-size:15px; }
.tag { display:inline-block; margin-bottom:10px; padding:2px 8px; border-radius:999px;
       background:rgba(110,168,254,.14); color:var(--accent); font-size:11px; letter-spacing:.06em;
       text-transform:uppercase; }
.meta { color:var(--muted); font-size:12px; margin-bottom:10px; }
blockquote { margin:8px 0; padding:8px 10px; border-left:2px solid var(--line);
             background:rgba(255,255,255,.02); font-size:13px; color:#cfd5e1; }
mark { background:rgba(255,180,84,.25); color:var(--warn); padding:0 2px; border-radius:3px; }
.src { display:block; margin-top:4px; color:var(--muted); font-size:11px; }
.sev3 { color:var(--bad); } .sev2 { color:var(--warn); } .sev1 { color:var(--muted); }
"""


def _severity_class(severity: int) -> str:
    return f"sev{max(1, min(3, severity))}"


def render_dashboard(
    cards: list[dict[str, Any]],
    gold_meta: dict[str, Any] | None = None,
    *,
    top_n: int = 24,
) -> str:
    meta = gold_meta or {}
    total_signals = sum(card["n_signals"] for card in cards)
    total_products = len({card["product"] for card in cards})
    sub_line = " · ".join(
        html.escape(str(meta[key])) for key in ("model", "dataset", "timestamp") if meta.get(key)
    )

    body: list[str] = []
    for card in cards[:top_n]:
        evidence_html = []
        for evidence in card["evidence"]:
            verified = "" if evidence["verified"] else " · span not found"
            evidence_html.append(
                f'<blockquote><mark>{html.escape(evidence["span"])}</mark>'
                f'<span class="src">{html.escape(evidence["review_id"])} · '
                f'{html.escape(evidence["type"])} · severity '
                f'<span class="{_severity_class(evidence["severity"])}">'
                f'{evidence["severity"]}</span>{verified}</span></blockquote>'
            )
        type_summary = ", ".join(f"{key} x{value}" for key, value in card["types"].items())
        review_word = "review" if card["n_reviews"] == 1 else "reviews"
        body.append(
            '<article class="card">'
            f'<div class="tag">{html.escape(card["category"])}</div>'
            f'<h2>{html.escape(card["product"])}</h2>'
            f'<div class="meta">{card["n_signals"]} signals · {card["n_reviews"]} {review_word} · '
            f"priority {card['priority']:.0f} · {html.escape(type_summary)}</div>"
            f'{"".join(evidence_html)}'
            "</article>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Opportunity dashboard</title>
<style>{_CSS}</style>
</head>
<body>
<header>
  <h1>Opportunity dashboard</h1>
  <div class="sub">{sub_line}</div>
</header>
<div class="stats">
  <div class="stat"><b>{total_signals}</b><span>signals</span></div>
  <div class="stat"><b>{total_products}</b><span>products</span></div>
  <div class="stat"><b>{len(cards)}</b><span>opportunity cards</span></div>
  <div class="stat"><b>{html.escape(str(meta.get('span_verified', '-'))) }</b><span>spans verified</span></div>
</div>
<main>
{''.join(body) if body else '<p class="sub">No signals extracted.</p>'}
</main>
</body>
</html>
"""


def write_brief(path: str | Path, cards: list[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_brief(cards), encoding="utf-8")


def write_dashboard(
    path: str | Path, cards: list[dict[str, Any]], meta: dict[str, Any] | None = None
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(cards, meta), encoding="utf-8")
