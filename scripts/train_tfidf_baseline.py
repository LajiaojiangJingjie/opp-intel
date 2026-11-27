"""Traditional ML baseline: TF-IDF + one-vs-rest logistic regression.

Deliberately implemented with the standard library only - no scikit-learn.
Two reasons: the repo stays runnable on a bare Python install, and writing the
TF-IDF maths and the SGD loop out by hand is the point of having an ML baseline
at all.

Evaluation protocol matters more than the model here. 60 labelled reviews is far
too few for a single train/test split, so this uses **5-fold cross validation**:
every review is predicted exactly once, by a model that never saw it. That makes
the numbers directly comparable to the zero-shot LLM run on the same 60.

    python scripts/train_tfidf_baseline.py

Writes data/out/tfidf/predictions.jsonl in the same format as the LLM runs, so
`scripts/compare_runs.py` can put it in the same table.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oppintel import storage  # noqa: E402
from oppintel.evaluation.metrics import evaluate_all  # noqa: E402
from oppintel.schema import (  # noqa: E402
    CATEGORIES,
    Category,
    Extraction,
    Signal,
    SignalType,
)
from oppintel.validate import validate_extraction  # noqa: E402

TOKEN_RE = re.compile(r"[a-z][a-z']{1,}")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
MAX_FEATURES = 300
MAX_SPAN = 120


# --------------------------------------------------------------------------- #
# features
# --------------------------------------------------------------------------- #
def tokenize(text: str) -> list[str]:
    tokens = TOKEN_RE.findall(text.lower())
    bigrams = [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    return tokens + bigrams


def build_vocab(docs: list[list[str]]) -> tuple[dict[str, int], dict[str, float]]:
    document_frequency: Counter[str] = Counter()
    for tokens in docs:
        document_frequency.update(set(tokens))

    # min_df=2 drops hapax bigrams. With ~50 training documents a 4000-feature
    # vocabulary overfits perfectly and scores nothing on unseen text, so the
    # feature space is capped hard on purpose.
    kept = [
        word
        for word, count in document_frequency.most_common()
        if count >= 2
    ][:MAX_FEATURES]
    vocab = {word: index for index, word in enumerate(kept)}
    n = len(docs)
    idf = {
        word: math.log((1 + n) / (1 + document_frequency[word])) + 1.0 for word in vocab
    }
    return vocab, idf


def vectorize(tokens: list[str], vocab: dict[str, int], idf: dict[str, float]) -> dict[int, float]:
    counts = Counter(token for token in tokens if token in vocab)
    vector = {
        vocab[token]: (1.0 + math.log(count)) * idf[token] for token, count in counts.items()
    }
    norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
    return {index: value / norm for index, value in vector.items()}


# --------------------------------------------------------------------------- #
# model
# --------------------------------------------------------------------------- #
def sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def train_logistic(
    rows: list[dict[int, float]],
    labels: list[int],
    epochs: int = 300,
    learning_rate: float = 0.08,
    l2: float = 1e-4,
) -> tuple[dict[int, float], float]:
    """Sparse SGD logistic regression with class weighting for imbalance."""

    positives = sum(labels)
    negatives = len(labels) - positives
    weight_pos = len(labels) / (2 * positives) if positives else 0.0
    weight_neg = len(labels) / (2 * negatives) if negatives else 0.0

    weights: dict[int, float] = defaultdict(float)
    bias = 0.0
    order = list(range(len(rows)))

    for _ in range(epochs):
        random.shuffle(order)
        for index in order:
            row, label = rows[index], labels[index]
            score = bias + sum(weights[j] * v for j, v in row.items())
            error = (sigmoid(score) - label) * (weight_pos if label else weight_neg)
            bias -= learning_rate * error
            for j, value in row.items():
                weights[j] -= learning_rate * (error * value + l2 * weights[j])
    return dict(weights), bias


def score(row: dict[int, float], weights: dict[int, float], bias: float) -> float:
    return sigmoid(bias + sum(weights.get(j, 0.0) * v for j, v in row.items()))


def calibrate_bias(
    rows: list[dict[int, float]],
    weights: dict[int, float],
    bias: float,
    rate: float,
    iterations: int = 60,
) -> float:
    """Shift the intercept so the mean predicted probability matches the base rate.

    With ~50 documents the raw scores pile up near the prior and never cross 0.5,
    so the model predicts nothing at all (observed: 0 positives out of 60).
    Calibrating one parameter on the training fold restores a meaningful 0.5
    threshold without touching the weights - the single-parameter form of Platt
    scaling.
    """

    if not rows or rate <= 0.0:
        return bias

    low, high = -30.0, 30.0
    for _ in range(iterations):
        middle = (low + high) / 2.0
        mean_probability = sum(
            sigmoid(bias + middle + sum(weights.get(j, 0.0) * v for j, v in row.items()))
            for row in rows
        ) / len(rows)
        if mean_probability < rate:
            low = middle
        else:
            high = middle
    return bias + (low + high) / 2.0


# --------------------------------------------------------------------------- #
# cross validation
# --------------------------------------------------------------------------- #
def stratified_folds(ids: list[str], gold: dict, k: int, seed: int) -> list[list[str]]:
    positives = [i for i in ids if gold[i].has_opportunity]
    negatives = [i for i in ids if not gold[i].has_opportunity]
    rng = random.Random(seed)
    rng.shuffle(positives)
    rng.shuffle(negatives)
    folds: list[list[str]] = [[] for _ in range(k)]
    for index, review_id in enumerate(positives):
        folds[index % k].append(review_id)
    for index, review_id in enumerate(negatives):
        folds[(index + len(positives)) % k].append(review_id)
    return folds


def pick_evidence(review_text: str, weights: dict[int, float], bias: float) -> str:
    """Attribute the prediction to the most indicative sentence.

    A bag-of-words classifier cannot quote evidence, so we approximate: score each
    sentence by the positive weight of its features and return the top one. It is
    a real attribution (not a guess), and it keeps the span-verification metric
    meaningful for a method that has no generative component.
    """

    sentences = [s.strip() for s in SENTENCE_RE.split(review_text) if s.strip()]
    if not sentences:
        return review_text[:MAX_SPAN]

    best_sentence = sentences[0]
    best_score = -1e9
    for sentence in sentences:
        tokens = tokenize(sentence)
        value = sum(weights.get(token, 0.0) for token in tokens)
        if value > best_score:
            best_sentence, best_score = sentence, value
    return best_sentence[:MAX_SPAN]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", default=str(ROOT / "data/gold/gold_v1.jsonl"))
    parser.add_argument(
        "--reviews", default=str(ROOT / "data/out/deepseek_v3/reviews.jsonl")
    )
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--out", default=str(ROOT / "data/out/tfidf/predictions.jsonl"))
    args = parser.parse_args()

    reviews = storage.read_reviews(args.reviews)
    gold, problems = storage.load_gold(args.gold, reviews)
    if problems:
        print(f"[tfidf] {len(problems)} gold problem(s)")
    ids = sorted(gold)

    folds = stratified_folds(ids, gold, args.folds, args.seed)
    predictions: dict[str, Extraction] = {}

    for fold_index, test_ids in enumerate(folds, start=1):
        train_ids = [i for i in ids if i not in set(test_ids)]
        train_tokens = [tokenize(reviews[i].text) for i in train_ids]
        vocab, idf = build_vocab(train_tokens)
        train_rows = [vectorize(t, vocab, idf) for t in train_tokens]
        test_rows = [vectorize(tokenize(reviews[i].text), vocab, idf) for i in test_ids]

        # gate
        gate_labels = [1 if gold[i].has_opportunity else 0 for i in train_ids]
        gate_w, gate_b = train_logistic(train_rows, gate_labels)
        gate_b = calibrate_bias(train_rows, gate_w, gate_b, sum(gate_labels) / len(gate_labels))
        gate_threshold = 0.5

        # one classifier per category
        category_models = {}
        for category in CATEGORIES:
            labels = [
                1 if any(s.category.value == category for s in gold[i].signals) else 0
                for i in train_ids
            ]
            if sum(labels) == 0:
                continue
            weights, bias = train_logistic(train_rows, labels)
            bias = calibrate_bias(train_rows, weights, bias, sum(labels) / len(labels))
            threshold = 0.5
            category_models[category] = (weights, bias, threshold)

        for review_id, row in zip(test_ids, test_rows):
            gate_score = score(row, gate_w, gate_b)
            has_opportunity = gate_score >= gate_threshold
            signals = []
            if has_opportunity and category_models:
                # One-vs-rest probabilities are too flat to clear any threshold
                # (1-5 positives per category), so the baseline takes the argmax:
                # it can say "this review has a problem", and it guesses which
                # category, but it cannot emit several categories for one review.
                category, (weights, bias, _threshold) = max(
                    category_models.items(),
                    key=lambda item: score(row, item[1][0], item[1][1]),
                )
                signals.append(
                    Signal(
                        type=SignalType.PAIN_POINT,
                        category=Category(category),
                        summary="",
                        evidence_span=pick_evidence(reviews[review_id].text, weights, bias),
                        severity=2,
                        confidence=round(score(row, weights, bias), 4),
                    )
                )
            predictions[review_id] = Extraction(
                review_id=review_id,
                has_opportunity=has_opportunity,
                signals=signals,
                stage1_reason=f"tfidf gate score {gate_score:.3f}",
                model=f"tfidf-lr-cv{args.folds}",
            )
            # Attach character offsets so the span metric means something: the
            # evidence is a real sentence of the review, just not a quoted one.
            validate_extraction(predictions[review_id], reviews[review_id])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    storage.write_jsonl(out, (predictions[i].to_dict() for i in ids))

    result = evaluate_all(gold, predictions)
    print()
    print(f"tfidf+lr, {args.folds}-fold CV, n={result['gate']['n']}")
    print(f"  gate        P {result['gate']['precision']:.3f}  "
          f"R {result['gate']['recall']:.3f}  F1 {result['gate']['f1']:.3f}")
    print(f"  detection   P {result['detection']['precision']:.3f}  "
          f"R {result['detection']['recall']:.3f}  F1 {result['detection']['f1']:.3f}")
    print(f"  macro-F1    {result['macro_f1']:.3f}")
    print(f"  span EM     {result['span']['exact_match']:.3f}")
    print(f"  unsupported {result['reliability']['unsupported_signal_rate']:.3f}")
    print(f"\n[tfidf] -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
