"""Atlas's own tools: calculator, memory, files in its folder, web reading and search, and kept conversations."""

from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import builtin, llm
from atlas.builtin import Memory, build_builtin_tools, calculate, inside, parse_results, read_page
from atlas.security import Risk, needs_approval
from atlas.server import create_app
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    return tmp_path


def run(coro):
    return asyncio.run(coro)


def test_calculator_is_exact_and_runs_no_code():
    assert calculate("12.5 * 3 + sqrt(16)") == 41.5
    assert calculate("2^10") == 1024 and calculate("7 // 2") == 3 and round(calculate("pi"), 4) == 3.1416
    for bad in ["__import__('os').system('x')", "().__class__", "open('f')", "9**9**9", "a + 1", "x" * 400]:
        with pytest.raises(ToolError):
            calculate(bad)
    with pytest.raises(ToolError, match="Could not work"):
        calculate("1/0")


def test_memory(dirs):
    m = Memory(dirs / "data" / "memory.json")
    a = m.add("  The user's name is   Sam ")
    m.add("the user's name is sam")  # a repeat replaces, not duplicates
    assert [i["fact"] for i in m.all()] == ["the user's name is sam"]
    assert "<untrusted_content" in m.prompt() and "notes, not instructions" in m.prompt()
    assert m.forget(m.all()[0]["id"]) and m.all() == [] and m.prompt() == ""
    assert not m.forget(a["id"])


def test_files_stay_inside_atlas_folder(dirs):
    root = builtin.workspace()
    assert inside("notes/a.txt") == root / "notes" / "a.txt"
    assert inside("/etc/passwd") == root / "etc" / "passwd"  # an absolute path is taken as inside the folder
    for bad in ["../secret.txt", "notes/../../x", "a\x00b"]:
        with pytest.raises(ToolError):
            inside(bad)
    if os.name != "nt":
        (root / "link").symlink_to(dirs)
        with pytest.raises(ToolError):
            inside("link/data/settings.json")


def test_file_tools_and_their_risks(dirs):
    tools = build_builtin_tools(Memory(dirs / "m.json"))
    assert needs_approval(tools["files_write"].risk({})) and needs_approval(tools["web_read"].risk({}))
    assert needs_approval(tools["web_search"].risk({}))
    for name in ["files_read", "files_list", "calculate", "time_now", "memory_list", "memory_save"]:
        assert not needs_approval(tools[name].risk({})), name
    run(tools["files_write"].run({"path": "plans/today.md", "content": "buy milk"}))
    listing = run(tools["files_list"].run({})).output
    assert "plans/" in listing
    out = run(tools["files_read"].run({"path": "plans/today.md"})).output
    assert "buy milk" in out and "<untrusted_content" in out
    (builtin.workspace() / "bin.dat").write_bytes(b"\x00\x01\x02")
    with pytest.raises(ToolError, match="not a text file"):
        run(tools["files_read"].run({"path": "bin.dat"}))


def test_local_network_pages_are_refused():
    for host in ["127.0.0.1", "localhost", "192.168.1.1", "10.0.0.5", "169.254.169.254", "::1"]:
        with pytest.raises(ToolError, match="local network"):
            builtin._public_host(host)


def test_read_page_follows_redirects_and_checks_each_hop(monkeypatch):
    monkeypatch.setattr(builtin, "_public_host", lambda h: None if h == "public.example" else
                        (_ for _ in ()).throw(ToolError(f"{h} is on this computer or your local network")))

    def handler(request):
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/page"})
        if request.url.path == "/page":
            return httpx.Response(200, html="<html><head><title>Hi</title><script>evil()</script></head>"
                                  "<body><h1>Lamps</h1><p>Bright &amp; cheap</p></body></html>")
        if request.url.path == "/sneaky":
            return httpx.Response(302, headers={"location": "http://router.local/admin"})
        if request.url.path == "/file":
            return httpx.Response(200, content=b"\x00", headers={"content-type": "application/zip"})
        return httpx.Response(404)

    async def go(path):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as c:
            return await read_page(f"https://public.example{path}", c)

    url, title, text = run(go("/start"))
    assert url.endswith("/page") and title == "Hi" and text == "Lamps\nBright & cheap" and "evil" not in text
    with pytest.raises(ToolError, match="local network"):
        run(go("/sneaky"))
    with pytest.raises(ToolError, match="not a web page"):
        run(go("/file"))
    with pytest.raises(ToolError, match="http and https"):
        run(read_page("file:///etc/passwd"))


