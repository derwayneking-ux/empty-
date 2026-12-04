"""Saying the same thing twice keeps one memory (idea taken from reviewing HawkinsDB, which keeps every copy)."""

from atlas_core.db import Database
from atlas_core.providers.scripted import reply
from atlas_core.tools.personal import Personal


def test_same_fact_is_kept_once_but_different_kinds_and_episodes_are_not_merged(settings):
    p = Personal(Database(settings.db_path), settings)
    a = p.remember("My car is a Honda Civic", "fact")
    b = p.remember("  my car is a honda civic.  ", "fact")
    assert b["id"] == a["id"] and b["duplicate"] is True
    assert len(p.memories("fact")) == 1
    assert p.remember("My car is a Honda Civic", "note")["id"] != a["id"]  # a note is a different kind
    assert p.remember("My car is a red Honda Civic", "fact")["id"] != a["id"]  # it says something more
    e1 = p.remember("Checked flights POS to MIA", "episode")
    e2 = p.remember("Checked flights POS to MIA", "episode")
    assert e1["id"] != e2["id"]  # the same task done twice is two episodes


def test_old_copies_take_prompt_space_once(settings):
    db = Database(settings.db_path)
    p = Personal(db, settings)
    for i in range(3):  # copies saved by an older Atlas, before the check existed
        db.execute("INSERT INTO memories(id,kind,title,text,created_at) VALUES(?,?,?,?,?)", (f"old{i}", "fact", "", "Works nights", float(i)))
    p.remember("Likes tea", "preference")
    brief = p.brief()
    assert brief.count("Works nights") == 1 and "Likes tea" in brief


async def test_remember_tool_says_it_was_already_saved(make_engine, scripted):
    eng = make_engine()
    scripted.push(reply("", [("remember", {"text": "Dentist is Dr Ali", "kind": "person"})]), reply("Noted."),
                  reply("", [("remember", {"text": "dentist is Dr Ali.", "kind": "person"})]), reply("Already had that."))
    await eng.wait(eng.submit("my dentist is Dr Ali", mode="fast"))
    run = await eng.wait(eng.submit("remember my dentist is Dr Ali", mode="fast"))
    assert run["status"] == "completed"
    assert len(eng.personal.memories("person")) == 1
    tool_msgs = [m["content"] for m in scripted.calls[-1]["messages"] if m.get("role") == "tool"]
    assert any("Already remembered" in c for c in tool_msgs)
