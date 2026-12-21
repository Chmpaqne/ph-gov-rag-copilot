"""
compare_modes.py - print the top 5 chunks of each retrieval mode side by side.

Run from the project root:
    python -m scripts.compare_modes
    python -m scripts.compare_modes "your own question here"
"""

import sys

from src.retrieve import MODES, Retriever

DEFAULT_QUERIES = [
    "maternity leave days",                     # plain English, by meaning
    "RA 11210",                                 # a law number: exact keywords matter
    "Ilang araw ang maternity leave sa SSS?",   # Taglish
    "Magkano ang PhilHealth contribution ng employee?",
]


def short(chunk: dict) -> str:
    """One-line description of a chunk: doc, page, start of the section label."""
    section = chunk["section"][:45] or "(no section)"
    return f"{chunk['doc_id'][:32]:32s} p.{chunk['page_start']:<3d} {section}"


def main():
    queries = sys.argv[1:] or DEFAULT_QUERIES
    print("Loading models and index (the first hybrid_rerank call also loads the re-ranker)...")
    retriever = Retriever()
    retriever.search("warm-up", mode="hybrid_rerank")   # load everything before timing

    for query in queries:
        print("\n" + "=" * 100)
        print(f"QUESTION: {query}")
        for mode in MODES:
            results, ms = retriever.timed_search(query, mode)
            print(f"\n  [{mode}]  {ms:.0f} ms")
            for r in results:
                print(f"    {r['rank']}. {r['score']:8.4f}  {short(r)}")

    retriever.close()


if __name__ == "__main__":
    main()
