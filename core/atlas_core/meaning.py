"""Meaning-based memory search: "what car do I drive?" finds "I bought a Honda Civic", which shares no word with it.

Three ways, best first, all free:
  1. Embeddings (vectors) from a brain that offers them for free: Gemini's free tier (gemini-embedding-001) or a model on
     this computer through Ollama (nomic-embed-text). Each memory's vector is stored once; a question is compared with
     all of them (cosine similarity). Hundreds of memories take well under a millisecond to compare.
  2. Without an embedding brain: the fast AI brain (Groq) rewrites the question into the words a matching memory
     would use ("car" -> "vehicle Honda Toyota drive"), and the keyword index is searched again with them.
  3. The keyword index (SQLite FTS5, BM25) on its own, as before, when no brain answers.

Keyword hits always count, so nothing that matched before is lost.
"""

from __future__ import annotations

import array
import math
import re
import time
from typing import Any

import httpx

SCHEMA = """CREATE TABLE IF NOT EXISTS memory_vec (id TEXT PRIMARY KEY, model TEXT NOT NULL, vec BLOB NOT NULL, created_at REAL NOT NULL);"""
MIN_SIMILARITY = {"gemini": 0.62, "ollama": 0.55, "test": 0.5}


def _pack(v: list[float]) -> bytes:
    return array.array("f", v).tobytes()


def _unpack(b: bytes) -> list[float]:
    a = array.array("f")
    a.frombytes(b)
    return list(a)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class Embedder:
    """Turns text into vectors through an OpenAI-compatible /embeddings endpoint."""

    def __init__(self, name: str, base_url: str, api_key: str, model: str, transport: Any = None) -> None:
        self.name, self.base_url, self.api_key, self.model = name, base_url.rstrip("/"), api_key, model
        self._transport = transport

    @property
    def tag(self) -> str:
        return f"{self.name}:{self.model}"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=20, transport=self._transport) as c:
            r = await c.post(f"{self.base_url}/embeddings", headers={"Authorization": f"Bearer {self.api_key}"},
                             json={"model": self.model, "input": [t[:2000] for t in texts]})
        if r.status_code != 200:
            raise RuntimeError(f"{self.name} embeddings answered {r.status_code}: {r.text[:160]}")
        data = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
        return [d["embedding"] for d in data]


def pick_embedder(settings: Any) -> Embedder | None:
    """Gemini's free embeddings if a Gemini key is set; else Ollama on this computer if an embedding model is named."""
    import os

    g = settings.providers.get("gemini")
    if g is not None and g.configured:
        return Embedder("gemini", g.base_url, g.api_key, os.environ.get("GEMINI_EMBED_MODEL", "gemini-embedding-001"))
    o = settings.providers.get("ollama")
    model = os.environ.get("OLLAMA_EMBED_MODEL")
    if o is not None and model:
        return Embedder("ollama", o.base_url, "ollama", model)
    return None


class Meaning:
    def __init__(self, db: Any, settings: Any, router: Any = None, embedder: Embedder | None = None) -> None:
        self.db, self.settings, self.router = db, settings, router
        self.embedder = embedder if embedder is not None else pick_embedder(settings)
        self.last_how = "keywords"
        self._broken_until = 0.0
        db.execute(SCHEMA)

    def how(self) -> str:
        if self.embedder is not None:
            return f"meaning (vectors from {self.embedder.name})"
        if self.router is not None:
            return "meaning (the fast brain suggests related words)"
        return "keywords only"

    # ------------------------------------------------------------------ vectors
    async def _fill(self) -> None:
        """Embed every memory that has no vector from the current embedder yet (in batches)."""
        e = self.embedder
        rows = self.db.query("SELECT m.id, m.title, m.text FROM memories m LEFT JOIN memory_vec v ON v.id=m.id AND v.model=? "
                             "WHERE v.id IS NULL LIMIT 200", (e.tag,))
        for i in range(0, len(rows), 50):
            part = rows[i:i + 50]
            vecs = await e.embed([f"{r['title']} {r['text']}".strip() for r in part])
            for r, v in zip(part, vecs):
                self.db.execute("INSERT OR REPLACE INTO memory_vec(id, model, vec, created_at) VALUES(?,?,?,?)",
                                (r["id"], e.tag, _pack(v), time.time()))

    async def _by_vector(self, query: str, limit: int, kind: str | None) -> list[dict[str, Any]]:
        e = self.embedder
        await self._fill()
        q = (await e.embed([query]))[0]
        rows = self.db.query("SELECT m.*, v.vec FROM memories m JOIN memory_vec v ON v.id=m.id AND v.model=?"
                             + (" WHERE m.kind=?" if kind else ""), ((e.tag, kind) if kind else (e.tag,)))
        floor = MIN_SIMILARITY.get(e.name, 0.55)
        scored = []
        for r in rows:
            s = cosine(q, _unpack(r.pop("vec")))
            if s >= floor:
                r["similarity"] = round(s, 3)
                scored.append(r)
        scored.sort(key=lambda r: -r["similarity"])
        return scored[:limit]

    # ------------------------------------------------------------------ related words from the fast brain
    async def _related_words(self, query: str) -> list[str]:
        from .providers.base import Message

        resp = await self.router.complete("fast", [
            Message("system", "List 12 single words or short names that a saved personal note answering this question "
                              "would likely contain (synonyms, specific examples, related things). Words only, comma separated."),
            Message("user", query[:300])], purpose="memory search", max_wait=5.0)
        words = [w.strip().lower() for w in re.split(r"[,\n]", resp.content or "") if w.strip()]
        return [w for w in words if re.fullmatch(r"[\w' -]{2,30}", w)][:12]

    # ------------------------------------------------------------------ the search
    async def recall(self, personal: Any, query: str, limit: int = 8, kind: str | None = None) -> list[dict[str, Any]]:
        hits = personal.recall(query, limit, kind)
        if not re.findall(r"\w+", query or ""):
            self.last_how = "latest"
            return hits
        seen = {h["id"] for h in hits}
        extra: list[dict[str, Any]] = []
        now = time.time()
        if now >= self._broken_until:
            try:
                if self.embedder is not None:
                    extra = await self._by_vector(query, limit, kind)
                    self.last_how = "meaning (vectors)"
                elif self.router is not None and len(hits) < limit:
                    words = await self._related_words(query)
                    if words:
                        extra = personal.recall(" ".join(words), limit, kind)
                    self.last_how = "meaning (related words)"
            except Exception:  # noqa: BLE001 - a busy or missing brain must never break memory: keywords still answer
                self._broken_until = now + 60
                self.last_how = "keywords (the meaning search was unavailable)"
        # Meaning hits first when the keyword search found nothing; otherwise keyword hits keep their place.
        merged = (extra + hits) if not hits else (hits + extra)
        out, ids = [], set()
        for r in merged:
            if r["id"] not in ids:
                ids.add(r["id"])
                r["matched_by"] = "words" if r["id"] in seen else "meaning"
                out.append(r)
        return out[:limit]

    async def index_new(self, memory_id: str) -> None:
        """Embed one new memory now, so it is found by meaning straight away (failures are retried at the next search)."""
        if self.embedder is None:
            return
        try:
            await self._fill()
        except Exception:  # noqa: BLE001
            pass
