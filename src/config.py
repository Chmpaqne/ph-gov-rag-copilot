"""
config.py - one place for all project settings.

Every other file does `from src.config import settings` instead of
reading the .env file or hard-coding paths itself. If a setting needs
to change, we change it here (or in .env) and nowhere else.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains src/.
# __file__ is this file's path; .parent is src/, .parent.parent is the root.
ROOT_DIR = Path(__file__).resolve().parent.parent

# Read the .env file (if it exists) and put its values into environment variables.
load_dotenv(ROOT_DIR / ".env")


class Settings:
    """Simple container for settings. Read once when the program starts."""

    # --- Secrets / API ---
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Used when the main model keeps failing (e.g. 503 "high demand")
    gemini_fallback_model: str = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")

    # --- Folders ---
    raw_dir: Path = ROOT_DIR / "data" / "raw"        # downloaded PDFs
    index_dir: Path = ROOT_DIR / "data" / "index"    # chunks, Qdrant, BM25
    sources_csv: Path = ROOT_DIR / "data" / "sources.csv"

    # --- Index files (all created by src/build_index.py) ---
    chunks_path: Path = index_dir / "chunks.jsonl"     # output of src/ingest.py
    qdrant_dir: Path = index_dir / "qdrant"            # Qdrant "local mode" folder
    bm25_path: Path = index_dir / "bm25.pkl"           # saved keyword index
    index_info_path: Path = index_dir / "index_info.json"
    collection: str = "ph_gov_chunks"                  # Qdrant "table" name

    # --- Embedding model (Phase 3) ---
    # bge-m3: multilingual (handles Taglish), fits a 16 GB laptop.
    # Fallback if too slow: intfloat/multilingual-e5-small
    embed_model: str = os.getenv("EMBED_MODEL", "BAAI/bge-m3")

    # --- Retrieval (Phase 4) ---
    # Re-ranker: reads question + chunk together. Multilingual, ~0.5 GB, fast on CPU.
    # (BAAI/bge-reranker-v2-m3 is stronger but 2.3 GB and ~5x slower: too heavy
    #  for a laptop with little disk space and for a free 2-CPU deployment.)
    rerank_model: str = os.getenv("RERANK_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")
    # Mode the app uses. Phase 7 eval: "hybrid" beat "hybrid_rerank" on our test set
    # (answers 100% vs 97.4% correct, retrieval ~0.13 s vs ~1.9 s), so it is the default.
    # See eval/results/report_testset_hybrid.md and report_testset_hybrid_rerank.md.
    app_mode: str = os.getenv("APP_MODE", "hybrid")
    top_k: int = 5            # chunks returned to the user / LLM
    candidates: int = 20      # how many each search method fetches before merging
    rrf_k: int = 60           # standard constant in the Reciprocal Rank Fusion formula

    # --- Answer generation (Phase 5) ---
    # Only used in hybrid_rerank mode: refuse WITHOUT calling Gemini if the best
    # re-ranker score is below this. Phase 7: 0.0 refused no answerable question
    # (lowest answerable score 0.62); 1.0+ started blocking good questions.
    rerank_min_score: float = float(os.getenv("RERANK_MIN_SCORE", "0.0"))


settings = Settings()


def require_gemini_key() -> str:
    """Return the API key, or stop with a clear message if it is missing."""
    key = settings.gemini_api_key
    if not key or key == "paste-your-key-here":
        raise SystemExit(
            "GEMINI_API_KEY is missing. Copy .env.example to .env "
            "and paste your key from aistudio.google.com."
        )
    return key
