# Evaluation report: testset_hybrid_rerank

- Date (UTC): 2026-12-23 05:34  |  git commit: `2c39a85`
- Questions: 45 (38 answerable, 8 of them Taglish; 7 out of scope)
- Embedder: `BAAI/bge-m3`  |  Re-ranker: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`  |  LLM + judge: `gemini-3.5-flash-lite`

## Retrieval (answerable questions, top 5)

| Mode | Hit@5 | MRR | Hit@5 English | Hit@5 Taglish | p50 latency | p95 latency |
|---|---|---|---|---|---|---|
| vector | 97.4% | 0.855 | 96.7% | 100.0% | 127 ms | 148 ms |
| hybrid | 100.0% | 0.819 | 100.0% | 100.0% | 123 ms | 140 ms |
| hybrid_rerank | 97.4% | 0.777 | 96.7% | 100.0% | 1898 ms | 2074 ms |

## Answers (hybrid_rerank, score gate at 0.0)

| Metric | Value |
|---|---|
| Correct (judge: yes) | 97.4% |
| Correct or partially correct | 97.4% |
| Faithful to sources (of answered) | 100.0% |
| Answers with a valid citation | 97.3% |
| Refusal accuracy (out-of-scope refused) | 100.0% |
| False refusals (answerable refused) | 2.6% |
| End-to-end latency p50 / p95 | 3392 ms / 8571 ms |
| Errors (Gemini unavailable) | 0 |

## Score-gate tuning (replayed, no extra API calls)

| Threshold | Answerable wrongly refused | Out-of-scope refused | Gemini calls saved |
|---|---|---|---|
| -4 | 1/38 | 7/7 | 0 |
| -3 | 1/38 | 7/7 | 0 |
| -2 | 1/38 | 7/7 | 4 |
| -1.5 | 1/38 | 7/7 | 4 |
| -1 | 1/38 | 7/7 | 4 |
| -0.5 | 1/38 | 7/7 | 4 |
| 0 | 1/38 | 7/7 | 5 |
| 0.5 | 1/38 | 7/7 | 6 |
| 1 | 2/38 | 7/7 | 7 |
| 1.5 | 2/38 | 7/7 | 7 |
| 2 | 3/38 | 7/7 | 8 |
| 3 | 6/38 | 7/7 | 12 |

## Questions to look at

| id | top score | what happened | judge's reason |
|---|---|---|---|
| q08 | 3.72 | refused (should answer) |  |
