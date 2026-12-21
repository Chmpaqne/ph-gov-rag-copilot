"""
ingest.py - Phase 2: turn PDFs into clean, searchable chunks.

Pipeline (one PDF at a time):
    1. READ     : get the text of every page with PyMuPDF
    2. CLEAN    : drop repeated headers/footers and page numbers, fix broken words
    3. SPLIT    : cut the text at "Section / Article / Rule" headings
    4. SIZE     : make every chunk roughly 60-450 words (split big ones, merge tiny ones)
    5. LABEL    : attach metadata from sources.csv (title, law number, page, URL...)
    6. SAVE     : write one JSON object per line to data/index/chunks.jsonl

Run from the project root:   python -m src.ingest
"""

import csv
import json
import random
import re
from collections import Counter

import pymupdf  # the PyMuPDF library

from src.config import settings

# ---------------------------------------------------------------------------
# Settings for chunk size (in words). We tune these later in Phase 7.
# ---------------------------------------------------------------------------
MAX_WORDS = 450   # a chunk longer than this is split into smaller windows
OVERLAP = 50      # words repeated between two windows, so no sentence is cut "blind"
MIN_WORDS = 60    # a section shorter than this is merged with the next one

# ---------------------------------------------------------------------------
# Heading patterns. A "regular expression" (regex) is a mini-language for
# describing text patterns. ^ means "at the start of the line".
# ---------------------------------------------------------------------------
# Big parts of a law: "RULE VIII", "ARTICLE 5", "CHAPTER II" (uppercase only,
# so a sentence like "Article 5 of the Labor Code..." is NOT treated as a heading)
PART_RE = re.compile(r"^(RULE|ARTICLE|CHAPTER|TITLE|BOOK)\s+[IVXLC\d]+\b")
# Sections: "SECTION 1.", "Sec. 14-A.", "SEC. 22. Effectivity.", "SEC 1. RESERVE FUND." ...
SECTION_RE = re.compile(r"^(SECTION|Section|SEC\.?|Sec\.)\s*\d+[-A-Za-z]*\s*[.:\-–]")


