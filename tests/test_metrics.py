"""Fast tests for metrics.py: the math behind the evaluation. No models, no API."""

from src.metrics import final_refused, first_hit_rank, gate_table, is_hit, percentile, reciprocal_rank

SOURCES = [{"doc_id": "ra11210", "pages": [10, 11]}, {"doc_id": "la21", "pages": [4]}]


def chunk(doc_id, start, end=None):
    return {"doc_id": doc_id, "page_start": start, "page_end": end or start}


def test_is_hit_needs_right_doc_and_overlapping_page():
    assert is_hit(chunk("ra11210", 11), SOURCES)
    assert is_hit(chunk("ra11210", 9, 10), SOURCES)       # a chunk spanning pages 9-10 overlaps page 10
    assert not is_hit(chunk("ra11210", 12), SOURCES)      # right doc, wrong page
    assert not is_hit(chunk("ra8187", 10), SOURCES)       # right page number, wrong doc


def test_first_hit_rank_and_reciprocal_rank():
    chunks = [chunk("ra8187", 1), chunk("la21", 3), chunk("la21", 4), chunk("ra11210", 10)]
    assert first_hit_rank(chunks, SOURCES) == 3           # the FIRST correct one counts
    assert first_hit_rank(chunks[:2], SOURCES) is None
    assert reciprocal_rank(1) == 1.0
    assert reciprocal_rank(4) == 0.25
    assert reciprocal_rank(None) == 0.0


def test_percentile_nearest_rank():
    values = list(range(1, 101))                          # 1..100
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95
    assert percentile([7.0], 95) == 7.0


def test_gate_replay_counts_both_refusal_layers():
    rows = [
        {"answerable": True, "top_score": 5.0, "llm_refused": False},   # answered fine
        {"answerable": True, "top_score": 0.5, "llm_refused": False},   # weak score, still answerable
        {"answerable": False, "top_score": -2.0, "llm_refused": False}, # gate should catch this
        {"answerable": False, "top_score": 1.0, "llm_refused": True},   # Gemini catches this
    ]
    assert final_refused(rows[2], threshold=0) and not final_refused(rows[2], threshold=-3)
    table = {t["threshold"]: t for t in gate_table(rows, [-3, 0, 1])}
    assert table[-3]["unanswerable_refused"] == 1 and table[-3]["answerable_refused"] == 0
    assert table[0]["unanswerable_refused"] == 2 and table[0]["answerable_refused"] == 0
    assert table[1]["answerable_refused"] == 1                          # too strict: blocks a good one
    assert table[1]["llm_calls_saved"] == 2
