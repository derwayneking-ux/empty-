"""Memory by meaning (a stand-in embedding model here; the real one in tests/meaning_check.py, in CI)."""

from __future__ import annotations

import asyncio

from atlas.builtin import Memory
from atlas.meaning import Meaning, cosine

TOPICS = {"vehicle": [1, 0, 0], "car": [1, 0, 0], "plate": [0.9, 0.1, 0], "registration": [0.9, 0.1, 0],
          "food": [0, 1, 0], "roti": [0, 1, 0], "hungry": [0, 0.9, 0.1], "music": [0, 0, 1], "pan": [0, 0, 1]}


def fake_vector(text):
    v = [0.01, 0.01, 0.01]
    for w, t in TOPICS.items():
        if w in text.lower():
            v = [a + b for a, b in zip(v, t)]
    return v


def test_facts_found_by_meaning_not_words(tmp_path):
    calls = []

    async def embedder(model, texts):
        calls.append(len(texts))
        return [fake_vector(t) for t in texts]

    async def finder():
        return "nomic-embed-text"

    m = Memory(tmp_path / "memory.json")
    plate = m.add("The vehicle's plate is PDE 4471")
    roti = m.add("Favourite roti shop: Patraj in San Juan")
    m.add("Plays steelpan in the Renegades band")
    for k in range(60):
        m.add(f"Filler note {k}")
    meaning = Meaning(tmp_path / "vectors.json", embedder, finder)
    ids = asyncio.run(meaning.related("What's my car registration?", m.for_ai()))
    assert ids[0] == plate["id"] and roti["id"] not in ids
    assert asyncio.run(meaning.related("I'm hungry", m.for_ai()))[0] == roti["id"]
    assert calls == [63, 1, 1]  # the facts once (then kept), the question each time
    assert "PDE 4471" in m.prompt("What's my car registration?", ids)  # an old fact, no shared word, reaches the AI
    assert "PDE 4471" not in m.prompt("What's my car registration?")  # by words alone it would not


def test_no_model_means_words_as_before(tmp_path):
    async def finder():
        return None

    m = Memory(tmp_path / "memory.json")
    m.add("x")
    assert asyncio.run(Meaning(tmp_path / "v.json", None, finder).related("anything", m.for_ai())) == []
    assert round(cosine([1, 0], [1, 0]), 3) == 1.0 and cosine([1, 0], [0, 1]) == 0.0 and cosine([0, 0], [1, 1]) == 0.0


def test_task_labels_go_before_facts_and_questions(tmp_path):
    import asyncio

    from atlas.meaning import Meaning, prefixes

    seen = []

    async def embedder(model, texts):
        seen.extend(texts)
        return [[1.0, 0.0] for _ in texts]

    async def finder():
        return "nomic-embed-text:latest"

    m = Meaning(tmp_path / "v.json", embedder, finder)
    asyncio.run(m.related("What instrument do I play?", [{"id": "a", "fact": "Plays steelpan"}]))
    assert seen == ["search_document: Plays steelpan", "search_query: What instrument do I play?"]
    assert prefixes("all-minilm") == ("", "")
