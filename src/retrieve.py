"""
retrieve.py - Phase 4: find the best chunks for a question.

Three switchable modes:
    vector        : top 5 by meaning (Qdrant)
    hybrid        : top 20 by meaning + top 20 by keywords (BM25),
                    merged with Reciprocal Rank Fusion (RRF), keep top 5
    hybrid_rerank : hybrid's top 20, re-sorted by a cross-encoder, keep top 5

Usage:
    from src.retrieve import Retriever
    retriever = Retriever()                     # load once (slow)
    results = retriever.search("question")              # uses settings.app_mode
"""

import pickle
import time

from qdrant_client import QdrantClient

from src.build_index import embed, load_chunks, load_embedder, text_for_embedding, tokenize
from src.config import settings

MODES = ("vector", "hybrid", "hybrid_rerank")


def rrf_merge(ranked_lists: list[list[int]], k: int = settings.rrf_k) -> list[tuple[int, float]]:
    """
    Reciprocal Rank Fusion: merge several ranked lists into one.

    Each list votes for its items: an item at rank r (1 = best) gets 1 / (k + r).
    Votes from all lists are added up. An item ranked high in BOTH lists wins;
    an item ranked #1 in only one list still scores well.

    Why ranks and not scores? Vector scores (0 to 1) and BM25 scores (0 to ~30)
    are on different scales, so adding them directly would be unfair.
    Ranks are always comparable.

    Returns [(item, rrf_score), ...] sorted best first.
    """
    scores: dict[int, float] = {}
    for ranked in ranked_lists:
        for rank, item in enumerate(ranked, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


class Retriever:
    """Loads all indexes and models ONCE, then answers many searches quickly."""

    def __init__(self):
        self.chunks = load_chunks()
        self.embedder = load_embedder()
        self.qdrant = QdrantClient(path=str(settings.qdrant_dir))
        with open(settings.bm25_path, "rb") as f:
            self.bm25 = pickle.load(f)
        self._reranker = None   # loaded only the first time hybrid_rerank is used

    # ----- the two basic search methods; each returns chunk positions, best first
    def vector_search(self, query: str, n: int) -> list[tuple[int, float]]:
        query_vector = embed(self.embedder, [query])[0].tolist()
        hits = self.qdrant.query_points(settings.collection, query=query_vector, limit=n).points
        return [(hit.id, hit.score) for hit in hits]   # hit.id = position in chunks.jsonl

    def bm25_search(self, query: str, n: int) -> list[tuple[int, float]]:
        scores = self.bm25.get_scores(tokenize(query))
        best = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:n]
        return [(i, float(scores[i])) for i in best if scores[i] > 0]

    # ----- re-ranker
    @property
    def reranker(self):
        if self._reranker is None:
            from sentence_transformers import CrossEncoder
            # max_length=512 tokens: enough for our chunks, and keeps CPU time down
            self._reranker = CrossEncoder(settings.rerank_model, max_length=512, device="cpu")
        return self._reranker

    def rerank(self, query: str, candidates: list[int]) -> list[tuple[int, float]]:
        """
        Score each (question, chunk) pair together. Higher = more relevant.
        This model returns raw scores ("logits"), not 0-1: roughly 5+ is a strong
        match and values near or below 0 mean unrelated. Phase 5 uses the top
        score to decide whether to refuse.
        """
        pairs = [(query, text_for_embedding(self.chunks[i])) for i in candidates]
        scores = self.reranker.predict(pairs, batch_size=8)
        ranked = sorted(zip(candidates, scores), key=lambda pair: pair[1], reverse=True)
        return [(i, float(s)) for i, s in ranked]

    # ----- the one function the rest of the app calls
    def search(self, query: str, mode: str = settings.app_mode, k: int = settings.top_k) -> list[dict]:
        """Return the top k chunks for the query, each with a "score" and "rank"."""
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, got {mode!r}")

        if mode == "vector":
            ranked = self.vector_search(query, k)
        else:
            n = settings.candidates
            vector_ids = [i for i, _ in self.vector_search(query, n)]
            bm25_ids = [i for i, _ in self.bm25_search(query, n)]
            ranked = rrf_merge([vector_ids, bm25_ids])
            if mode == "hybrid_rerank":
                ranked = self.rerank(query, [i for i, _ in ranked[:n]])

        results = []
        for rank, (i, score) in enumerate(ranked[:k], start=1):
            results.append({**self.chunks[i], "score": round(score, 4), "rank": rank})
        return results

    def close(self):
        """Release the Qdrant folder lock (local mode allows one client at a time)."""
        self.qdrant.close()

    def timed_search(self, query: str, mode: str = settings.app_mode) -> tuple[list[dict], float]:
        """Same as search(), plus how many milliseconds it took."""
        start = time.perf_counter()
        results = self.search(query, mode)
        return results, (time.perf_counter() - start) * 1000
