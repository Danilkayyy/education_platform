# Reranker candidate sweep, 2026-12-16

All points use the same uncached 40-query benchmark, textbook index, E5 + BM25 profile, and pinned cross-encoder. Latency is p95 for retrieval plus reranking, not Qwen generation or browser delivery.

| K | Recall@10 | MRR@10 | nDCG@10 | p95, ms | Feasible |
|---:|---:|---:|---:|---:|:---:|
| 20 | 0.800 | 0.5385 | 0.6005 | 1420.6 | no |
| 30 | 0.775 | 0.5181 | 0.5795 | 2190.1 | no |
| 40 | 0.800 | 0.5372 | 0.5992 | 2816.6 | no |
| 50 | 0.825 | 0.5260 | 0.5963 | 3471.0 | yes |
| 60 | 0.825 | 0.5230 | 0.5937 | 4194.4 | no |
| 70 | 0.750 | 0.5151 | 0.5716 | 4835.0 | no |

K=50 is the only measured point satisfying both strict bounds. K=20 and K=40 reach exactly 0.80 recall, so they do not satisfy the requirement Recall@10 > 0.80. K=30 and K=70 have lower recall. K=60 reaches 0.825 recall but its p95 is 4,194.4 ms, above the 4,000 ms limit. K=50 therefore remains the selected operating point for this benchmark.

The benchmark gold label is the start page of the table-of-contents section, used as a proxy; it is not a manually judged set of every page that supports each answer. The 10-query holdout is part of the same benchmark and is not an independent external validation set. Raw split metrics and run fingerprints are in `rag-k-sweep-2026-12-16.json`.
