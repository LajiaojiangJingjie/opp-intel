# Opportunity extraction - evaluation report

- **model**: `deepseek-chat`
- **client**: `deepseek`
- **gate**: True
- **dataset**: `gold_v1.jsonl`
- **run at**: 2026-11-27T16:58:35+08:00
- **build**: `uncommitted`

## Headline

| metric | value | notes |
|---|---|---|
| reviews | 60 | coverage 100.0% |
| gate F1 | 92.0% | P 85.2% / R 100.0% |
| signal micro-F1 | 76.1% | P 71.1% / R 81.8% |
| macro-F1 (category) | 81.6% |  |
| span exact match | 57.1% | token F1 72.2% |
| unsupported signals | 0.0% | quote not found in source |
| JSON valid | 100.0% |  |
| cost | $0.3187 | per 1k reviews, 1819 tok/review |
| p95 latency | 1985 ms |  |

## 1. Gate (binary decision)

| metric | value |
|---|---|
| n | 60 |
| TP / TN / FP / FN | 23 / 33 / 4 / 0 |
| precision | 85.2% |
| recall | 100.0% |
| F1 | 92.0% |
| accuracy | 93.3% |
| positive rate gold / pred | 38.3% / 45.0% |

## 2. Signal detection (set level)

Scored on distinct `(type, category)` pairs per review.

| metric | value |
|---|---|
| TP / FP / FN | 27 / 11 / 6 |
| precision | 71.1% |
| recall | 81.8% |
| F1 | 76.1% |
| gold signals | 33 |
| predicted signals | 38 |

## 3. Category quality

| category | support | P | R | F1 |
|---|---|---|---|---|
| quality | 11 | 78.6% | 100.0% | 88.0% |
| durability | 1 | 100.0% | 100.0% | 100.0% |
| battery | 2 | 100.0% | 50.0% | 66.7% |
| sizing | 2 | 50.0% | 100.0% | 66.7% |
| customer_service | 1 | 100.0% | 100.0% | 100.0% |
| price | 2 | 50.0% | 100.0% | 66.7% |
| setup | 5 | 80.0% | 80.0% | 80.0% |
| compatibility | 5 | 75.0% | 60.0% | 66.7% |
| other | 3 | 100.0% | 100.0% | 100.0% |

**macro-F1**: 81.6%

Top confusions (gold -> predicted, aligned pairs):

- `quality->setup` x1
- `compatibility->sizing` x1
- `sizing->price` x1
- `price->sizing` x1
- `battery->quality` x1
- `customer_service->price` x1
- `price->compatibility` x1
- `quality->compatibility` x1

## 4. Evidence span

| metric | value |
|---|---|
| aligned pairs | 35 |
| exact match | 57.1% |
| token F1 | 72.2% |

## 5. Reliability

| metric | value |
|---|---|
| JSON valid rate | 100.0% |
| API error rate | 0.0% |
| gate pass rate | 41.5% |
| signals produced | 132 |
| span verified | 100.0% |
| unsupported (hallucinated) | 0.0% |
| dropped invalid signals | 0 |
| JSON repaired on retry | 0 |

## 6. Cost and latency

| metric | value |
|---|---|
| tokens per review | 1819 |
| cost per review | $0.00032 |
| cost per 1k reviews | $0.3187 |
| total tokens | 363748 |
| latency p50 | 1612 ms |
| latency p95 | 1985 ms |

> Prices come from `oppintel/config.py`; verify them against the provider's current pricing page before quoting a cost figure.
