"""
ui.py - Phase 8: the web page (Gradio) people use to ask questions.

Gradio builds a web page from Python: we describe boxes and buttons, and say
which Python function runs when the button is clicked. No HTML/JavaScript needed.

The page shows:
  - the required disclaimer, always visible at the top
  - a question box + example questions (English and Taglish)
  - the answer, then each source with a link that opens the PDF at the right page
"""

import gradio as gr

from src.generate import short_section
from src.service import DISCLAIMER, MAX_QUESTION_CHARS, ask

TITLE = "PH Government Docs Copilot"
DESCRIPTION = (
    "Ask about **13th month pay, maternity & paternity leave, SSS, PhilHealth, Pag-IBIG** "
    "and the **TRAIN income tax law**. Answers come only from 11 official documents, with "
    "citations. English, Filipino or Taglish are all fine."
)
EXAMPLES = [
    "How is the 13th month pay computed?",
    "How many days of maternity leave does a solo parent get?",
    "What is the SSS contribution rate in 2025?",
    "Magkano ang maximum fund salary sa Pag-IBIG?",
    "May 13th month pay ba ang empleyadong nag-resign?",
]
CSS = """
#disclaimer { border-left: 4px solid #d97706; background: rgba(217,119,6,0.10);
              padding: 10px 14px; border-radius: 6px; font-weight: 600; }
"""


def format_sources(sources: list[dict]) -> str:
    """Markdown list of sources. The ones the answer actually cites come first."""
    if not sources:
        return ""
    ordered = sorted(sources, key=lambda s: not s["cited"])     # cited (True) first
    lines = ["### Sources"]
    for s in ordered:
        mark = "✅ cited" if s["cited"] else "· also retrieved"
        name = s["law_number"] or s["title"]
        section = short_section(s["section"])        # e.g. "SEC. 5": tells two page-12 chunks apart
        where = f"{section}, page {s['page']}" if section else f"page {s['page']}"
        lines.append(
            f"- **{name}**, {where} ({mark}) — [open PDF at page {s['page']}]({s['url']})\n"
            f"  <br><sub>{s['title']}</sub>"
        )
    return "\n".join(lines)


def on_ask(question: str) -> tuple[str, str, str]:
    """Runs when the user clicks Ask. Returns (answer, sources, footer) as Markdown."""
    try:
        result = ask(question)
    except ValueError as e:                 # empty / too long question
        return f"⚠️ {e}", "", ""

    answer = "### Answer\n" + result["answer"]
    if result["refusal_reason"] in ("low_score", "llm"):
        answer += ("\n\n*My documents cover labor benefits, SSS, PhilHealth, Pag-IBIG and income tax. "
                   "Try rephrasing, or check the official agency website.*")
    ms = result["latency_ms"]
    footer = f"<sub>Answered in {ms['total'] / 1000:.1f} s · mode: {result['mode']}"
    footer += f" · model: {result['model']}</sub>" if result["model"] else "</sub>"
    return answer, format_sources(result["sources"]), footer


def build_ui() -> gr.Blocks:
    # analytics_enabled=False: don't send usage statistics to Gradio's servers.
    with gr.Blocks(title=TITLE, analytics_enabled=False) as demo:
        gr.Markdown(f"# 🇵🇭 {TITLE}\n{DESCRIPTION}")
        gr.Markdown(f"⚠️ {DISCLAIMER}", elem_id="disclaimer")

        question = gr.Textbox(
            label="Your question", placeholder="e.g. Ilang araw ang paternity leave?",
            lines=2, max_length=MAX_QUESTION_CHARS,
        )
        ask_button = gr.Button("Ask", variant="primary")
        gr.Examples(examples=EXAMPLES, inputs=question, label="Try an example")

        answer = gr.Markdown(label="Answer")
        sources = gr.Markdown()
        footer = gr.Markdown()

        # Clicking the button OR pressing Enter in the box runs on_ask.
        # concurrency_limit=2: at most 2 questions are answered at the same time;
        # others wait in Gradio's queue (protects the free-tier Gemini quota and CPU).
        for trigger in (ask_button.click, question.submit):
            trigger(on_ask, inputs=question, outputs=[answer, sources, footer], concurrency_limit=2)
    return demo
