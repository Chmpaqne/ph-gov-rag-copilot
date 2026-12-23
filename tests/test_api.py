"""
Fast tests for the web app (Phase 8). No models, no Gemini:
the real answer function is swapped for a fake one ("monkeypatching").

TestClient sends pretend HTTP requests to the app inside Python,
so no server needs to be running.
"""

import pytest
from fastapi.testclient import TestClient

import src.service as service
from src.api import app
from src.ui import format_sources, on_ask

FAKE_SOURCE = {
    "title": "Paternity Leave Act of 1996", "law_number": "RA 8187", "section": "SEC. 2",
    "page": 1, "cite": "[RA 8187, SEC. 2, p. 1]", "url": "https://example.gov.ph/ra8187.pdf#page=1",
    "preview": "seven (7) days with full pay", "score": 0.03, "cited": True,
}


def fake_answer_question(retriever, question, mode):
    return {
        "question": question, "mode": mode, "answer": "7 days with full pay [RA 8187, SEC. 2, p. 1].",
        "refused": False, "refusal_reason": None, "top_score": 0.03, "model": "fake-model",
        "sources": [FAKE_SOURCE, {**FAKE_SOURCE, "page": 2, "cited": False}],
        "latency_ms": {"retrieval": 120, "generation": 900, "total": 1020},
    }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(service, "answer_question", fake_answer_question)
    monkeypatch.setattr(service, "get_retriever", lambda: None)
    return TestClient(app)      # not used as "with TestClient(...)": startup (model loading) is skipped


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ask_returns_answer_sources_and_disclaimer(client):
    response = client.post("/ask", json={"question": "  Ilang araw ang paternity leave?  "})
    assert response.status_code == 200
    body = response.json()
    assert body["question"] == "Ilang araw ang paternity leave?"        # spaces trimmed
    assert body["sources"][0]["cite"] == "[RA 8187, SEC. 2, p. 1]"
    assert body["disclaimer"] == "For information only, not legal advice. Check the official source."


@pytest.mark.parametrize("payload", [{}, {"question": ""}, {"question": "x" * 501}])
def test_ask_rejects_bad_input(client, payload):
    assert client.post("/ask", json=payload).status_code == 422


def test_blank_question_rejected_after_trimming(client):
    response = client.post("/ask", json={"question": "    "})
    assert response.status_code == 422
    assert "type a question" in response.json()["detail"]


def test_web_page_is_served_with_disclaimer(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Understand government information with" in response.text
    assert "not an official government website" in response.text
    assert "For information only, not legal advice. Check the official source." in response.text


@pytest.mark.parametrize("path", ["/static/app.js", "/static/styles.css",
                                  "/static/logo.svg", "/static/fonts/geist-latin-wght-normal.woff2"])
def test_page_assets_are_served(client, path):
    assert client.get(path).status_code == 200


def test_classic_gradio_page_still_works(client):
    response = client.get("/classic/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_documents_lists_the_collection(client):
    docs = client.get("/documents").json()
    assert len(docs) == 11
    assert {"doc_id", "title", "law_number", "date", "url"} <= set(docs[0])
    assert all(d["url"].startswith("http") for d in docs)


def test_ui_shows_cited_sources_first_with_page_links(monkeypatch):
    monkeypatch.setattr(service, "answer_question", fake_answer_question)
    monkeypatch.setattr(service, "get_retriever", lambda: None)
    answer, sources, footer = on_ask("Ilang araw ang paternity leave?")
    assert "7 days" in answer
    assert sources.index("✅ cited") < sources.index("also retrieved")
    assert "#page=1" in sources
    assert "1.0 s" in footer
    assert on_ask("")[0].startswith("⚠️")                               # friendly error, no crash
    assert format_sources([]) == ""
