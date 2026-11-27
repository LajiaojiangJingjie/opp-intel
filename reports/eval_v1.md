# Opportunity extraction - evaluation report

- **model**: `deepseek-flash`
- **client**: `deepseek`
- **gate**: True
- **dataset**: `gold_v1.jsonl`
- **run at**: 2026-11-27T16:17:40+08:00
- **build**: `uncommitted`

## Headline

| metric | value | notes |
|---|---|---|
| reviews | 60 | coverage 100.0% |
| gate F1 | 97.9% | P 95.8% / R 100.0% |
| signal micro-F1 | 67.5% | P 59.1% / R 78.8% |
| macro-F1 (category) | 64.9% |  |
| span exact match | 76.3% | token F1 81.4% |
| unsupported signals | 0.0% | quote not found in source |
| JSON valid | 100.0% |  |
| cost | $0.2828 | per 1k reviews, 799 tok/review |
| p95 latency | 4560 ms |  |

## 1. Gate (binary decision)

| metric | value |
|---|---|
| n | 60 |
| TP / TN / FP / FN | 23 / 36 / 1 / 0 |
| precision | 95.8% |
| recall | 100.0% |
| F1 | 97.9% |
| accuracy | 98.3% |
| positive rate gold / pred | 38.3% / 40.0% |

## 2. Signal detection (set level)

Scored on distinct `(type, category)` pairs per review.

| metric | value |
|---|---|
| TP / FP / FN | 26 / 18 / 7 |
| precision | 59.1% |
| recall | 78.8% |
| F1 | 67.5% |
| gold signals | 33 |
| predicted signals | 44 |

## 3. Category quality

| category | support | P | R | F1 |
|---|---|---|---|---|
| quality | 11 | 88.9% | 72.7% | 80.0% |
| durability | 1 | 100.0% | 100.0% | 100.0% |
| battery | 2 | 100.0% | 50.0% | 66.7% |
| sizing | 2 | 100.0% | 50.0% | 66.7% |
| shipping | 0 | 0.0% | 0.0% | 0.0% |
| customer_service | 1 | 100.0% | 100.0% | 100.0% |
| price | 2 | 66.7% | 100.0% | 80.0% |
| setup | 5 | 83.3% | 100.0% | 90.9% |
| compatibility | 5 | 45.5% | 100.0% | 62.5% |
| app_ux | 0 | 0.0% | 0.0% | 0.0% |
| other | 3 | 50.0% | 100.0% | 66.7% |

**macro-F1**: 64.9%

Top confusions (gold -> predicted, aligned pairs):

- `quality->compatibility` x4
- `quality->other` x3
- `sizing->price` x1
- `price->sizing` x1
- `battery->quality` x1
- `sizing->compatibility` x1
- `quality->setup` x1
- `customer_service->price` x1

## 4. Evidence span

| metric | value |
|---|---|
| aligned pairs | 38 |
| exact match | 76.3% |
| token F1 | 81.4% |

## 5. Reliability

| metric | value |
|---|---|
| JSON valid rate | 100.0% |
| API error rate | 0.0% |
| gate pass rate | 36.5% |
| signals produced | 158 |
| span verified | 100.0% |
| unsupported (hallucinated) | 0.0% |
| dropped invalid signals | 0 |
| JSON repaired on retry | 0 |

## 6. Cost and latency

| metric | value |
|---|---|
| tokens per review | 799 |
| cost per review | $0.00028 |
| cost per 1k reviews | $0.2828 |
| total tokens | 159818 |
| latency p50 | 2034 ms |
| latency p95 | 4560 ms |

> Prices come from `oppintel/config.py`; verify them against the provider's current pricing page before quoting a cost figure.
