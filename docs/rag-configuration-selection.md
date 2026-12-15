# Retrieval configuration selection

Run the fixed benchmark without the search cache for each candidate count.
The AI worker and index must already be available. Run this manually on the
server when load permits. Each run executes all 40 queries.

```bash
mkdir -p /tmp/rag-benchmark
for k in 20 30 40 50 60 70; do
  RAG_RERANKER_CANDIDATES="$k" python manage.py evaluate_textbook_rag \
    --output "/tmp/rag-benchmark/k-$k.json" > /dev/null || break
done
python manage.py select_rag_configuration /tmp/rag-benchmark/k-*.json \
  --min-recall 0.8 --max-latency-ms 4000
```

The selector checks that reports share the benchmark, index generation and
retrieval settings. It rejects cached runs, incomplete reranking and duplicate
candidate counts. It maximizes Recall@10, MRR@10 and nDCG@10 while minimizing
p95 reranked retrieval latency. The selected point must have recall strictly
above the threshold and latency strictly below the limit. The result is null
when no measured point meets both constraints.

The reported latency covers retrieval and reranking. It excludes Qwen answer
generation and network time to the browser. The 40-query set is used for
configuration selection, so its score is not an independent estimate of
generalization. Evaluate the final configuration on a separate set before
making broader quality claims.
