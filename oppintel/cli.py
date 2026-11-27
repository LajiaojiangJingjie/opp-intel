"""Command line entry point.

    python -m oppintel.cli demo                 # offline end-to-end, no API key
    python -m oppintel.cli run --input X.jsonl  # real extraction
    python -m oppintel.cli eval --gold G --pred P
    python -m oppintel.cli brief --pred P
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from . import aggregate, storage
from .collect.amazon import load_reviews
from .config import ROOT, Settings
from .evaluation.metrics import evaluate_all
from .evaluation.report import console_summary, render_markdown
from .extract import RunConfig, extract_review
from .llm import LLMError, build_client
from .normalize import prepare_reviews
from .schema import Extraction, Review

DEMO_RAW = ROOT / "data" / "raw" / "demo_sample.jsonl"
DEMO_GOLD = ROOT / "data" / "gold" / "demo_gold.jsonl"
OUT_DIR = ROOT / "data" / "out"
REPORT_DIR = ROOT / "reports"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _peek(path: Path) -> dict:
    import gzip

    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                return {}
            return obj if isinstance(obj, dict) else {}
    return {}


def load_input(path: Path, limit: int | None = None) -> list[Review]:
    head = _peek(path)
    if "review_id" in head and "text" in head:
        rows = list(storage.read_reviews(path).values())
        return rows[:limit] if limit else rows
    return list(load_reviews(path, limit=limit))


def _write_reviews(path: Path, reviews: list[Review]) -> None:
    storage.write_jsonl(
        path,
        (
            {
                "review_id": review.review_id,
                "product": review.product,
                "text": review.text,
                "rating": review.rating,
                "source": review.source,
                "truncated": review.truncated,
            }
            for review in reviews
        ),
    )


def run_pipeline(
    reviews: list[Review],
    *,
    client_kind: str,
    settings: Settings,
    out_path: Path,
    gate: bool = True,
    resume: bool = False,
    limit: int | None = None,
) -> dict[str, Extraction]:
    client = build_client(client_kind, settings)
    config = RunConfig(gate=gate)

    done: dict[str, Extraction] = {}
    if resume and out_path.exists():
        done = storage.read_extractions(out_path)

    todo = [review for review in reviews if review.review_id not in done]
    if limit:
        todo = todo[:limit]

    print(f"[run] client={client.name} reviews={len(reviews)} todo={len(todo)} gate={gate}")
    results: dict[str, Extraction] = dict(done)

    for index, review in enumerate(todo, start=1):
        extraction = extract_review(review, client, settings, config)
        results[review.review_id] = extraction
        storage.append_jsonl(out_path, extraction.to_dict())
        if index % 10 == 0 or index == len(todo):
            print(f"  {index}/{len(todo)} signals={extraction.n_signals}", flush=True)

    signals = sum(result.n_signals for result in results.values())
    cost = sum(result.cost_usd for result in results.values())
    errors = sum(1 for result in results.values() if result.error)
    print(f"[run] done reviews={len(results)} signals={signals} errors={errors} cost=${cost:.5f}")
    return results


def run_eval(
    *,
    gold_path: Path,
    pred_path: Path,
    reviews_path: Path,
    out_path: Path | None = None,
    meta_extra: dict | None = None,
) -> dict:
    reviews = storage.read_reviews(reviews_path)
    gold, problems = storage.load_gold(gold_path, reviews)
    pred = storage.read_extractions(pred_path)

    if problems:
        print(f"[eval] WARNING {len(problems)} gold annotation problem(s):")
        for problem in problems[:10]:
            print(f"  - {problem}")

    missing = sorted(set(gold) - set(pred))
    if missing:
        print(f"[eval] WARNING {len(missing)} gold reviews have no prediction")

    result = evaluate_all(gold, pred)
    result["notes"] = []
    if problems:
        result["notes"].append(f"{len(problems)} gold annotation problem(s) - see console output")
    if missing:
        result["notes"].append(f"{len(missing)} gold reviews missing from predictions")

    meta = {
        "model": next((e.model for e in pred.values() if e.model), "unknown"),
        "client": (meta_extra or {}).get("client", "unknown"),
        "gate": (meta_extra or {}).get("gate", True),
        "dataset": str(gold_path.name),
        "timestamp": _now(),
        "n": result["gate"]["n"],
        "span_verified": f"{result['reliability']['span_verified_rate'] * 100:.0f}%",
    }
    meta.update(meta_extra or {})

    print()
    print(console_summary(result, meta))

    out_path = out_path or REPORT_DIR / "eval_report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(result, meta), encoding="utf-8")
    print(f"\n[eval] report -> {out_path}")
    return result


def run_brief(
    *, pred_path: Path, reviews_path: Path, out_md: Path, out_html: Path | None = None
) -> list[dict]:
    reviews = storage.read_reviews(reviews_path)
    pred = storage.read_extractions(pred_path)
    cards = aggregate.build_cards(pred.values(), reviews)
    aggregate.write_brief(out_md, cards)
    print(f"[brief] {len(cards)} cards -> {out_md}")
    if out_html:
        signals = [signal for extraction in pred.values() for signal in extraction.signals]
        verified = sum(1 for signal in signals if signal.span_verified)
        rate = f"{verified / len(signals) * 100:.0f}%" if signals else "-"
        aggregate.write_dashboard(
            out_html,
            cards,
            {
                "model": next((e.model for e in pred.values() if e.model), ""),
                "timestamp": _now(),
                "span_verified": rate,
            },
        )
        print(f"[brief] dashboard -> {out_html}")
    return cards


def cmd_doctor(args: argparse.Namespace) -> int:
    """Plain check of everything a first real run needs, in order."""

    checks: list[tuple[bool, str, str]] = []

    checks.append(
        (sys.version_info >= (3, 10), f"Python {sys.version.split()[0]}", "需要 3.10 以上")
    )

    cwd = Path.cwd().resolve()
    checks.append((cwd == ROOT, f"当前目录：{cwd}", f"先执行 cd {ROOT}"))

    data_path = ROOT / "data" / "raw" / "electronics_sample.jsonl"
    count = 0
    if data_path.exists():
        with data_path.open("r", encoding="utf-8-sig") as handle:
            count = sum(1 for line in handle if line.strip())
    checks.append(
        (count > 0, f"数据文件 {data_path.name}：{count} 条", "运行 python scripts/fetch_sample.py")
    )

    env_path = ROOT / ".env"
    settings = Settings.from_env()
    checks.append((env_path.exists(), f".env 文件：{'有' if env_path.exists() else '没有'}", "运行 python scripts/set_key.py"))
    key = settings.api_key
    masked = f"{key[:6]}...{key[-4:]}" if len(key) > 12 else ("***" if key else "空")
    checks.append((bool(key), f"API key：{masked}", "运行 python scripts/set_key.py"))

    try:
        from .extract import load_prompt

        load_prompt("stage1")
        load_prompt("stage2")
        checks.append((True, "提示词可加载（prompts/）", ""))
    except Exception as exc:  # noqa: BLE001 - doctor must never crash
        checks.append((False, f"提示词加载失败：{exc}", "检查 prompts/ 目录是否完整"))

    print("环境检查\n")
    for good, label, hint in checks:
        print(f"  [{'ok' if good else '!!'}] {label}")
        if not good and hint:
            print(f"         -> {hint}")

    failed = [item for item in checks if not item[0]]
    print()
    if failed:
        print(f"还有 {len(failed)} 项没通过，按上面的 -> 处理，然后重新运行 doctor。")
        return 1

    print("全部通过。下一步跑 200 条试试：\n")
    print(
        f"  python -m oppintel.cli run --input data/raw/{data_path.name} "
        "--limit 200 --client deepseek --out-dir data/out/deepseek"
    )
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    out_dir = OUT_DIR / "demo"
    reviews_path = out_dir / "reviews.jsonl"
    pred_path = out_dir / "predictions.jsonl"

    reviews = [r for r in load_input(DEMO_RAW)]
    prepared = prepare_reviews(reviews, verbose=True)
    _write_reviews(reviews_path, prepared)
    if pred_path.exists():
        pred_path.unlink()

    run_pipeline(prepared, client_kind="heuristic", settings=settings, out_path=pred_path)

    print("\n" + "=" * 68)
    print("SMOKE TEST - the demo sample is synthetic and the predictions come")
    print("from the keyword baseline. These numbers prove the plumbing works,")
    print("not that the system is good. Replace the data and the client before")
    print("quoting any of it.")
    print("=" * 68 + "\n")

    run_eval(
        gold_path=DEMO_GOLD,
        pred_path=pred_path,
        reviews_path=reviews_path,
        out_path=REPORT_DIR / "eval_demo.md",
        meta_extra={"client": "heuristic-baseline", "gate": True, "synthetic": True},
    )
    run_brief(
        pred_path=pred_path,
        reviews_path=reviews_path,
        out_md=REPORT_DIR / "brief_demo.md",
        out_html=REPORT_DIR / "dashboard.html",
    )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    if args.model:
        settings.model = args.model
    out_dir = Path(args.out_dir)
    reviews_path = out_dir / "reviews.jsonl"
    pred_path = out_dir / "predictions.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)

    reviews = prepare_reviews(load_input(Path(args.input), args.limit), verbose=True)
    _write_reviews(reviews_path, reviews)

    # Appending to a previous run's file would silently mix two models in one
    # prediction set and make every comparison meaningless. Move it aside instead.
    if pred_path.exists() and not args.resume:
        backup = pred_path.with_name(f"predictions.{int(time.time())}.bak.jsonl")
        pred_path.rename(backup)
        print(f"[run] previous predictions moved to {backup.name}")

    try:
        run_pipeline(
            reviews,
            client_kind=args.client,
            settings=settings,
            out_path=pred_path,
            gate=not args.no_gate,
            resume=args.resume,
        )
    except LLMError as exc:
        print(f"[run] failed: {exc}", file=sys.stderr)
        return 2
    print(f"[run] predictions -> {pred_path}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    run_eval(
        gold_path=Path(args.gold),
        pred_path=Path(args.pred),
        reviews_path=Path(args.reviews),
        out_path=Path(args.out) if args.out else None,
        meta_extra={"client": args.client, "gate": True},
    )
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    run_brief(
        pred_path=Path(args.pred),
        reviews_path=Path(args.reviews),
        out_md=Path(args.out),
        out_html=Path(args.html) if args.html else None,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oppintel", description="LLM opportunity extraction from e-commerce reviews"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="offline end-to-end run on the synthetic sample")
    demo.set_defaults(func=cmd_demo)

    doctor = sub.add_parser("doctor", help="check the environment before a real run")
    doctor.set_defaults(func=cmd_doctor)

    run = sub.add_parser("run", help="extract signals from a review file")
    run.add_argument("--input", required=True, help="jsonl: Amazon reviews or review_id/product/text")
    run.add_argument("--out-dir", default=str(OUT_DIR / "run"))
    run.add_argument("--client", default="deepseek", choices=["deepseek", "heuristic"])
    run.add_argument("--model", default=None, help="override the model name")
    run.add_argument("--limit", type=int, default=None, help="cap the number of reviews")
    run.add_argument("--no-gate", action="store_true", help="skip stage 1 (single-call ablation)")
    run.add_argument("--resume", action="store_true", help="skip review ids already predicted")
    run.set_defaults(func=cmd_run)

    evaluate = sub.add_parser("eval", help="score predictions against gold labels")
    evaluate.add_argument("--gold", required=True)
    evaluate.add_argument("--pred", required=True)
    evaluate.add_argument("--reviews", required=True, help="the exact texts spans index into")
    evaluate.add_argument("--out", default=None)
    evaluate.add_argument("--client", default="unknown")
    evaluate.set_defaults(func=cmd_eval)

    brief = sub.add_parser("brief", help="aggregate signals into opportunity cards")
    brief.add_argument("--pred", required=True)
    brief.add_argument("--reviews", required=True)
    brief.add_argument("--out", default=str(REPORT_DIR / "brief.md"))
    brief.add_argument("--html", default=None)
    brief.set_defaults(func=cmd_brief)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
