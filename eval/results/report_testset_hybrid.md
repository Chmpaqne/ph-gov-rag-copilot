# Evaluation report: testset_hybrid

- Date (UTC): 2026-12-23 05:21  |  git commit: `3e3ae59`
- Questions: 45 (38 answerable, 8 of them Taglish; 7 out of scope)
- Embedder: `BAAI/bge-m3`  |  Re-ranker: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`  |  LLM + judge: `gemini-3.5-flash-lite`

## Retrieval (answerable questions, top 5)

| Mode | Hit@5 | MRR | Hit@5 English | Hit@5 Taglish | p50 latency | p95 latency |
|---|---|---|---|---|---|---|
| vector | 97.4% | 0.855 | 96.7% | 100.0% | 127 ms | 141 ms |
| hybrid | 100.0% | 0.819 | 100.0% | 100.0% | 124 ms | 141 ms |
| hybrid_rerank | 97.4% | 0.777 | 96.7% | 100.0% | 1911 ms | 2054 ms |

## Answers (hybrid, score gate off)

| Metric | Value |
|---|---|
| Correct (judge: yes) | 100.0% |
| Correct or partially correct | 100.0% |
| Faithful to sources (of answered) | 100.0% |
| Answers with a valid citation | 100.0% |
| Refusal accuracy (out-of-scope refused) | 100.0% |
| False refusals (answerable refused) | 0.0% |
| End-to-end latency p50 / p95 | 1177 ms / 1932 ms |
| Errors (Gemini unavailable) | 0 |

## Questions to look at

| id | top score | what happened | judge's reason |
|---|---|---|---|
