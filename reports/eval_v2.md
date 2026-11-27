# Opportunity extraction - evaluation report

- **model**: `deepseek-flash`
- **client**: `deepseek`
- **gate**: True
- **dataset**: `gold_v1.jsonl`
- **run at**: 2026-11-27T16:28:20+08:00
- **build**: `uncommitted`

## Headline

| metric | value | notes |
|---|---|---|
| reviews | 60 | coverage 100.0% |
| gate F1 | 95.5% | P 100.0% / R 91.3% |
| signal micro-F1 | 78.1% | P 80.6% / R 75.8% |
| macro-F1 (category) | 85.7% |  |
| span exact match | 53.1% | token F1 69.6% |
| unsupported signals | 0.0% | quote not found in source |
| JSON valid | 100.0% |  |
| cost | $0.3690 | per 1k reviews, 1166 tok/review |
| p95 latency | 4022 ms |  |

## 1. Gate (binary decision)

| metric | value |
|---|---|
| n | 60 |
| TP / TN / FP / FN | 21 / 37 / 0 / 2 |
| precision | 100.0% |
| recall | 91.3% |
| F1 | 95.5% |
| accuracy | 96.7% |
| positive rate gold / pred | 38.3% / 35.0% |

## 2. Signal detection (set level)

Scored on distinct `(type, category)` pairs per review.

| metric | value |
|---|---|
| TP / FP / FN | 25 / 6 / 8 |
| precision | 80.6% |
| recall | 75.8% |
| F1 | 78.1% |
| gold signals | 33 |
| predicted signals | 31 |

## 3. Category quality

| category | support | P | R | F1 |
|---|---|---|---|---|
| quality | 11 | 90.9% | 90.9% | 90.9% |
| durability | 1 | 100.0% | 100.0% | 100.0% |
| battery | 2 | 100.0% | 50.0% | 66.7% |
| sizing | 2 | 100.0% | 100.0% | 100.0% |
| customer_service | 1 | 100.0% | 100.0% | 100.0% |
| price | 2 | 66.7% | 100.0% | 80.0% |
| setup | 5 | 75.0% | 60.0% | 66.7% |
| compatibility | 5 | 75.0% | 60.0% | 66.7% |
| other | 3 | 100.0% | 100.0% | 100.0% |

**macro-F1**: 85.7%

Top confusions (gold -> predicted, aligned pairs):

- `setup->quality` x1
- `sizing->price` x1
- `price->sizing` x1
- `quality->compatibility` x1
- `battery->quality` x1
- `customer_service->price` x1
- `quality->setup` x1
- `price->compatibility` x1

## 4. Evidence span

| metric | value |
|---|---|
| aligned pairs | 32 |
| exact match | 53.1% |
| token F1 | 69.6% |

## 5. Reliability

| metric | value |
|---|---|
| JSON valid rate | 100.0% |
| API error rate | 0.0% |
| gate pass rate | 33.5% |
| signals produced | 113 |
| span verified | 100.0% |
| unsupported (hallucinated) | 0.0% |
| dropped invalid signals | 0 |
| JSON repaired on retry | 0 |

## 6. Cost and latency

| metric | value |
|---|---|
| tokens per review | 1166 |
| cost per review | $0.00037 |
| cost per 1k reviews | $0.3690 |
| total tokens | 233123 |
| latency p50 | 1804 ms |
| latency p95 | 4022 ms |

> Prices come from `oppintel/config.py`; verify them against the provider's current pricing page before quoting a cost figure.
