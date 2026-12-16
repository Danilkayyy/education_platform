# Fixed-query RAG diagnostics, 2026-12-16

The optional diagnostic run used the same 40-question benchmark, 1,329-fragment Chroma index, and K=50 profile as the stemming comparison. It returned per-query top-ten metadata without storing textbook fragment text.

## Summary

- Exact TOC-start-page Recall@10: 0.825.
- Section Recall@10: 0.975.
- Queries missing their exact target page from the top ten: 7 of 40.
- Of those, 6 target sections appear within the top ten; one falls to rank 20 after reranking (it was rank 7 before reranking).
- Retrieval-plus-reranking p95: 3624.6 ms.

## Exact-page misses

| # | Query | Gold page / section | Page rank | Section rank | First top-ten page in target section |
| ---: | --- | --- | ---: | ---: | ---: |
| 7 | Как рассчитывают тонкостенную цилиндрическую оболочку аппарата под давлением? | 42 / 2.2 | 25 | 6 | 52 |
| 12 | Что учитывают при расчете толстостенного сосуда под давлением? | 150 / 2.7 | 13 | 4 | 156 |
| 18 | Какие нагрузки вызывают колебания валов? | 199 / 3.4 | 22 | 2 | 200 |
| 26 | Как сортируют частицы сыпучего материала по размеру? | 332 / 4.4 | 11 | 2 | 344 |
| 28 | Как очищают газ от пыли и аэрозольных капель? | 416 / 5.2 | 37 | 1 | 450 |
| 36 | Какие факторы химического процесса влияют на выбор оборудования? | 733 / 8.1 | not in top 50 | 20 | — |
| 40 | Какая трубопроводная арматура регулирует и перекрывает поток? | 921 / 10.3 | 12 | 1 | 926 |

## Interpretation

The exact-page score is stricter than the section score because the benchmark labels each question with the table-of-contents start page. Six of seven exact-page misses still return the target section within the top ten, but this metadata match alone does not prove that the returned page contains the supporting passage. Those cases need page-level review before changing gold labels. In the remaining case, the gold page is absent from the returned candidate pool and the target section moves from rank 7 to rank 20 after reranking, making it a clear reranker diagnostic.

The adjacent JSON stores the full fixed-set diagnostic output, benchmark fingerprint, retrieval profile, and top-ten page/section metadata for both retrieval stages.
