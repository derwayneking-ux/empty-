"""Memory by meaning: with a small embedding model in the local AI (Ollama), Atlas finds the facts that mean the same
as your question even when no word is shared ("my car's registration" finds "the vehicle's plate is PDE 4471").

Everything stays on this computer: the model runs locally, and the vectors are kept in Atlas's data folder. With no
embedding model installed, memory works by words as before; installing one ("ollama pull nomic-embed-text") is enough
to turn this on.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any

import httpx

EMBED_MODELS = ("nomic-embed-text", "mxbai-embed-large", "embeddinggemma", "all-minilm", "snowflake-arctic-embed")
MIN_SIMILARITY = 0.55
_found: dict[str, Any] = {"model": None, "at": 0.0}


def _key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def embed_model() -> str | None:
    """An embedding model installed in the local AI, looked up at most every ten minutes."""
    if time.time() - _found["at"] < 600:
        return _found["model"]
    from . import local_models

    try:
        names = [m["name"] for m in await local_models.installed()]
    except Exception:  # noqa: BLE001 - no local AI: memory by words
        names = []
    _found.update(at=time.time(), model=next((n for want in EMBED_MODELS for n in names if n.split(":")[0] == want), None))
    return _found["model"]


async def embed(model: str, texts: list[str]) -> list[list[float]]:
    from . import local_models

    async with httpx.AsyncClient(base_url=local_models.base_url(), timeout=120, trust_env=False) as c:
        r = await c.post("/api/embed", json={"model": model, "input": texts})
    r.raise_for_status()
    return r.json()["embeddings"]


# Some embedding models were trained with a short task label before the text; without it they match meaning poorly.
PREFIXES = {  # model name start: (before a stored fact, before a question)
    "nomic-embed-text": ("search_document: ", "search_query: "),
    "mxbai-embed-large": ("", "Represent this sentence for searching relevant passages: "),
    "snowflake-arctic-embed": ("", "Represent this sentence for searching relevant passages: "),
    "embeddinggemma": ("title: none | text: ", "task: search result | query: "),
}


def prefixes(model: str) -> tuple[str, str]:
    name = model.split("/")[-1]
    return next((v for k, v in PREFIXES.items() if name.startswith(k)), ("", ""))


class Meaning:
    def __init__(self, path: Path, embedder=embed, model_finder=embed_model):
        self.path, self.embedder, self.model_finder = path, embedder, model_finder

    def _load(self, model: str) -> dict[str, list[float]]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d.get("vectors", {}) if d.get("model") == model and d.get("labels") == list(prefixes(model)) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, model: str, vectors: dict[str, list[float]]) -> None:
        from .config import write_private

        write_private(self.path, json.dumps({"model": model, "labels": list(prefixes(model)), "vectors": vectors}))

    async def related(self, text: str, facts: list[dict[str, Any]], limit: int = 8) -> list[str]:
        """The ids of the facts closest in meaning to the text (none when no embedding model is installed)."""
        return [fid for sim, fid in (await self.scored(text, facts))[:limit] if sim >= MIN_SIMILARITY]

    async def scored(self, text: str, facts: list[dict[str, Any]]) -> list[tuple[float, str]]:
        """(similarity, fact id) for every fact, closest first."""
        if not text.strip() or not facts:
            return []
        model = await self.model_finder()
        if not model:
            return []
        doc, query = prefixes(model)
        vectors = self._load(model)
        missing = [f for f in facts if _key(f["fact"]) not in vectors][:200]
        if missing:
            for f, v in zip(missing, await self.embedder(model, [doc + f["fact"] for f in missing])):
                vectors[_key(f["fact"])] = [round(x, 5) for x in v]
            keep = {_key(f["fact"]) for f in facts}
            self._save(model, {k: v for k, v in vectors.items() if k in keep})
        q = (await self.embedder(model, [query + text]))[0]
        return sorted(((cosine(q, vectors[_key(f["fact"])]), f["id"]) for f in facts if _key(f["fact"]) in vectors),
                      reverse=True)
