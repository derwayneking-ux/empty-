"""Quick commands: everyday requests run on this computer with no AI call (real engine, scripted brain never used)."""

from atlas_core import quickcmd


def test_matches_whole_everyday_sentences():
    assert quickcmd.match("set a timer for 5 minutes") == ("timer_set", {"minutes": 5.0})
    assert quickcmd.match("Atlas, set a timer for ten minutes for the rice") == ("timer_set", {"minutes": 10.0, "label": "Rice"})
    assert quickcmd.match("start a timer for half an hour") == ("timer_set", {"hours": 0.5})
    assert quickcmd.match("What time is it?") == ("current_time", {})
    assert quickcmd.match("pause the music please") == ("media_control", {"action": "play_pause"})
    assert quickcmd.match("next song") == ("media_control", {"action": "next"})
    assert quickcmd.match("turn the volume down") == ("media_control", {"action": "volume_down", "times": 3})
    assert quickcmd.match("add milk, eggs and bread to the shopping list") == (
        "list_add", {"items": ["milk", "eggs", "bread"], "list": "shopping"})
    assert quickcmd.match("what's on my shopping list") == ("list_show", {"list": "shopping"})
    assert quickcmd.match("cancel all timers") == ("timer_cancel", {"which": "all"})


def test_anything_more_goes_to_a_brain():
    for text in ["set a timer for 5 minutes and email Bob", "pause the music and call mom", "what time is it in Tokyo",
                 "set a timer for zero minutes", "add milk to the list then order it online", "", "play some jazz",
                 "x" * 200]:
        assert quickcmd.match(text) is None, text


async def test_quick_command_runs_without_any_ai_call(make_engine, scripted):
    eng = make_engine()
    rid = eng.submit("add milk and bread to the shopping list")
    run = await eng.wait(rid)
    assert run["status"] == "completed"
    assert run["verification"] == {"skipped": True, "quick": True}
    assert scripted.calls == []  # no brain was asked
    msgs = eng.db.messages(run["conversation_id"])
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    show = await eng.wait(eng.submit("show me the shopping list", conversation_id=run["conversation_id"]))
    assert "milk" in show["result"].lower() and "bread" in show["result"].lower()
    assert scripted.calls == []


async def test_quick_command_still_asks_when_the_policy_says_ask(make_engine, scripted):
    from atlas_core.providers.scripted import reply

    eng = make_engine()
    scripted.push(reply("Sure, I can add that once you approve."))
    rid = eng.submit("add milk to the shopping list", autonomy="assist")  # assist asks before personal actions
    await eng.wait(rid)
    assert scripted.calls, "a request that needs approval must take the normal path"
    assert (eng.db.get_run(rid)["state"] or {}).get("phase") != "quick"


async def test_explicit_mode_skips_quick_path(make_engine, scripted):
    from atlas_core.providers.scripted import reply

    eng = make_engine()
    scripted.push(reply("It is time."))
    run = await eng.wait(eng.submit("what time is it", mode="fast"))
    assert run["status"] == "completed" and scripted.calls