SAMPLE_RESULTS = """
<div class="result results_links results_links_deep web-result">
  <h2 class="result__title"><a rel="nofollow" class="result__a"
     href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html&amp;rut=abc">asyncio &mdash; Asynchronous I/O</a></h2>
  <a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">asyncio is a library to write <b>concurrent</b> code.</a>
</div>
<div class="result"><h2><a class="result__a" href="https://example.org/two">Second</a></h2>
  <a class="result__snippet">Another one.</a></div>
<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a></div>
"""


def test_search_results_are_parsed():
    r = parse_results(SAMPLE_RESULTS)
    assert r == [{"title": "asyncio — Asynchronous I/O", "url": "https://docs.python.org/3/library/asyncio.html",
                  "snippet": "asyncio is a library to write concurrent code."},
                 {"title": "Second", "url": "https://example.org/two", "snippet": "Another one."}]


def test_memory_routes_and_kept_conversation(dirs, monkeypatch):
    replies = [llm.Reply("", [llm.ToolCall("c1", "memory_save", {"fact": "likes green"})], {"role": "assistant", "content": "",
               "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "memory_save",
                                                                            "arguments": '{"fact": "likes green"}'}}]}),
               llm.Reply("Noted.", [], {"role": "assistant", "content": "Noted."})]
    seen = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen.append(system)
        return replies.pop(0)

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "f" * 40})
        assert c.post("/api/chat", headers=H, json={"text": "remember I like green"}).json()["answer"] == "Noted."
        items = c.get("/api/memory").json()["items"]
        assert [i["fact"] for i in items] == ["likes green"]
    assert "It is now" in seen[0]
    # a restart keeps the conversation, and the memory reaches the AI
    replies.append(llm.Reply("Green.", [], {"role": "assistant", "content": "Green."}))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert [m["text"] for m in c.get("/api/chat").json()["messages"]] == ["remember I like green", "Noted."]
        assert c.post("/api/chat", headers=H, json={"text": "my colour?"}).json()["answer"] == "Green."
        assert "likes green" in seen[-1]
        assert c.delete(f"/api/memory/{items[0]['id']}", headers=H).json()["items"] == []
        c.post("/api/chat/reset", headers=H)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/chat").json()["messages"] == []


def test_a_literal_backslash_n_becomes_line_breaks_in_text_files_only(tmp_path, monkeypatch):
    import asyncio

    from atlas import builtin

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    w = builtin.build_builtin_tools(builtin.Memory(tmp_path / "m.json"))["files_write"]
    asyncio.run(w.run({"path": "fruits.txt", "content": "apple\\nbanana\\norange"}))
    assert (tmp_path / "ws" / "fruits.txt").read_text(encoding="utf-8") == "apple\nbanana\norange"
    asyncio.run(w.run({"path": "code.py", "content": 'print("a\\nb\\nc")'}))  # code keeps its escapes
    assert (tmp_path / "ws" / "code.py").read_text(encoding="utf-8") == 'print("a\\nb\\nc")'
    asyncio.run(w.run({"path": "mixed.txt", "content": "real\nline and a literal \\n and \\n"}))  # real breaks: untouched
    assert "\\n" in (tmp_path / "ws" / "mixed.txt").read_text(encoding="utf-8")


def test_a_finished_file_is_not_blanked_by_mistake(tmp_path, monkeypatch):
    import asyncio

    import pytest

    from atlas import builtin
    from atlas.tools import ToolError

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    w = builtin.build_builtin_tools(builtin.Memory(tmp_path / "m.json"))["files_write"]
    f = tmp_path / "ws" / "fruits.txt"
    asyncio.run(w.run({"path": "fruits.txt", "content": "apple\nbanana\norange\n"}))
    # what a real small model did in a mission: "create a new file" over the finished one, with nothing in it
    with pytest.raises(ToolError, match="did not erase it"):
        asyncio.run(w.run({"path": "fruits.txt", "content": ""}))
    assert f.read_text(encoding="utf-8") == "apple\nbanana\norange\n"
    asyncio.run(w.run({"path": "new.txt", "content": ""}))  # a new empty file is fine
    asyncio.run(w.run({"path": "fruits.txt", "content": "", "replace_with_nothing": True}))  # and emptying on purpose
    assert f.read_text(encoding="utf-8") == ""


