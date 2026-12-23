"""
service.py - Phase 8: the one place the API and the web UI get answers from.

Both src/api.py (JSON for programs) and src/ui.py (web page for people) call
ask() here, so they always behave the same way.

Two details that matter in a web app:
  - The Retriever (embedding model + indexes, ~2 GB in memory) is loaded ONCE
    and shared by every request. Loading it per request would take ~10 s each.
  - A lock lets only one request search at a time. Qdrant "local mode" and the
    embedding model are not built for many threads at once; searching takes
    ~0.15 s, so waiting in line is cheap. Gemini calls run OUTSIDE the lock,
    so slow LLM replies don't block other users' searches.
"""

import threading

from src.config import settings
from src.generate import answer_question
from src.retrieve import MODES, Retriever

DISCLAIMER = "For information only, not legal advice. Check the official source."
MAX_QUESTION_CHARS = 500

_retriever = None
_load_lock = threading.Lock()      # so two first requests don't both load the models
_search_lock = threading.Lock()


def get_retriever() -> Retriever:
    """Load the models and indexes the first time; reuse them afterwards."""
    global _retriever
    with _load_lock:
        if _retriever is None:
            _retriever = Retriever()
    return _retriever


class _LockedRetriever:
    """Wraps the shared Retriever so every search waits for its turn."""

    def __init__(self, retriever: Retriever):
        self._retriever = retriever

    def search(self, query: str, mode: str = settings.app_mode, k: int = settings.top_k) -> list[dict]:
        with _search_lock:
            return self._retriever.search(query, mode=mode, k=k)


def clean_question(question: str) -> str:
    """Trim spaces; reject empty or very long questions (long ones waste tokens)."""
    question = " ".join((question or "").split())
    if not question:
        raise ValueError("Please type a question.")
    if len(question) > MAX_QUESTION_CHARS:
        raise ValueError(f"Please keep your question under {MAX_QUESTION_CHARS} characters.")
    return question


def ask(question: str, mode: str = settings.app_mode) -> dict:
    """Validate, retrieve, generate. Returns answer_question()'s dict + the disclaimer."""
    question = clean_question(question)
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    result = answer_question(_LockedRetriever(get_retriever()), question, mode=mode)
    result["disclaimer"] = DISCLAIMER
    return result
