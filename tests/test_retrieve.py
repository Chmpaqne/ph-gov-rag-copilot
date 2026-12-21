"""
Automated tests (pytest). Run from the project root:   pytest -v

A "unit test" is a tiny program that checks one piece of code and passes
or fails on its own. If a later change breaks something, a test turns red.

Fast tests need nothing. Slow tests need the built index and the models,
so they are skipped automatically when the index is missing (e.g. in CI).
"""

import json

import pytest

from src.build_index import tokenize
from src.config import settings
from src.retrieve import MODES, rrf_merge

INDEX_READY = settings.chunks_path.exists() and settings.bm25_path.exists()
needs_index = pytest.mark.skipif(not INDEX_READY, reason="index not built (run src.ingest and src.build_index)")


# ---------------------------------------------------------------- fast tests
def test_tokenize_keeps_law_numbers():
    assert tokenize("RA 11210, Sec. 5") == ["ra", "11210", "sec", "5"]


def test_rrf_rewards_items_high_in_both_lists():
    # "a" is #1 and #2; "c" is #3 and #1; "b" and "d" appear only once
    merged = rrf_merge([["a", "b", "c"], ["c", "a", "d"]], k=60)
    order = [item for item, _ in merged]
    assert order == ["a", "c", "b", "d"]


def test_rrf_score_formula():
    # One list, item at rank 1 -> 1 / (60 + 1)
    [(item, score)] = rrf_merge([["x"]], k=60)
    assert item == "x"
    assert score == pytest.approx(1 / 61)


# ---------------------------------------------------------------- data tests
@needs_index
def test_every_chunk_has_required_metadata():
    with open(settings.chunks_path, encoding="utf-8") as f:
        chunks = [json.loads(line) for line in f]
    assert len(chunks) > 0
    for c in chunks:
        assert c["text"].strip(), c["chunk_id"]
        assert c["title"], c["chunk_id"]
        assert c["url"].startswith("http"), c["chunk_id"]
        assert 1 <= c["page_start"] <= c["page_end"], c["chunk_id"]


# ---------------------------------------------------------------- slow tests
@pytest.fixture(scope="module")
def retriever():
    """Load the Retriever once for all slow tests in this file."""
    from src.retrieve import Retriever
    r = Retriever()
    yield r          # tests run here
    r.close()        # then clean up once


@needs_index
@pytest.mark.parametrize("mode", MODES)
def test_search_returns_five_ranked_results(retriever, mode):
    results = retriever.search("How many days is maternity leave?", mode=mode)
    assert len(results) == 5
    assert [r["rank"] for r in results] == [1, 2, 3, 4, 5]


@needs_index
def test_bm25_finds_law_number():
    # Uses only the saved BM25 index, so no models need to load.
    import pickle
    from src.build_index import load_chunks
    with open(settings.bm25_path, "rb") as f:
        bm25 = pickle.load(f)
    chunks = load_chunks()
    scores = bm25.get_scores(tokenize("RA 11210"))
    best = max(range(len(scores)), key=lambda i: scores[i])
    assert chunks[best]["doc_id"].startswith("ra11210")


@needs_index
def test_unknown_mode_is_rejected(retriever):
    with pytest.raises(ValueError):
        retriever.search("anything", mode="magic")