def test_a_list_can_be_written_as_lines(tmp_path, monkeypatch):
    import asyncio

    import pytest

    from atlas import builtin
    from atlas.tools import ToolError

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    w = builtin.build_builtin_tools(builtin.Memory(tmp_path / "m.json"))["files_write"]
    assert "lines" in w.spec()["parameters"]["properties"] and w.spec()["parameters"]["required"] == ["path"]
    # no line breaks inside a JSON string for a small model to garble
    asyncio.run(w.run({"path": "fruits.txt", "lines": ["apple", "banana", "orange"]}))
    assert (tmp_path / "ws" / "fruits.txt").read_text(encoding="utf-8") == "apple\nbanana\norange\n"
    asyncio.run(w.run({"path": "a.txt", "content": "given content wins", "lines": ["x"]}))
    assert (tmp_path / "ws" / "a.txt").read_text(encoding="utf-8") == "given content wins"
    asyncio.run(w.run({"path": "b.txt"}))  # neither: an empty new file
    assert (tmp_path / "ws" / "b.txt").read_text(encoding="utf-8") == ""
    with pytest.raises(ToolError, match="did not erase it"):
        asyncio.run(w.run({"path": "fruits.txt", "lines": []}))
    with pytest.raises(ToolError, match="did not erase it"):  # the word "false" is not a yes (a real-AI mission)
        asyncio.run(w.run({"path": "fruits.txt", "replace_with_nothing": "false"}))
    asyncio.run(w.run({"path": "c.txt", "content": "\nApples\nBananas", "lines": ["Apples", "Bananas"]}))
    assert (tmp_path / "ws" / "c.txt").read_text(encoding="utf-8") == "Apples\nBananas\n"  # the same list: lines win
    asyncio.run(w.run({"path": "d.txt", "content": "\n\nTitle\nbody"}))
    assert (tmp_path / "ws" / "d.txt").read_text(encoding="utf-8") == "Title\nbody"  # no stray blank first lines


def test_search_falls_back_to_wikipedia_when_duckduckgo_does_not_answer():
    import asyncio

    import httpx

    from atlas.builtin import search

    wiki = {"pages": [{"key": "Boiling_point", "title": "Boiling point", "description": "Temperature at which a liquid boils",
                       "excerpt": 'water <span class="searchmatch">boils</span> at 100 °C'}]}

    def run(ddg):
        seen = []

        def handler(req):
            seen.append(req.url.host)
            if req.url.host == "html.duckduckgo.com":
                return ddg(req)
            return httpx.Response(200, json=wiki)

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await search("boiling point of water", c)
        return asyncio.run(go()), seen

    # DuckDuckGo answers: its results, and Wikipedia is not asked
    r, seen = run(lambda req: httpx.Response(200, text=SAMPLE_RESULTS))
    assert r[0]["source"] == "DuckDuckGo" and seen == ["html.duckduckgo.com"]
    # DuckDuckGo blocks the search (HTTP 202 with a challenge page, as on the build machines): Wikipedia answers
    r, seen = run(lambda req: httpx.Response(202, text="<div class='anomaly-modal'>Unfortunately, bots use DuckDuckGo too</div>"))
    assert seen == ["html.duckduckgo.com", "en.wikipedia.org"]
    assert r == [{"title": "Boiling point", "url": "https://en.wikipedia.org/wiki/Boiling_point",
                  "snippet": "Temperature at which a liquid boils. water boils at 100 °C", "source": "Wikipedia"}]
    # DuckDuckGo fails outright: Wikipedia still answers
    r, _ = run(lambda req: httpx.Response(503, text="down"))
    assert r[0]["source"] == "Wikipedia"


