"""
run_eval.py - Phase 7: measure the whole system on the verified test set.

Run from the project root:
    python -m scripts.run_eval                    # full eval (45 questions)
    python -m scripts.run_eval --retrieval-only   # stage 1 only: no Gemini calls
    python -m scripts.run_eval --set smoke        # the 8-question smoke set

What it measures:
  Stage 1 - Retrieval, for all 3 modes (vector / hybrid / hybrid_rerank):
      hit@5, MRR, retrieval latency p50/p95. No API calls.
  Stage 2 - Answers, for one mode (default: the app's mode, settings.app_mode):
      Gemini answers every question WITH THE SCORE GATE OFF, so we see what the
      LLM does on its own. Then we replay the gate at many thresholds to tune
      RERANK_MIN_SCORE without paying for new calls.
  Stage 3 - Judge: a second Gemini call grades each non-refused answer:
      correct?   (does it match the human-verified expected answer)
      faithful?  (is every claim supported by the retrieved sources)

Caching: every Gemini reply is saved in eval/cache/ (git-ignored), keyed by a
hash of the exact prompt. Re-running the eval reuses saved replies: free,
fast, and the numbers don't wobble. Change the prompt -> new hash -> new call.
The original generation latency is saved too, so cached runs report the real
measured speed, not the speed of reading a file.
"""

import argparse
import hashlib
import json
import subprocess
import time
from datetime import datetime, timezone

from src.config import ROOT_DIR, settings
from src.generate import SYSTEM_PROMPT, build_prompt, call_gemini, is_refusal, source_info
from src.metrics import first_hit_rank, gate_table, mean, percentile, reciprocal_rank
from src.retrieve import MODES, Retriever

EVAL_DIR = ROOT_DIR / "eval"
CACHE_DIR = EVAL_DIR / "cache"
RESULTS_DIR = EVAL_DIR / "results"
SETS = {"testset": EVAL_DIR / "testset.jsonl", "smoke": EVAL_DIR / "smoke_set.jsonl"}
APP_MODE = settings.app_mode     # the mode answers are generated with; change with --mode
SLEEP_BETWEEN_CALLS = 4.0          # seconds; keeps us under the free-tier rate limit
GATE_THRESHOLDS = [-4, -3, -2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 3]

