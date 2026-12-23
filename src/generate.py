"""
generate.py - Phase 5: turn retrieved chunks into a cited answer with Gemini.

    question --retrieve--> top 5 chunks --refusal check--> prompt --Gemini--> answer

Two safety layers against made-up answers:
    1. Score gate: if the re-ranker's best score is too low, refuse right away
       (no Gemini call: faster, free, and no chance to invent anything).
    2. Prompt rule: Gemini must answer ONLY from the given sources, and must
       say "I couldn't find this in my documents." if they don't contain it.

Usage:
    from src.generate import answer_question
    result = answer_question(retriever, "How is 13th month pay computed?")
"""

import re
import time

from google import genai
from google.genai import errors, types

from src.config import require_gemini_key, settings

REFUSAL_TEXT = "I couldn't find this in my documents."

SYSTEM_PROMPT = f"""You are a helpful assistant that explains Philippine government rules
(labor, 13th month pay, SSS, maternity and paternity leave, PhilHealth, Pag-IBIG, tax).

Rules you must follow:
1. Use ONLY the information in the SOURCES below. Never use outside knowledge.
2. After every claim, add the citation tag of the source it came from, copied
   exactly as shown after "Cite as:", for example [RA 11210, SEC. 3, p. 10].
   If a claim uses two sources, write two separate tags: [tag A] [tag B].
3. If the sources do not contain the answer, reply with exactly:
   {REFUSAL_TEXT}
   Do not guess, and do not answer partially from memory.
4. Reply in the same language as the question: English, Filipino, or Taglish
   (a natural mix of both).
5. Be clear and short: a direct answer first, then key details or conditions.
   Use simple words; the user is not a lawyer."""


# ---------------------------------------------------------------------------
# Citations
# ---------------------------------------------------------------------------
LABEL_RE = re.compile(r"(RULE|ARTICLE|CHAPTER)\s+[IVXLC\d]+|(SECTION|Section|SEC\.?|Sec\.)\s*\d+[-A-Za-z]*")


def short_section(label: str) -> str:
    """'RULE IV > Section 1. Grant of Maternity Leave...' -> 'RULE IV, Section 1'"""
    parts = [m.group(0).rstrip(".") for m in LABEL_RE.finditer(label)]
    return ", ".join(parts[:2])   # at most "RULE ..., Section ..."


def cite_tag(chunk: dict) -> str:
    """The exact tag Gemini must copy, e.g. [RA 11210, SEC. 3, p. 10]."""
    name = chunk["law_number"] or chunk["title"]
    pages = (f"p. {chunk['page_start']}" if chunk["page_start"] == chunk["page_end"]
             else f"pp. {chunk['page_start']}-{chunk['page_end']}")
    section = short_section(chunk["section"])
    return "[" + ", ".join(part for part in (name, section, pages) if part) + "]"


def build_prompt(question: str, chunks: list[dict]) -> str:
    """Put the sources and the question together into one message for Gemini."""
    blocks = []
    for i, c in enumerate(chunks, start=1):
        blocks.append(
            f"SOURCE {i}: {c['title']}\n"
            f"Cite as: {cite_tag(c)}\n"
            f"{c['text']}"
        )
    return (
        "SOURCES:\n\n" + "\n\n---\n\n".join(blocks)
        + f"\n\nQUESTION: {question}"
        + "\n\n(Answer in the SAME language as the QUESTION above, not the language of the sources: "
        "English question -> English answer; Filipino or Taglish question -> Filipino or Taglish answer.)"
    )


def source_info(chunk: dict, answer: str) -> dict:
    """What the UI and API show for each source."""
    return {
        "title": chunk["title"],
        "law_number": chunk["law_number"],
        "section": chunk["section"][:120],
        "page": chunk["page_start"],
        "cite": cite_tag(chunk),
        "url": f"{chunk['url']}#page={chunk['page_start']}",   # opens the PDF at that page
        "preview": chunk["text"][:300],
        "score": chunk["score"],
        # Did the answer use it? Check the tag's inside text, so a merged
        # citation like "[A, B]" still counts for both A and B.
        "cited": cite_tag(chunk)[1:-1] in answer,
    }


def is_refusal(text: str) -> bool:
    """Did Gemini give the refusal sentence? (case and final period ignored)"""
    return REFUSAL_TEXT.lower().rstrip(".") in text.lower()


# ---------------------------------------------------------------------------
# Gemini call with retries and a fallback model
# ---------------------------------------------------------------------------
RETRYABLE = {429, 500, 503, 504}   # rate limit + temporary server problems

_client = None


def get_client() -> genai.Client:
    """Create the Gemini client once. SDK retries are off: we handle them below."""
    global _client
    if _client is None:
        _client = genai.Client(
            api_key=require_gemini_key(),
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
        )
    return _client


def call_gemini(prompt: str, max_attempts: int = 3, system: str = SYSTEM_PROMPT,
                temperature: float = 0.2, json_output: bool = False) -> tuple[str, str]:
    """
    Ask Gemini, retrying with exponential backoff (wait 2 s, then 4 s, ...).
    If the main model keeps failing, try the fallback model the same way.
    Returns (answer_text, model_used). Raises RuntimeError if everything fails.
    The eval's "judge" (Phase 7) passes its own system prompt and json_output=True.
    """
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json" if json_output else None,
    )
    last_error = None
    for model in (settings.gemini_model, settings.gemini_fallback_model):
        for attempt in range(max_attempts):
            try:
                response = get_client().models.generate_content(model=model, contents=prompt, config=config)
                return (response.text or "").strip(), model
            except errors.APIError as e:
                last_error = e
                if getattr(e, "code", None) not in RETRYABLE:
                    break            # e.g. 404 model not found: retrying won't help
                if attempt < max_attempts - 1:
                    time.sleep(2 ** (attempt + 1))   # wait 2 s, then 4 s
    raise RuntimeError(f"Gemini is unavailable right now: {last_error}")


# ---------------------------------------------------------------------------
# The one function the app calls
# ---------------------------------------------------------------------------
def answer_question(retriever, question: str, mode: str = settings.app_mode) -> dict:
    t0 = time.perf_counter()
    chunks = retriever.search(question, mode=mode)
    retrieval_ms = (time.perf_counter() - t0) * 1000

    result = {
        "question": question,
        "mode": mode,
        "answer": "",
        "refused": False,
        "refusal_reason": None,      # "low_score" | "llm" | "error" | None
        "top_score": chunks[0]["score"] if chunks else None,
        "model": None,
        "sources": [],
        "latency_ms": {"retrieval": round(retrieval_ms)},
    }

    # Layer 1: score gate (only hybrid_rerank has comparable relevance scores)
    if not chunks or (mode == "hybrid_rerank" and chunks[0]["score"] < settings.rerank_min_score):
        result.update(answer=REFUSAL_TEXT, refused=True, refusal_reason="low_score")
    else:
        t1 = time.perf_counter()
        try:
            text, model = call_gemini(build_prompt(question, chunks))
            result.update(answer=text, model=model)
            # Layer 2: Gemini itself said the sources don't contain the answer
            if is_refusal(text):
                result.update(refused=True, refusal_reason="llm")
        except RuntimeError as e:
            result.update(
                answer="Sorry, the answer service is busy right now. Please try again in a minute.",
                refused=True, refusal_reason="error",
            )
            print(f"[generate] {e}")
        result["latency_ms"]["generation"] = round((time.perf_counter() - t1) * 1000)
        result["sources"] = [source_info(c, result["answer"]) for c in chunks]

    result["latency_ms"]["total"] = round((time.perf_counter() - t0) * 1000)
    return result
