# Opportunity extraction - evaluation report

- **model**: `deepseek-chat`
- **client**: `deepseek`
- **gate**: True
- **dataset**: `gold_v1.jsonl`
- **run at**: 2026-11-27T16:34:31+08:00
- **build**: `uncommitted`

## Headline

| metric | value | notes |
|---|---|---|
| reviews | 60 | coverage 100.0% |
| gate F1 | 100.0% | P 100.0% / R 100.0% |
| signal micro-F1 | 80.6% | P 79.4% / R 81.8% |
| macro-F1 (category) | 85.4% |  |
| span exact match | 57.1% | token F1 72.2% |
| unsupported signals | 0.0% | quote not found in source |
| JSON valid | 100.0% |  |
| cost | $0.1866 | per 1k reviews, 1238 tok/review |
| p95 latency | 1967 ms |  |

## 1. Gate (binary decision)

| metric | value |
|---|---|
| n | 60 |
| TP / TN / FP / FN | 23 / 37 / 0 / 0 |
| precision | 100.0% |
| recall | 100.0% |
| F1 | 100.0% |
| accuracy | 100.0% |
| positive rate gold / pred | 38.3% / 38.3% |

## 2. Signal detection (set level)

Scored on distinct `(type, category)` pairs per review.

| metric | value |
|---|---|
| TP / FP / FN | 27 / 7 / 6 |
| precision | 79.4% |
| recall | 81.8% |
| F1 | 80.6% |
| gold signals | 33 |
| predicted signals | 34 |

## 3. Category quality

| category | support | P | R | F1 |
|---|---|---|---|---|
| quality | 11 | 91.7% | 100.0% | 95.7% |
| durability | 1 | 100.0% | 100.0% | 100.0% |
| battery | 2 | 100.0% | 50.0% | 66.7% |
| sizing | 2 | 66.7% | 100.0% | 80.0% |
| customer_service | 1 | 100.0% | 100.0% | 100.0% |
| price | 2 | 66.7% | 100.0% | 80.0% |
| setup | 5 | 80.0% | 80.0% | 80.0% |
| compatibility | 5 | 75.0% | 60.0% | 66.7% |
| other | 3 | 100.0% | 100.0% | 100.0% |

**macro-F1**: 85.4%

Top confusions (gold -> predicted, aligned pairs):

- `customer_service->price` x1
- `sizing->price` x1
- `price->sizing` x1
- `quality->setup` x1
- `quality->compatibility` x1
- `compatibility->sizing` x1
- `battery->quality` x1
- `setup->quality` x1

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
| gate pass rate | 34.5% |
| signals produced | 116 |
| span verified | 100.0% |
| unsupported (hallucinated) | 0.0% |
| dropped invalid signals | 0 |
| JSON repaired on retry | 0 |

## 6. Cost and latency

| metric | value |
|---|---|
| tokens per review | 1238 |
| cost per review | $0.00019 |
| cost per 1k reviews | $0.1866 |
| total tokens | 247600 |
| latency p50 | 1670 ms |
| latency p95 | 1967 ms |

> Prices come from `oppintel/config.py`; verify them against the provider's current pricing page before quoting a cost figure.