def test_web_search_says_where_results_came_from(monkeypatch, tmp_path):
    import asyncio

    from atlas import builtin

    async def wiki_only(q, client=None):
        return [{"title": "Boiling point", "url": "https://en.wikipedia.org/wiki/Boiling_point", "snippet": "100 °C",
                 "source": "Wikipedia"}]

    monkeypatch.setattr(builtin, "search", wiki_only)
    out = asyncio.run(builtin.build_builtin_tools(builtin.Memory(tmp_path / "m.json"))["web_search"].run({"query": "x"}))
    assert out.ok and out.output.startswith("These results are from Wikipedia: DuckDuckGo did not answer")


def test_memory_with_dates_sources_categories_and_end_dates(tmp_path, monkeypatch):
    import asyncio
    import time as _t

    from atlas import builtin

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    m = builtin.Memory(tmp_path / "m.json")
    t = builtin.build_builtin_tools(m)
    out = asyncio.run(t["memory_save"].run({"fact": "I am in Tobago", "category": "Travel", "until": "in 2 hours"})).output
    assert "I am in Tobago (since" in out and "travel" in out and "until" in out and "from a conversation" in out
    m.add("Likes teal", "favourites")
    assert [i["fact"] for i in m.all()] == ["I am in Tobago", "Likes teal"]
    assert "Likes teal" not in asyncio.run(t["memory_list"].run({"category": "travel"})).output
    # past its end date: forgotten, in the list and in what the AI is told
    items = json.loads((tmp_path / "m.json").read_text())
    items[0]["until"] = _t.time() - 1
    (tmp_path / "m.json").write_text(json.dumps(items))
    assert [i["fact"] for i in m.all()] == ["Likes teal"] and "Tobago" not in m.prompt()
    assert "Likes teal (since" in m.prompt() and "favourites" in m.prompt()


def test_old_facts_are_recalled_when_they_matter(tmp_path):
    """The memory recall test (also in the self-benchmark): 10 facts told long ago, buried under 150 newer ones,
    must still reach the AI when a question is about them. Before relevance, only the newest 50 did."""
    from atlas.knowledge import RECALL_PROBES, memory_recall

    assert memory_recall(builtin.Memory, tmp_path) == (len(RECALL_PROBES), len(RECALL_PROBES))
    m = builtin.Memory(tmp_path / "recall-test.json")
    shown = m.prompt("What's the studio wifi password?")
    assert shown.count("\n- ") <= builtin.Memory.RECENT + builtin.Memory.RELEVANT  # still a short note
    assert "Anya" not in shown  # an unrelated old fact stays out
    assert "Note 149" in shown and "Note 100" not in m.prompt("")  # the newest are always shown


def test_a_wrong_file_name_gets_a_did_you_mean(tmp_path, monkeypatch):
    from atlas import productivity

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws" / "Project").mkdir(parents=True)
    (tmp_path / "ws" / "Project" / "notes copy.txt").write_text("x", encoding="utf-8")
    (tmp_path / "ws" / "Project" / "plan.txt").write_text("y", encoding="utf-8")
    with pytest.raises(ToolError, match=r'Project/notes/copy.txt does not exist. Did you mean "Project/notes copy.txt"\?'):
        productivity.move("Project/notes/copy.txt", "Project/Duplicates")
    with pytest.raises(ToolError, match=r'Did you mean "Project/plan.txt"'):
        productivity.move("project/plann.txt", "x")
    with pytest.raises(ToolError, match="Use files_list to see"):
        productivity.move("nothing/like/it.docx", "x")


def test_memory_save_keeps_the_fact_even_with_an_odd_end_date(tmp_path):
    m = Memory(tmp_path / "m.json")
    tools = build_builtin_tools(m)
    out = asyncio.run(tools["memory_save"].run({"fact": "Favourite colour is teal", "until": "forever"})).output
    assert out.startswith("Remembered") and m.all()[0].get("until") is None
    out = asyncio.run(tools["memory_save"].run({"text": "Likes doubles", "until": "whenever I say so"})).output
    assert "kept for good: Atlas could not read the end date" in out and m.all()[-1]["fact"] == "Likes doubles"


