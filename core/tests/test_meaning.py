"""Meaning-based memory search. SIMULATED brains: a toy embedding endpoint (one dimension per concept) and a fake
fast brain. The real ones are Gemini's free embeddings, Ollama, or Groq; they are checked by the feature test."""

import asyncio
import json

import httpx

from atlas_core.meaning import Embedder, Meaning, cosine
from atlas_core.providers.base import LLMResponse
from atlas_core.tools.personal import Personal, build_personal_tools

CONCEPTS = [("car", "honda", "civic", "drive", "vehicle", "toyota"), ("dog", "puppy", "rex", "pet"),
            ("allergy", "allergic", "peanut", "peanuts", "eat"), ("birthday", "born", "march")]


def toy_vector(text):
    t = text.lower()
    return [float(sum(w in t for w in c)) + 0.01 for c in CONCEPTS]


def toy_transport(calls):
    def handle(req):
        body = json.loads(req.content)
        calls.append(body["input"])
        return httpx.Response(200, json={"data": [{"index": i, "embedding": toy_vector(x)} for i, x in enumerate(body["input"])]})
    return httpx.MockTransport(handle)


def _setup(settings, embedder=None, router=None):
    from atlas_core.db import Database

    db = Database(settings.db_path)
    p = Personal(db, settings)
    p.meaning = Meaning(db, settings, router, embedder=embedder)
    tools = build_personal_tools(p)
    return db, p, tools


def test_vectors_find_a_memory_that_shares_no_word_with_the_question(settings):
    calls = []
    emb = Embedder("test", "http://x", "k", "toy", transport=toy_transport(calls))
    db, p, tools = _setup(settings, emb)
    try:
        for t in ("I bought a Honda Civic last year", "My dog is called Rex", "I'm allergic to peanuts"):
            asyncio.run(tools["remember"].run({"text": t}))
        assert len(calls) == 3  # each memory embedded once, when saved
        out = asyncio.run(tools["recall"].run({"query": "what vehicle do I own?"}))
        assert "Honda Civic" in out.output and "Rex" not in out.output
        assert out.data["results"][0]["matched_by"] == "meaning"
        out = asyncio.run(tools["recall"].run({"query": "anything I can't eat?"}))
        assert "peanuts" in out.output
    finally:
        db.close()


def test_keyword_hits_still_come_first(settings):
    emb = Embedder("test", "http://x", "k", "toy", transport=toy_transport([]))
    db, p, tools = _setup(settings, emb)
    try:
        asyncio.run(tools["remember"].run({"text": "My dog is called Rex"}))
        asyncio.run(tools["remember"].run({"text": "Rex Hotel in Port of Spain has good roti"}))
        rows = asyncio.run(tools["recall"].run({"query": "Rex hotel"})).data["results"]
        assert rows[0]["text"].startswith("Rex Hotel") and rows[0]["matched_by"] == "words"
    finally:
        db.close()


class FastBrain:
    def __init__(self, fail=False):
        self.fail, self.asked = fail, []

    async def complete(self, role, messages, **kw):
        self.asked.append(messages[-1].content)
        if self.fail:
            raise RuntimeError("busy")
        return LLMResponse("vehicle, Honda, Toyota, Civic, drive", [], "m", "groq", {})


def test_without_vectors_the_fast_brain_suggests_related_words(settings):
    brain = FastBrain()
    db, p, tools = _setup(settings, router=brain)
    try:
        asyncio.run(tools["remember"].run({"text": "I bought a Honda Civic last year"}))
        out = asyncio.run(tools["recall"].run({"query": "what car do I have"}))
        assert "Honda Civic" in out.output and brain.asked == ["what car do I have"]
    finally:
        db.close()


def test_a_busy_brain_never_breaks_memory(settings):
    db, p, tools = _setup(settings, router=FastBrain(fail=True))
    try:
        asyncio.run(tools["remember"].run({"text": "My dog is called Rex"}))
        assert "Rex" in asyncio.run(tools["recall"].run({"query": "Rex"})).output
        assert "Nothing" in asyncio.run(tools["recall"].run({"query": "what car do I have"})).output
    finally:
        db.close()


def test_cosine():
    assert round(cosine([1, 0], [1, 0]), 3) == 1.0 and cosine([1, 0], [0, 1]) == 0.0
