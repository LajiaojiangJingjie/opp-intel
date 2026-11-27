# Run comparison

gold: `data/gold/gold_v1.jsonl` · reviews: `data/out/deepseek_v3/reviews.jsonl`

| run | model | n | gate F1 | detection F1 | det P | det R | macro F1 | span EM | span tokF1 | unsupported | $/1k |
|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | heuristic-baseline | 60 | 0.646 | 0.111 | 0.088 | 0.152 | 0.109 | 0.036 | 0.267 | 0.000 | $0.0000 |
| tfidf-lr | tfidf-lr-cv5 | 60 | 0.683 | 0.196 | 0.278 | 0.152 | 0.066 | 0.000 | 0.276 | 0.000 | $0.0000 |
| llm-v1 | deepseek-flash | 60 | 0.979 | 0.675 | 0.591 | 0.788 | 0.649 | 0.763 | 0.814 | 0.000 | $0.2828 |
| llm-v3 | deepseek-chat | 60 | 1.000 | 0.806 | 0.794 | 0.818 | 0.854 | 0.571 | 0.722 | 0.000 | $0.3893 |

> `$/1k` is recomputed from tokens at the configured unit prices, so a run that hit the prompt cache still shows its true per-review cost.

