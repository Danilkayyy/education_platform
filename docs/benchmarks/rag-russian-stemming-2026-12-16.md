# Russian BM25 stemming experiment, 2026-12-16

## Setup

Compared the current lexical analyzer with its pre-change version on the same server, 40 fixed questions, the same Chroma index (1,329 fragments), the same benchmark file, and the same reranker settings. The baseline analyzer is taken from commit `20326ab`; the candidate uses Russian Snowball stemming for Cyrillic words. Technical identifiers, formulas, and standards keep their exact tokens. Search caching was disabled.

The fixed retrieval profile was dense candidates 50, lexical candidates 50, lexical RRF weight 0.75, RRF rank constant 3, reranker candidate limit K=50. The reranker was `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, revision `1427fd652930e4ba29e8149678df786c240d8825`, max length 192, batch size 32, two CPU threads.

## Results

| Analyzer | Recall@10 | MRR@10 | nDCG@10 | p50 retrieval | p95 retrieval | Mean retrieval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before stemming | 0.8250 | 0.5260 | 0.5963 | 3443.4 ms | 3656.7 ms | 3516.1 ms |
| Russian stemming | 0.8250 | 0.5395 | 0.6082 | 3501.1 ms | 3835.8 ms | 3594.1 ms |
| Difference | 0.0000 | +0.0135 | +0.0119 | +57.7 ms | +179.1 ms | +78.0 ms |

Recall stayed unchanged. Reciprocal rank and nDCG improved on this fixed query set. Measured p95 remained below the project limit of 4,000 ms, with 164.2 ms of headroom in this run.

## Validation and limits

The full Django suite passed: 275 tests, with no pending model migrations. The measured gold page is a table-of-contents section start page, not a manually judged supporting-page label. The comparison consists of one run per analyzer; the 40-query sample does not establish statistical significance. The timings are retrieval plus reranking, not Qwen answer generation. The raw machine-readable output, including development and holdout splits and benchmark fingerprint, is in the adjacent JSON file.
