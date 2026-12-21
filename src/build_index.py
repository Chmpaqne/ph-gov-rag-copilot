"""
build_index.py - Phase 3: build the two search indexes from chunks.jsonl.

    1. VECTOR index (meaning search):
       chunk text --embedding model--> 1024 numbers --> stored in Qdrant
    2. KEYWORD index (exact-word search):
       chunk text --split into words--> BM25 statistics --> saved as bm25.pkl

Both are saved in data/index/ so the app can load them in seconds at startup
instead of re-computing embeddings every time.

Run from the project root (after python -m src.ingest):
    python -m src.build_index
"""

import json
import pickle
import re
import time

from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from src.config import settings


# ---------------------------------------------------------------------------
# Shared helpers (retrieve.py imports these too, so both sides agree)
# ---------------------------------------------------------------------------
def load_chunks() -> list[dict]:
    """Read chunks.jsonl: one chunk (a dict) per line."""
    with open(settings.chunks_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def tokenize(text: str) -> list[str]:
    """
    Split text into lowercase words and numbers for BM25.
    "RA 11210, Sec. 5" -> ["ra", "11210", "sec", "5"]
    Keeping numbers matters: users search for law numbers like "11210".
    """
    return re.findall(r"\w+", text.lower())


def text_for_embedding(chunk: dict) -> str:
    """
    What we actually give the embedding model: title + section + text.
    Many chunks never repeat the law's name ("The employer shall pay...").
    Adding the title tells the model WHICH law the chunk belongs to.
    """
    header = " | ".join(part for part in (chunk["title"], chunk["section"]) if part)
    return f"{header}\n{chunk['text']}"


def load_embedder():
    """Load the embedding model (downloads it the first time, ~2.3 GB for bge-m3)."""
    # Imported here, not at the top, because it's slow (loads PyTorch).
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(settings.embed_model, device="cpu")
    model.max_seq_length = 1024   # our chunks are <= 450 words, ~700 tokens
    return model


def embed(model, texts: list[str], show_progress: bool = False):
    """Turn texts into vectors. normalize=True makes cosine similarity simple."""
    return model.encode(
        texts,
        batch_size=8,                 # small batches keep RAM use low on a laptop
        normalize_embeddings=True,
        show_progress_bar=show_progress,
        convert_to_numpy=True,
    )


# ---------------------------------------------------------------------------
# 1. Vector index in Qdrant
# ---------------------------------------------------------------------------
def build_vector_index(chunks: list[dict], model) -> int:
    """Embed every chunk and store vector + metadata ("payload") in Qdrant."""
    print(f"Embedding {len(chunks)} chunks with {settings.embed_model} (CPU)...")
    vectors = embed(model, [text_for_embedding(c) for c in chunks], show_progress=True)
    dim = vectors.shape[1]

    # "Local mode": Qdrant runs inside Python and saves to a folder. No server needed.
    client = QdrantClient(path=str(settings.qdrant_dir))
    if client.collection_exists(settings.collection):
        client.delete_collection(settings.collection)   # rebuild from scratch
    client.create_collection(
        collection_name=settings.collection,
        vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
    )
    client.upsert(
        collection_name=settings.collection,
        points=[
            # id = position in chunks.jsonl; payload = all the chunk's metadata + text
            models.PointStruct(id=i, vector=vec.tolist(), payload=chunk)
            for i, (chunk, vec) in enumerate(zip(chunks, vectors))
        ],
    )
    count = client.count(settings.collection).count
    client.close()   # local mode allows only ONE open client per folder
    return dim if count == len(chunks) else -1


# ---------------------------------------------------------------------------
# 2. Keyword index with BM25
# ---------------------------------------------------------------------------
def build_bm25(chunks: list[dict]) -> None:
    """Count words per chunk and save the BM25 object to disk."""
    corpus = [tokenize(text_for_embedding(c)) for c in chunks]
    bm25 = BM25Okapi(corpus)
    with open(settings.bm25_path, "wb") as f:
        pickle.dump(bm25, f)


# ---------------------------------------------------------------------------
# 3. Check: reload everything from disk, like the app will, and time it
# ---------------------------------------------------------------------------
def check_index(model, query: str = "How many days is maternity leave?") -> None:
    start = time.perf_counter()
    client = QdrantClient(path=str(settings.qdrant_dir))
    with open(settings.bm25_path, "rb") as f:
        bm25 = pickle.load(f)
    chunks = load_chunks()
    load_seconds = time.perf_counter() - start
    print(f"\nReloaded index from disk in {load_seconds:.2f} s")

    print(f"\nTest query: {query!r}")
    query_vector = embed(model, [query])[0]
    hits = client.query_points(settings.collection, query=query_vector.tolist(), limit=3).points
    print("  Vector top 3:")
    for hit in hits:
        p = hit.payload
        print(f"    {hit.score:.3f}  {p['doc_id']}  p.{p['page_start']}  {p['section'][:60]}")

    scores = bm25.get_scores(tokenize(query))
    top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:3]
    print("  BM25 top 3:")
    for i in top:
        c = chunks[i]
        print(f"    {scores[i]:6.2f}  {c['doc_id']}  p.{c['page_start']}  {c['section'][:60]}")
    client.close()


def main():
    chunks = load_chunks()
    t0 = time.perf_counter()
    model = load_embedder()
    print(f"Model loaded in {time.perf_counter() - t0:.1f} s")

    t0 = time.perf_counter()
    dim = build_vector_index(chunks, model)
    print(f"Vector index: {len(chunks)} chunks x {dim} dimensions, built in {time.perf_counter() - t0:.1f} s")

    t0 = time.perf_counter()
    build_bm25(chunks)
    print(f"BM25 index built in {time.perf_counter() - t0:.2f} s")

    # A small "receipt" of what was built. The app shows the build date later.
    info = {
        "embed_model": settings.embed_model,
        "dimensions": dim,
        "n_chunks": len(chunks),
        "n_documents": len({c["doc_id"] for c in chunks}),
        "built_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    settings.index_info_path.write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Saved {settings.index_info_path.name}: {info}")

    check_index(model)


if __name__ == "__main__":
    main()
