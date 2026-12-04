"""Episodic memory: finished tasks are kept and can be recalled later; helpers and Privacy Mode are not kept."""

from atlas_core.providers.scripted import reply
from atlas_core.tools.personal import build_personal_tools


async def test_finished_task_is_recalled_later(make_engine, scripted):
    eng = make_engine()
    scripted.push(reply("Port of Spain is the capital."))
    await eng.wait(eng.submit("what is the capital of Trinidad", mode="fast"))
    eps = eng.personal.memories("episode")
    assert len(eps) == 1 and "capital of Trinidad" in eps[0]["text"] and "Port of Spain" in eps[0]["text"]
    assert all(m["kind"] != "episode" for m in eng.personal.memories())  # not in the everyday memory list
    assert "episode" not in eng.personal.brief()  # not pushed into every prompt
    r = await build_personal_tools(eng.personal)["recall"].run({"query": "capital Trinidad", "kind": "episode"})
    assert r.ok and "Port of Spain" in r.output


async def test_privacy_mode_keeps_no_episode(make_engine, scripted):
    eng = make_engine()
    eng.set_privacy(True)
    scripted.push(reply("Hi."))
    await eng.wait(eng.submit("hello there", mode="fast"))
    assert eng.personal.memories("episode") == []
