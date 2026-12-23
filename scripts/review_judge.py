"""
review_judge.py - Phase 7: a human spot-checks the AI judge.

The judge is Gemini grading Gemini's answers, so it might be too lenient.
This shows you a random sample of graded answers (same sample every time,
thanks to a fixed seed). For each one, read the app's ANSWER next to the
EXPECTED answer and say whether you agree with the judge's verdict.

Run from the project root (after run_eval):
    python -m scripts.review_judge                  # reviews the app's mode
    python -m scripts.review_judge --mode hybrid_rerank

Saves eval/results/judge_review_<mode>.json with the agreement count,
so the README can say "a human agreed with the judge on X of N answers".
"""

import argparse
import json
import random
import textwrap

from src.config import ROOT_DIR, settings

RESULTS_DIR = ROOT_DIR / "eval" / "results"
SAMPLE_SIZE = 12


def wrap(text: str) -> str:
    return textwrap.fill(text or "", width=90, initial_indent="     ", subsequent_indent="     ")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default=settings.app_mode)
    args = parser.parse_args()

    data = json.loads((RESULTS_DIR / f"eval_testset_{args.mode}.json").read_text(encoding="utf-8"))
    graded = [r for r in data["rows"] if r["correct"] is not None]     # refusals have no grade
    sample = random.Random(42).sample(graded, min(SAMPLE_SIZE, len(graded)))
    sample.sort(key=lambda r: r["id"])

    print(f"Reviewing {len(sample)} of {len(graded)} graded answers ({args.mode}).")
    print("For each: do you AGREE with the judge's verdict? [a]gree / [d]isagree / [q]uit\n")
    reviews = []
    for i, r in enumerate(sample, start=1):
        print("=" * 96)
        print(f"[{i}/{len(sample)}] {r['id']} [{r['lang']}]  {r['question']}")
        print("\n   EXPECTED:\n" + wrap(r["expected_answer"] or "(out of scope: should be refused)"))
        print("\n   APP'S ANSWER:\n" + wrap(r["answer"]))
        print(f"\n   JUDGE SAID: correct={r['correct']}, faithful={r['faithful']}")
        print(wrap(f"reason: {r['judge_reason']}"))
        choice = input("\n   Agree? [a/d/q]: ").strip().lower()
        if choice == "q":
            break
        review = {"id": r["id"], "agree": choice == "a"}
        if choice == "d":
            review["note"] = input("   What should the verdict be, and why? ").strip()
        reviews.append(review)

    agreed = sum(rv["agree"] for rv in reviews)
    out = {"mode": args.mode, "reviewed": len(reviews), "agreed": agreed, "reviews": reviews}
    path = RESULTS_DIR / f"judge_review_{args.mode}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nYou agreed with the judge on {agreed}/{len(reviews)} answers. Saved {path.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
