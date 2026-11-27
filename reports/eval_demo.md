# Opportunity extraction - evaluation report

- **model**: `heuristic-baseline`
- **client**: `heuristic-baseline`
- **gate**: True
- **dataset**: `demo_gold.jsonl`
- **run at**: 2026-11-23T11:04:52+08:00
- **build**: `uncommitted`

## Headline

| metric | value | notes |
|---|---|---|
| reviews | 12 | coverage 100.0% |
| gate F1 | 100.0% | P 100.0% / R 100.0% |
| signal micro-F1 | 64.7% | P 61.1% / R 68.8% |
| macro-F1 (category) | 72.4% |  |
| span exact match | 6.7% | token F1 68.3% |
| unsupported signals | 0.0% | quote not found in source |
| JSON valid | 100.0% |  |
| cost | $0.0000 | per 1k reviews, 999 tok/review |
| p95 latency | 0 ms |  |

## 1. Gate (binary decision)

| metric | value |
|---|---|
| n | 12 |
| TP / TN / FP / FN | 9 / 3 / 0 / 0 |
| precision | 100.0% |
| recall | 100.0% |
| F1 | 100.0% |
| accuracy | 100.0% |
| positive rate gold / pred | 75.0% / 75.0% |

## 2. Signal detection (set level)

Scored on distinct `(type, category)` pairs per review.

| metric | value |
|---|---|
| TP / FP / FN | 11 / 7 / 5 |
| precision | 61.1% |
| recall | 68.8% |
| F1 | 64.7% |
| gold signals | 16 |
| predicted signals | 18 |

## 3. Category quality

| category | support | P | R | F1 |
|---|---|---|---|---|
| quality | 4 | 66.7% | 50.0% | 57.1% |
| durability | 1 | 100.0% | 100.0% | 100.0% |
| battery | 1 | 50.0% | 100.0% | 66.7% |
| sizing | 1 | 100.0% | 100.0% | 100.0% |
| shipping | 1 | 100.0% | 100.0% | 100.0% |
| packaging | 1 | 100.0% | 100.0% | 100.0% |
| customer_service | 1 | 0.0% | 0.0% | 0.0% |
| setup | 1 | 100.0% | 100.0% | 100.0% |
| app_ux | 2 | 100.0% | 100.0% | 100.0% |
| other | 0 | 0.0% | 0.0% | 0.0% |

**macro-F1**: 72.4%

Top confusions (gold -> predicted, aligned pairs):

- `quality->other` x1
- `quality->battery` x1
- `customer_service->other` x1
- `battery->other` x1

## 4. Evidence span

| metric | value |
|---|---|
| aligned pairs | 15 |
| exact match | 6.7% |
| token F1 | 68.3% |

## 5. Reliability

| metric | value |
|---|---|
| JSON valid rate | 100.0% |
| API error rate | 0.0% |
| gate pass rate | 75.0% |
| signals produced | 18 |
| span verified | 100.0% |
| unsupported (hallucinated) | 0.0% |
| dropped invalid signals | 0 |
| JSON repaired on retry | 0 |

## 6. Cost and latency

| metric | value |
|---|---|
| tokens per review | 999 |
| cost per review | $0.0000 |
| cost per 1k reviews | $0.0000 |
| total tokens | 11990 |
| latency p50 | 0 ms |
| latency p95 | 0 ms |

> Prices come from `oppintel/config.py`; verify them against the provider's current pricing page before quoting a cost figure.
