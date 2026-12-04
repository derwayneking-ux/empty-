"""Stress: many tasks at once all finish, each keeps its own answer, and episodes are kept for each."""

import asyncio

from atlas_core.providers.scripted import reply


async def test_thirty_tasks_at_once(make_engine, scripted):
    eng = make_engine()
    for i in range(30):
        scripted.push(reply(f"answer {i}"))
    ids = [eng.submit(f"question number {i}", mode="fast") for i in range(30)]
    runs = await asyncio.gather(*(eng.wait(r, 30) for r in ids))
    assert all(r["status"] == "completed" for r in runs)
    assert sorted(r["result"] for r in runs) == sorted(f"answer {i}" for i in range(30))
    assert len(eng.personal.memories("episode", limit=100)) == 30