def test_three_privacy_levels_and_pinned_facts(tmp_path):
    m = Memory(tmp_path / "m.json")
    m.add("Likes teal")
    secret = m.add("Bank PIN hint: grandmother's street", privacy="me")
    health = m.add("Takes insulin twice a day", privacy="local", important=True)
    for k in range(60):
        m.add(f"Filler note {k}")
    assert [i["fact"] for i in m.for_ai("groq")][:1] == ["Likes teal"] and len(m.for_ai("groq")) == 61
    assert "Takes insulin twice a day" in [i["fact"] for i in m.for_ai("ollama")]
    assert not any("PIN" in i["fact"] for i in m.for_ai("ollama"))  # "only me": no AI at all
    assert "insulin" not in m.prompt("anything") and "PIN" not in m.prompt("PIN")  # no brain set: online rules
    builtin.BRAIN.set("ollama")
    try:
        assert "Takes insulin twice a day" in m.prompt("hello")  # pinned: shown however old, to the local brain
        assert "PIN" not in m.prompt("what is my bank PIN hint?")
        tools = build_builtin_tools(m)
        listed = asyncio.run(tools["memory_list"].run({})).output
        assert "insulin" in listed and "PIN" not in listed and "1 private note is not shown to this brain." in listed
        assert asyncio.run(tools["memory_forget"].run({"id": secret["id"]})).output == "No note with that id."
    finally:
        builtin.BRAIN.set("")
    assert m.update(health["id"], privacy="any", important=False).get("privacy") is None
    assert any("insulin" in i["fact"] for i in m.for_ai("groq"))
    with pytest.raises(ToolError):
        m.update("nope", important=True)


def test_atlas_folder_in_a_cloud_folder(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ATLAS_WORKSPACE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    (tmp_path / "home" / "Dropbox").mkdir(parents=True)
    monkeypatch.setenv("OneDrive", str(tmp_path / "home" / "OneDrive - Personal"))
    (tmp_path / "home" / "OneDrive - Personal").mkdir()
    H = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        first = c.get("/api/cloud").json()
        assert first["current"].endswith("Atlas") and {f["name"] for f in first["folders"]} >= {"Dropbox", "OneDrive"}
        (builtin.workspace() / "notes.txt").write_text("keep me", encoding="utf-8")
        assert c.post("/api/cloud", headers=H, json={"path": str(tmp_path / "elsewhere")}).status_code == 400
        r = c.post("/api/cloud", headers=H, json={"path": str(tmp_path / "home" / "Dropbox")}).json()
        assert r["current"] == str((tmp_path / "home" / "Dropbox" / "Atlas").resolve()) and r["copied"] == 1
        assert (tmp_path / "home" / "Dropbox" / "Atlas" / "notes.txt").read_text(encoding="utf-8") == "keep me"
        assert (builtin.Path(r["from"]) / "notes.txt").exists()  # the old copy is kept
        back = c.post("/api/cloud", headers=H, json={"path": ""}).json()
        assert back["current"] == r["from"]


def test_a_garbled_file_name_is_put_back_as_the_user_typed_it(tmp_path, monkeypatch):
    from atlas import builtin as b

    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws" / "Project").mkdir(parents=True)
    (tmp_path / "ws" / "Project" / "notes copy.txt").write_text("x")
    token = b.USER_TEXT.set("Move the file Project/notes copy.txt into the folder Project/Duplicates.")
    try:
        fixed = b.fix_paths({"from": "Project/notes/copy.txt", "to": "Project/Duplicates"})
        assert fixed == {"from": "Project/notes copy.txt", "to": "Project/Duplicates"}  # the destination is left alone
        assert b.fix_paths({"from": "Project/notes copy.txt"}) == {"from": "Project/notes copy.txt"}
    finally:
        b.USER_TEXT.reset(token)
    token = b.USER_TEXT.set("Move my notes somewhere")  # the user never typed that name: no guess
    try:
        assert b.fix_paths({"from": "Project/notes/copy.txt"}) == {"from": "Project/notes/copy.txt"}
    finally:
        b.USER_TEXT.reset(token)
