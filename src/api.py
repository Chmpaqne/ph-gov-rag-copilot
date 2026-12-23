"""
api.py - Phase 8: the web server. One app, two doors:

    /            the web page, for people                  (src/web/: HTML + CSS + JS)
    /ask         POST JSON in, JSON out                    (used by the page, curl, other apps)
    /documents   the 11 documents in the collection        (the page's "Sources" panel)
    /health      quick "are you alive?" check, for Docker/Hugging Face (Phase 9-10)
    /docs        automatic, clickable API documentation (FastAPI makes it for free)
    /classic     the first, simpler Gradio interface       (src/ui.py)

Run from the project root:
    python -m src.api
then open http://localhost:7860 in your browser.
"""

import csv
from contextlib import asynccontextmanager
from pathlib import Path

import gradio as gr
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import settings
from src.service import DISCLAIMER, MAX_QUESTION_CHARS, ask, get_retriever
from src.ui import CSS, build_ui

PORT = 7860          # Hugging Face Spaces expects this port (Phase 10)
WEB_DIR = Path(__file__).parent / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once when the server starts: load the models BEFORE the first user arrives."""
    print("Loading models and indexes...")
    retriever = get_retriever()
    retriever.search("warm-up", mode=settings.app_mode)    # first search loads the embedder
    print(f"Ready: {len(retriever.chunks)} chunks, mode={settings.app_mode}")
    yield


app = FastAPI(
    title="PH Government Docs RAG Copilot",
    description=f"Cited answers from Philippine government documents. {DISCLAIMER}",
    version="1.0.0",
    lifespan=lifespan,
)


# ----- request / response shapes (FastAPI checks them and documents them in /docs)
class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS,
                          examples=["How many days of maternity leave does a solo parent get?"])


class Source(BaseModel):
    title: str
    law_number: str
    section: str
    page: int
    cite: str
    url: str
    preview: str
    score: float
    cited: bool


class Document(BaseModel):
    doc_id: str
    title: str
    law_number: str
    doc_type: str
    date: str
    url: str


class AskResponse(BaseModel):
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None
    sources: list[Source]
    mode: str
    model: str | None
    latency_ms: dict[str, int]
    disclaimer: str


# ----- endpoints
@app.get("/health")
def health():
    return {"status": "ok", "mode": settings.app_mode}


@app.get("/documents", response_model=list[Document])
def documents():
    """The documents the answers come from (read from data/sources.csv)."""
    with open(settings.sources_csv, encoding="utf-8", newline="") as f:
        return [{key: row.get(key) or "" for key in Document.model_fields} for row in csv.DictReader(f)]


@app.post("/ask", response_model=AskResponse)
def ask_endpoint(request: AskRequest):
    # A plain "def" (not "async def"): FastAPI runs it in a worker thread,
    # so a slow Gemini call doesn't freeze the whole server.
    try:
        return ask(request.question)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


# ----- the web page: index.html at "/", its CSS/JS/fonts/logo under "/static"
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(WEB_DIR / "index.html")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

# The first Gradio interface stays available at /classic.
# run_history=False: don't keep a "Runs" panel of past questions in the page.
app = gr.mount_gradio_app(app, build_ui(), path="/classic", css=CSS, theme=gr.themes.Soft(), run_history=False)


if __name__ == "__main__":
    # 0.0.0.0 = accept connections from outside this machine/container (needed in Docker).
    uvicorn.run(app, host="0.0.0.0", port=PORT)