def load_sources() -> list[dict]:
    """Read sources.csv into a list of dicts (one per document)."""
    with open(settings.sources_csv, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# 1. READ
# ---------------------------------------------------------------------------
def read_pages(pdf_path) -> list[list[str]]:
    """Return a list of pages; each page is a list of non-empty text lines."""
    pages = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            lines = [line.strip() for line in page.get_text().splitlines()]
            pages.append([line for line in lines if line])
    return pages


# ---------------------------------------------------------------------------
# 2. CLEAN
# ---------------------------------------------------------------------------
def _shape(line: str) -> str:
    """Replace digits with '#', so 'Page 3 of 73' and 'Page 4 of 73' look the same."""
    return re.sub(r"\d+", "#", line.lower())


def is_page_number(line: str) -> bool:
    """True for lines like '12', '- 3 -', 'Page 5 of 73', 'p. 7'."""
    return bool(re.fullmatch(r"(page\s*)?[-–\s]*\d+[-–\s]*(of\s*\d+)?|p\.\s*\d+", line.lower()))


def is_toc_line(line: str) -> bool:
    """True for table-of-contents lines like 'RULE XI - Final Provisions ........ 28'."""
    return "....." in line


def clean_pages(pages: list[list[str]]) -> list[list[str]]:
    """Remove repeated headers/footers and page numbers; re-join hyphenated words."""
    # Headers/footers live in the first or last 2 lines of a page. If the same
    # line "shape" shows up on at least half of the pages, it's a header/footer.
    edge_counts = Counter()
    for lines in pages:
        edges = set(_shape(l) for l in lines[:2] + lines[-2:])
        edge_counts.update(edges)
    min_repeats = max(3, len(pages) // 2)  # only for docs with enough pages
    repeated = {shape for shape, n in edge_counts.items() if n >= min_repeats}

    cleaned = []
    for lines in pages:
        kept = [
            l for l in lines
            if not is_page_number(l)
            and _shape(l) not in repeated
            and not is_toc_line(l)
        ]

        # Fix words broken across lines: "imple-" + "mentation" -> "implementation"
        joined = []
        for line in kept:
            if joined and joined[-1].endswith("-") and line[:1].islower():
                joined[-1] = joined[-1][:-1] + line
            else:
                joined.append(line)
        cleaned.append(joined)
    return cleaned


# ---------------------------------------------------------------------------
# 3. SPLIT into sections
# ---------------------------------------------------------------------------
def split_sections(pages: list[list[str]]) -> list[dict]:
    """
    Walk through every line, remembering which page it came from.
    Start a new section whenever we see a heading.
    Each section = {"label": "RULE VIII > SECTION 3. ...", "words": [(word, page), ...]}
    """
    sections = []
    current_part = ""   # e.g. "RULE VIII"
    current = {"label": "", "words": []}

    for page_no, lines in enumerate(pages, start=1):   # page_no is 1-based
        for line in lines:
            if PART_RE.match(line) or SECTION_RE.match(line):
                if PART_RE.match(line):
                    current_part = line[:60]
                    label = current_part
                else:
                    label = f"{current_part} > {line[:80]}" if current_part else line[:80]
                if current["words"]:
                    sections.append(current)
                current = {"label": label, "words": []}
            # Keep each word together with its page number
            current["words"].extend((word, page_no) for word in line.split())

    if current["words"]:
        sections.append(current)
    return sections


# ---------------------------------------------------------------------------
# 4. SIZE: merge tiny sections, split big ones
# ---------------------------------------------------------------------------
def merge_small(sections: list[dict]) -> list[dict]:
    """Glue sections shorter than MIN_WORDS onto the following section."""
    merged = []
    carry = None   # a small section waiting to be glued to the next one
    for sec in sections:
        if carry:
            # Keep the more specific label: "RULE IX > Section 1..." beats "RULE IX"
            if sec["label"].startswith(carry["label"]):
                label = sec["label"]
            else:
                label = carry["label"] or sec["label"]
            sec = {"label": label, "words": carry["words"] + sec["words"]}
            carry = None
        if len(sec["words"]) < MIN_WORDS:
            carry = sec
        else:
            merged.append(sec)
    if carry:   # leftover small piece at the very end
        if merged:
            merged[-1]["words"] += carry["words"]
        else:
            merged.append(carry)
    return merged


def window(words: list, size: int = MAX_WORDS, overlap: int = OVERLAP) -> list[list]:
    """Split a long word list into overlapping windows: [0:450], [400:850], ..."""
    if len(words) <= size:
        return [words]
    step = size - overlap
    return [words[i:i + size] for i in range(0, len(words) - overlap, step)]


# ---------------------------------------------------------------------------
# 5. LABEL: build the final chunk records
# ---------------------------------------------------------------------------
def make_chunks(source: dict) -> list[dict]:
    """Run read -> clean -> split -> size for one document and attach metadata."""
    pdf_path = settings.raw_dir / source["filename"]
    pages = clean_pages(read_pages(pdf_path))
    sections = merge_small(split_sections(pages))

    chunks = []
    for sec in sections:
        for piece in window(sec["words"]):
            page_numbers = [page for _, page in piece]
            chunks.append({
                "chunk_id": f"{source['doc_id']}__{len(chunks):04d}",
                "doc_id": source["doc_id"],
                "title": source["title"],
                "law_number": source["law_number"],
                "doc_type": source["doc_type"],
                "date": source["date"],
                "url": source["url"],
                "section": sec["label"],
                "page_start": min(page_numbers),
                "page_end": max(page_numbers),
                "text": " ".join(word for word, _ in piece),
                "n_words": len(piece),
            })
    return chunks


# ---------------------------------------------------------------------------
# 6. SAVE + report
# ---------------------------------------------------------------------------
def main():
    all_chunks = []
    print(f"{'document':40s} {'chunks':>6s} {'with section':>12s}")
    for source in load_sources():
        chunks = make_chunks(source)
        with_section = sum(1 for c in chunks if c["section"])
        print(f"{source['doc_id']:40s} {len(chunks):6d} {with_section:12d}")
        all_chunks.extend(chunks)

    settings.index_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.index_dir / "chunks.jsonl"
    with open(out_path, "w", encoding="utf-8") as f:
        for chunk in all_chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    sizes = sorted(c["n_words"] for c in all_chunks)
    print(f"\nTotal: {len(all_chunks)} chunks -> {out_path}")
    print(f"Words per chunk: min {sizes[0]}, median {sizes[len(sizes) // 2]}, max {sizes[-1]}")

    # Show 5 random chunks so a human can check them against the PDFs.
    # A fixed "seed" makes the random choice the same every run.
    random.seed(42)
    print("\n=== 5 random chunks to check against the PDF ===")
    for c in random.sample(all_chunks, 5):
        print(f"\n[{c['doc_id']}] section: {c['section'] or '(none)'} | pages {c['page_start']}-{c['page_end']}")
        print("   ", c["text"][:300], "...")


if __name__ == "__main__":
    main()
