"""
verify_testset.py - Phase 6: a human checks every test question against the PDFs.

For each unverified question it shows the question, the expected answer,
the document + page(s), and a short quote to look for. You answer:
    y = correct (marks it verified)
    n = something is wrong (you type a short note; it stays unverified)
    o = open the PDF (then answer y/n)
    s = skip for now
    q = save and quit (you can continue later; progress is kept)

Run from the project root:   python -m scripts.verify_testset
When all questions are verified, it also writes eval/smoke_set.jsonl.
"""

import json
import os
import sys

from src.config import ROOT_DIR, settings

TESTSET = ROOT_DIR / "eval" / "testset.jsonl"
SMOKE = ROOT_DIR / "eval" / "smoke_set.jsonl"
# 8 questions for the quick automatic check on GitHub (Phase 11):
# one per major topic, plus a Taglish one and one that must be refused.
SMOKE_IDS = ["q01", "q11", "q17", "q19", "q25", "q27", "q33", "q39"]


def load() -> list[dict]:
    with open(TESTSET, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def save(items: list[dict]) -> None:
    with open(TESTSET, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def open_pdf(doc_id: str) -> None:
    path = settings.raw_dir / f"{doc_id}.pdf"
    if sys.platform == "win32":
        os.startfile(path)          # opens in your default PDF viewer
    else:
        print(f"   Open this file yourself: {path}")


def show(item: dict) -> None:
    print("\n" + "=" * 80)
    print(f"{item['id']}  [{item['lang']}]  {item['question']}")
    if not item["answerable"]:
        print("\n   SHOULD BE REFUSED. Press y if this topic is NOT covered by our 11 documents")
        print("   (y = 'yes, correct to refuse'). Press n only if one of our documents DOES answer it.")
        return
    print(f"\n   Expected answer: {item['expected_answer']}")
    for s in item["sources"]:
        print(f"   Where: data\\raw\\{s['doc_id']}.pdf  page(s) {s['pages']}")
    print(f"   Look for: \"{item['evidence']}\"")


def main():
    items = load()
    todo = [it for it in items if not it["verified"]]
    print(f"{len(items) - len(todo)}/{len(items)} verified. {len(todo)} to go.")

    for item in todo:
        show(item)
        while True:
            choice = input("\n   Correct? [y]es / [n]o / [o]pen PDF / [s]kip / [q]uit: ").strip().lower()
            if choice == "o" and item["sources"]:
                open_pdf(item["sources"][0]["doc_id"])
                continue
            break
        if choice == "y":
            item["verified"] = True
            item.pop("review_note", None)
        elif choice == "n":
            item["review_note"] = input("   What's wrong? ").strip()
        elif choice == "q":
            break
        save(items)   # save after every answer, so nothing is lost

    save(items)
    done = sum(it["verified"] for it in items)
    notes = [it for it in items if it.get("review_note")]
    print(f"\n{done}/{len(items)} verified.")
    for it in notes:
        print(f"   needs fixing: {it['id']}: {it['review_note']}")

    if done == len(items):
        with open(SMOKE, "w", encoding="utf-8") as f:
            for it in items:
                if it["id"] in SMOKE_IDS:
                    f.write(json.dumps(it, ensure_ascii=False) + "\n")
        print(f"All verified! Wrote {len(SMOKE_IDS)} questions to {SMOKE.name}.")


if __name__ == "__main__":
    main()
