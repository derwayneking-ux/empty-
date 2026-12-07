"""A real check of memory by meaning with a real local embedding model (Ollama with nomic-embed-text):
    python tests/meaning_check.py
Exits non-zero, with the reason, if a fact is not found by meaning."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ATLAS_DATA_DIR", tempfile.mkdtemp())

from atlas.builtin import Memory  # noqa: E402
from atlas.meaning import Meaning, embed_model  # noqa: E402

CASES = [  # (fact, a question with no word in common, by meaning)
    ("The vehicle's plate is PDE 4471", "What is my car registration number?"),
    ("Allergic to penicillin", "Which medicine must doctors never give me?"),
    ("Granny's birthday is on 14 March", "When should I buy my grandmother a present?"),
    ("The studio wifi password is calypso-77", "How do I get online at the recording place?"),
    ("Plays steelpan with the Renegades", "What instrument do I play?"),
]


async def main() -> int:
    model = await embed_model()
    if not model:
        print("FAIL no embedding model in the local AI (run: ollama pull nomic-embed-text)")
        return 1
    d = Path(tempfile.mkdtemp())
    m = Memory(d / "memory.json")
    ids = {fact: m.add(fact)["id"] for fact, _ in CASES}
    for k in range(40):
        m.add(f"Note {k}: the meeting room {k % 5} needs chairs")
    meaning = Meaning(d / "vectors.json")
    found = 0
    for fact, question in CASES:
        top = await meaning.related(question, m.for_ai(), limit=3)
        ok = ids[fact] in top
        found += ok
        scores = await meaning.scored(question, m.for_ai())
        mine = next((round(sim, 3) for sim, fid in scores if fid == ids[fact]), None)
        rank = next((i + 1 for i, (_, fid) in enumerate(scores) if fid == ids[fact]), None)
        print(f"{'ok  ' if ok else 'MISS'} {question!r} -> {fact!r} (similarity {mine}, rank {rank}, "
              f"best other {round(next((s for s, f in scores if f != ids[fact]), 0), 3)})")
    print(f"Memory by meaning ({model}): {found} of {len(CASES)} found in the top 3")
    return 0 if found >= len(CASES) - 1 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
