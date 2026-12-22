"""Fast tests for generate.py: prompt building and citations. No API calls."""

from src.generate import REFUSAL_TEXT, build_prompt, cite_tag, short_section, source_info

CHUNK = {
    "title": "105-Day Expanded Maternity Leave Law (with IRR)",
    "law_number": "RA 11210",
    "section": "RULE IV > Section 1. Grant of Maternity Leave. - All covered",
    "page_start": 26,
    "page_end": 26,
    "url": "https://example.gov.ph/ra11210.pdf",
    "text": "All covered female workers shall be granted 105 days maternity leave with full pay.",
    "score": 4.7,
}


def test_short_section_keeps_rule_and_section():
    assert short_section(CHUNK["section"]) == "RULE IV, Section 1"
    assert short_section("SEC. 3. Grant of Maternity Leave.") == "SEC. 3"
    assert short_section("") == ""


def test_cite_tag_single_page_and_range():
    assert cite_tag(CHUNK) == "[RA 11210, RULE IV, Section 1, p. 26]"
    no_section = {**CHUNK, "section": "", "law_number": "", "page_end": 27}
    assert cite_tag(no_section) == "[105-Day Expanded Maternity Leave Law (with IRR), pp. 26-27]"


def test_prompt_contains_sources_cite_tags_and_question():
    prompt = build_prompt("Ilang araw ang maternity leave?", [CHUNK])
    assert "SOURCE 1:" in prompt
    assert "Cite as: [RA 11210, RULE IV, Section 1, p. 26]" in prompt
    assert "105 days" in prompt
    assert "QUESTION: Ilang araw ang maternity leave?" in prompt
    assert "SAME language as the QUESTION" in prompt


def test_source_info_detects_citation_and_page_link():
    answer = "You get 105 days [RA 11210, RULE IV, Section 1, p. 26]."
    info = source_info(CHUNK, answer)
    assert info["cited"] is True
    assert info["url"].endswith("#page=26")
    assert source_info(CHUNK, REFUSAL_TEXT)["cited"] is False


def test_merged_citation_still_counts_as_cited():
    answer = "105 days [RA 11210, SEC. 5, pp. 11-12, RA 11210, RULE IV, Section 1, p. 26]."
    assert source_info(CHUNK, answer)["cited"] is True
