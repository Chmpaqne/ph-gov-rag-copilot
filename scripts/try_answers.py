"""
try_answers.py - Phase 5 check: answer 10 questions, 3 of which should be refused.

Run from the project root:
    python -m scripts.try_answers                 # default: settings.app_mode (hybrid)
    python -m scripts.try_answers hybrid          # or: vector / hybrid
"""

import sys
import time

from src.config import settings
from src.generate import answer_question
from src.retrieve import Retriever

QUESTIONS = [
    # (question, should it be answerable from our documents?)
    ("How is 13th month pay computed?", True),
    ("When is the deadline for paying the 13th month pay?", True),
    ("How many days of maternity leave does a female worker get?", True),
    ("Ilang araw ang paternity leave?", True),
    ("Magkano ang PhilHealth contribution ng employee?", True),
    ("What is the SSS contribution rate in 2025?", True),
    ("Ano ang maximum na monthly contribution sa Pag-IBIG?", True),
    ("How do I renew my Philippine passport?", False),
    ("Magkano ang bayad sa LTO driver's license renewal?", False),
    ("What is the minimum wage in Cebu?", False),
]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else settings.app_mode
    print(f"Mode: {mode}. Loading models...")
    retriever = Retriever()

    correct = 0
    for question, answerable in QUESTIONS:
        r = answer_question(retriever, question, mode=mode)
        ok = (not r["refused"]) == answerable
        correct += ok
        print("\n" + "=" * 90)
        print(f"Q: {question}")
        print(f"   expected: {'answer' if answerable else 'REFUSE'} | got: "
              f"{'REFUSED (' + r['refusal_reason'] + ')' if r['refused'] else 'answered'} "
              f"| {'OK' if ok else 'WRONG'}")
        print(f"   top score: {r['top_score']} | model: {r['model']} | latency: {r['latency_ms']}")
        print(f"\nA: {r['answer']}")
        cited = [s["cite"] for s in r["sources"] if s["cited"]]
        print(f"\n   sources actually cited: {cited or 'none'}")
        time.sleep(4)   # stay under the free tier's requests-per-minute limit

    print("\n" + "=" * 90)
    print(f"Refusal behaviour correct on {correct}/{len(QUESTIONS)} questions")
    retriever.close()


if __name__ == "__main__":
    main()