JUDGE_PROMPT = """You grade answers from an assistant that explains Philippine government rules.
You are given the QUESTION, a REFERENCE answer verified by a human, the SOURCES the
assistant was shown, and the assistant's ANSWER. Ignore citation tags like [RA 11210, p. 10].
The ANSWER may be in English, Filipino or Taglish: grade the meaning, not the language.

Return JSON with exactly these keys:
  "correct": "yes"     if the ANSWER states the key facts of the REFERENCE
                       (different wording or extra correct details are fine),
             "partial" if it has some key facts but misses or gets wrong others,
             "no"      if it is wrong or misses the key facts, or if the REFERENCE
                       says the question is out of scope.
  "faithful": true if EVERY factual claim in the ANSWER is supported by the SOURCES,
              false if any claim is not supported (even if it happens to be true).
  "reason": one short sentence explaining both grades."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def load_set(name: str) -> list[dict]:
    with open(SETS[name], encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def cache_key(*parts: str) -> str:
    """Same inputs -> same 16-character name. Different inputs -> different name."""
    return hashlib.sha256("\n\n".join(parts).encode("utf-8")).hexdigest()[:16]


def cached_gemini(prompt: str, **kwargs) -> tuple[dict, bool]:
    """
    Call Gemini through the disk cache.
    Returns ({"text", "model", "gen_ms"}, was_cached).
    Raises RuntimeError if Gemini fails (the failure is NOT cached, so a re-run retries).
    """
    system = kwargs.get("system", SYSTEM_PROMPT)
    path = CACHE_DIR / f"{cache_key(settings.gemini_model, system, prompt)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), True

    start = time.perf_counter()
    text, model = call_gemini(prompt, **kwargs)
    reply = {"text": text, "model": model, "gen_ms": round((time.perf_counter() - start) * 1000)}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
    time.sleep(SLEEP_BETWEEN_CALLS)      # only after REAL calls
    return reply, False


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT_DIR, text=True).strip()
    except Exception:
        return "unknown"


def pct(x: float) -> str:
    return "n/a" if x != x else f"{100 * x:.1f}%"      # x != x is True only for NaN


# ---------------------------------------------------------------------------
# Stage 1: retrieval
# ---------------------------------------------------------------------------
def eval_retrieval(retriever: Retriever, questions: list[dict]) -> tuple[dict, dict]:
    """
    Returns (per-mode summary, app_runs) where app_runs[question id] =
    (APP_MODE chunks, retrieval ms): reused by stage 2, so no second search.
    """
    summary, app_runs = {}, {}
    for mode in MODES:
        retriever.search("warm-up query", mode=mode)    # first call loads models: don't time it
        ranks, latencies, langs = [], [], []
        for q in questions:
            chunks, ms = retriever.timed_search(q["question"], mode=mode)
            latencies.append(ms)
            if mode == APP_MODE:
                app_runs[q["id"]] = (chunks, round(ms))
            if q["answerable"]:
                ranks.append(first_hit_rank(chunks, q["sources"]))
                langs.append(q["lang"])
        hits = [r is not None for r in ranks]
        summary[mode] = {
            "hit_at_5": mean(hits),
            "mrr": mean([reciprocal_rank(r) for r in ranks]),
            "hit_at_5_en": mean([h for h, l in zip(hits, langs) if l == "en"]),
            "hit_at_5_tl": mean([h for h, l in zip(hits, langs) if l == "tl"]),
            "misses": [q["id"] for q, r in zip([q for q in questions if q["answerable"]], ranks) if r is None],
            "latency_p50_ms": round(percentile(latencies, 50)),
            "latency_p95_ms": round(percentile(latencies, 95)),
        }
        s = summary[mode]
        print(f"  {mode:14s} hit@5 {pct(s['hit_at_5']):>6}  MRR {s['mrr']:.3f}  "
              f"p50 {s['latency_p50_ms']} ms  p95 {s['latency_p95_ms']} ms  misses: {s['misses']}")
    return summary, app_runs


# ---------------------------------------------------------------------------
# Stages 2 + 3: answers and judge
# ---------------------------------------------------------------------------
def eval_answers(questions: list[dict], app_runs: dict) -> list[dict]:
    rows = []
    for i, q in enumerate(questions, start=1):
        chunks, retrieval_ms = app_runs[q["id"]]
        row = {
            "id": q["id"], "lang": q["lang"], "answerable": q["answerable"],
            "question": q["question"], "expected_answer": q["expected_answer"],
            "top_score": chunks[0]["score"] if chunks else float("-inf"),
            "retrieval_ms": retrieval_ms, "answer": None, "model": None, "gen_ms": None,
            "llm_refused": None, "cited": None, "correct": None, "faithful": None,
            "judge_reason": None, "error": None,
        }
        # --- Stage 2: the app's answer (score gate OFF) ---
        try:
            reply, was_cached = cached_gemini(build_prompt(q["question"], chunks))
            row.update(answer=reply["text"], model=reply["model"], gen_ms=reply["gen_ms"],
                       llm_refused=is_refusal(reply["text"]))
            row["cited"] = any(source_info(c, reply["text"])["cited"] for c in chunks)
        except RuntimeError as e:
            row["error"] = str(e)[:200]
            print(f"  [{i:2d}/{len(questions)}] {q['id']} ERROR: {row['error']}")
            rows.append(row)
            continue

        # --- Stage 3: judge (refusals need no grading) ---
        if not row["llm_refused"]:
            reference = q["expected_answer"] or "(Out of scope: the documents do not answer this; the right behaviour is to refuse.)"
            sources = "\n\n---\n\n".join(c["text"] for c in chunks)
            judge_input = (f"QUESTION: {q['question']}\n\nREFERENCE: {reference}\n\n"
                           f"SOURCES:\n{sources}\n\nANSWER: {row['answer']}")
            try:
                verdict, _ = cached_gemini(judge_input, system=JUDGE_PROMPT, temperature=0.0, json_output=True)
                grade = json.loads(verdict["text"])
                row.update(correct=str(grade.get("correct", "")).lower(),
                           faithful=bool(grade.get("faithful")),
                           judge_reason=grade.get("reason"))
            except (RuntimeError, json.JSONDecodeError) as e:
                row["error"] = f"judge: {str(e)[:150]}"

        status = "REFUSED" if row["llm_refused"] else f"correct={row['correct']} faithful={row['faithful']}"
        print(f"  [{i:2d}/{len(questions)}] {q['id']} score {row['top_score']:6.2f}  "
              f"{status}{'  (cached)' if was_cached else ''}")
        rows.append(row)
    return rows


def answer_metrics(rows: list[dict], threshold: float) -> dict:
    """System-level numbers at one gate threshold (what users would actually see)."""
    ok = [r for r in rows if r["error"] is None]
    answerable = [r for r in ok if r["answerable"]]
    unanswerable = [r for r in ok if not r["answerable"]]
    refused = lambda r: r["top_score"] < threshold or r["llm_refused"]
    answered = [r for r in ok if not refused(r)]

    # End-to-end latency: retrieval + generation (0 when the gate refuses: no call)
    total_ms = [r["retrieval_ms"] + (0 if r["top_score"] < threshold else r["gen_ms"]) for r in ok]
    return {
        "threshold": threshold if threshold > float("-inf") else None,   # None = gate off
        "n_ok": len(ok), "n_errors": len(rows) - len(ok),
        "correct_yes": mean([(not refused(r)) and r["correct"] == "yes" for r in answerable]),
        "correct_yes_or_partial": mean([(not refused(r)) and r["correct"] in ("yes", "partial") for r in answerable]),
        "faithful": mean([r["faithful"] for r in answered if r["faithful"] is not None]),
        "citation_rate": mean([r["cited"] for r in answered]),
        "refusal_accuracy": mean([refused(r) for r in unanswerable]),
        "false_refusal_rate": mean([refused(r) for r in answerable]),
        "e2e_p50_ms": round(percentile(total_ms, 50)),
        "e2e_p95_ms": round(percentile(total_ms, 95)),
        "gen_p50_ms": round(percentile([r["gen_ms"] for r in answered], 50)) if answered else None,
    }


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def write_report(name: str, info: dict, retrieval: dict, rows: list[dict] | None,
                 system: dict | None, table: list[dict] | None) -> None:
    lines = [f"# Evaluation report: {name}", "",
             f"- Date (UTC): {info['date']}  |  git commit: `{info['commit']}`",
             f"- Questions: {info['n_questions']} ({info['n_answerable']} answerable, "
             f"{info['n_answerable_tl']} of them Taglish; {info['n_unanswerable']} out of scope)",
             f"- Embedder: `{settings.embed_model}`  |  Re-ranker: `{settings.rerank_model}`  |  "
             f"LLM + judge: `{settings.gemini_model}`", "",
             "## Retrieval (answerable questions, top 5)", "",
             "| Mode | Hit@5 | MRR | Hit@5 English | Hit@5 Taglish | p50 latency | p95 latency |",
             "|---|---|---|---|---|---|---|"]
    for mode, s in retrieval.items():
        lines.append(f"| {mode} | {pct(s['hit_at_5'])} | {s['mrr']:.3f} | {pct(s['hit_at_5_en'])} | "
                     f"{pct(s['hit_at_5_tl'])} | {s['latency_p50_ms']} ms | {s['latency_p95_ms']} ms |")
    if system:
        s = system
        lines += ["", f"## Answers ({APP_MODE}, score gate {'off' if s['threshold'] is None else 'at ' + str(s['threshold'])})", "",
                  "| Metric | Value |", "|---|---|",
                  f"| Correct (judge: yes) | {pct(s['correct_yes'])} |",
                  f"| Correct or partially correct | {pct(s['correct_yes_or_partial'])} |",
                  f"| Faithful to sources (of answered) | {pct(s['faithful'])} |",
                  f"| Answers with a valid citation | {pct(s['citation_rate'])} |",
                  f"| Refusal accuracy (out-of-scope refused) | {pct(s['refusal_accuracy'])} |",
                  f"| False refusals (answerable refused) | {pct(s['false_refusal_rate'])} |",
                  f"| End-to-end latency p50 / p95 | {s['e2e_p50_ms']} ms / {s['e2e_p95_ms']} ms |",
                  f"| Errors (Gemini unavailable) | {s['n_errors']} |"]
    if table:
        lines += ["", "## Score-gate tuning (replayed, no extra API calls)", "",
                  "| Threshold | Answerable wrongly refused | Out-of-scope refused | Gemini calls saved |",
                  "|---|---|---|---|"]
        for t in table:
            lines.append(f"| {t['threshold']} | {t['answerable_refused']}/{t['n_answerable']} | "
                         f"{t['unanswerable_refused']}/{t['n_unanswerable']} | {t['llm_calls_saved']} |")
    if rows:
        bad = [r for r in rows if r["error"] or r["correct"] in ("no", "partial") or r["faithful"] is False
               or (r["answerable"] and r["llm_refused"]) or (not r["answerable"] and not r["llm_refused"])]
        lines += ["", "## Questions to look at", "",
                  "| id | top score | what happened | judge's reason |", "|---|---|---|---|"]
        for r in bad:
            what = (f"error: {r['error']}" if r["error"] else
                    "refused (should answer)" if r["answerable"] and r["llm_refused"] else
                    "answered (should refuse)" if not r["answerable"] and not r["llm_refused"] else
                    f"correct={r['correct']}, faithful={r['faithful']}")
            reason = (r["judge_reason"] or "").replace("|", "/")
            lines.append(f"| {r['id']} | {r['top_score']:.2f} | {what} | {reason} |")
    path = RESULTS_DIR / f"report_{name}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nReport written: {path.relative_to(ROOT_DIR)}")


# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Evaluate retrieval and answers on the test set.")
    parser.add_argument("--set", choices=SETS, default="testset")
    parser.add_argument("--retrieval-only", action="store_true", help="skip Gemini (stages 2 and 3)")
    parser.add_argument("--mode", choices=MODES, default=settings.app_mode,
                        help="retrieval mode used for the answers (stage 2)")
    args = parser.parse_args()

    # Only hybrid_rerank has re-ranker scores, so the score gate exists only there.
    # Other modes rely on Gemini's own refusal alone (gate off = threshold -infinity).
    global APP_MODE
    APP_MODE = args.mode
    has_gate = APP_MODE == "hybrid_rerank"
    threshold = settings.rerank_min_score if has_gate else float("-inf")
    name = f"{args.set}_{APP_MODE}"     # e.g. testset_hybrid: each mode keeps its own results

    questions = load_set(args.set)
    unverified = [q["id"] for q in questions if not q.get("verified")]
    if unverified:
        raise SystemExit(f"These questions are not verified yet: {unverified}. Run scripts.verify_testset first.")

    info = {
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "commit": git_commit(),
        "n_questions": len(questions),
        "n_answerable": sum(q["answerable"] for q in questions),
        "n_answerable_tl": sum(q["answerable"] and q["lang"] == "tl" for q in questions),
        "n_unanswerable": sum(not q["answerable"] for q in questions),
    }

    retriever = Retriever()
    try:
        print(f"Stage 1: retrieval on {len(questions)} questions x {len(MODES)} modes")
        retrieval, app_runs = eval_retrieval(retriever, questions)
    finally:
        retriever.close()

    rows = system = table = None
    if not args.retrieval_only:
        print(f"\nStage 2+3: answers + judge ({APP_MODE}); about 4 s per new Gemini call")
        rows = eval_answers(questions, app_runs)
        system = answer_metrics(rows, threshold)
        table = gate_table([r for r in rows if r["error"] is None], GATE_THRESHOLDS) if has_gate else None
        print(f"\nScore gate {'off' if not has_gate else threshold}: correct {pct(system['correct_yes'])}, "
              f"faithful {pct(system['faithful'])}, refusal accuracy {pct(system['refusal_accuracy'])}, "
              f"false refusals {pct(system['false_refusal_rate'])}, errors {system['n_errors']}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {"info": info, "retrieval": retrieval, "system": system, "gate_table": table, "rows": rows}
    (RESULTS_DIR / f"eval_{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(name, info, retrieval, rows, system, table)


if __name__ == "__main__":
    main()
