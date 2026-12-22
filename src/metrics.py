"""
metrics.py - Phase 7: the small math functions behind the evaluation.

Kept separate from run_eval.py (and free of model imports) so they can be
unit-tested in milliseconds.

Terms:
    hit@k   - did ANY of the top k chunks come from the right document AND
              the right page(s)? Averaged over questions = "hit rate".
    MRR     - Mean Reciprocal Rank: 1/rank of the FIRST correct chunk
              (rank 1 -> 1.0, rank 2 -> 0.5, rank 5 -> 0.2, missing -> 0).
              Rewards putting the right chunk near the top, not just in the top k.
    p50/p95 - percentiles: 50% of requests were faster than p50 (the "typical"
              speed); 95% were faster than p95 (the "slow but not worst" speed).
"""

import math


def is_hit(chunk: dict, sources: list[dict]) -> bool:
    """Is this chunk from one of the expected documents, overlapping an expected page?"""
    for src in sources:
        if chunk["doc_id"] != src["doc_id"]:
            continue
        chunk_pages = set(range(chunk["page_start"], chunk["page_end"] + 1))
        if chunk_pages & set(src["pages"]):
            return True
    return False


def first_hit_rank(chunks: list[dict], sources: list[dict]) -> int | None:
    """Rank (1 = best) of the first correct chunk, or None if no chunk is correct."""
    for rank, chunk in enumerate(chunks, start=1):
        if is_hit(chunk, sources):
            return rank
    return None


def reciprocal_rank(rank: int | None) -> float:
    return 0.0 if rank is None else 1.0 / rank


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile: simple and exact for small lists (no numpy needed)."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    index = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[index]


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def final_refused(row: dict, threshold: float) -> bool:
    """
    Replay the app's two refusal layers for one question at a given gate threshold:
        layer 1 - score gate: re-ranker top score below the threshold -> refuse
        layer 2 - Gemini answered with the refusal sentence -> refuse
    `row` needs "top_score" and "llm_refused" (both saved by run_eval.py).
    """
    return row["top_score"] < threshold or row["llm_refused"]


def gate_table(rows: list[dict], thresholds: list[float]) -> list[dict]:
    """
    For each candidate threshold, count what the whole system would do:
      answerable_refused   - good questions we would wrongly refuse (bad)
      unanswerable_refused - out-of-scope questions we correctly refuse (good)
      llm_calls_saved      - questions refused by the gate (no Gemini call needed)
    """
    table = []
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    for t in thresholds:
        table.append({
            "threshold": t,
            "answerable_refused": sum(final_refused(r, t) for r in answerable),
            "unanswerable_refused": sum(final_refused(r, t) for r in unanswerable),
            "llm_calls_saved": sum(r["top_score"] < t for r in rows),
            "n_answerable": len(answerable),
            "n_unanswerable": len(unanswerable),
        })
    return table
