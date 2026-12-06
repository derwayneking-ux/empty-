"""Atlas's local-AI client against a small server that speaks Ollama's own API (/api/chat)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from atlas import brains, llm


class Fake:
    def __init__(self):
        self.requests, self.replies = [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.requests.append((self.path, body))
                status, reply = outer.replies.pop(0)
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setitem(llm.PROVIDERS, "ollama", {**llm.PROVIDERS["ollama"], "base_url": f.url + "/v1"})
    yield f
    f.srv.shutdown()


TOOLS = [{"name": "calculate", "description": "Calculate.", "parameters": {"type": "object", "properties": {}}}]


def test_uses_ollamas_own_api_with_a_big_enough_window(fake):
    fake.replies.append((200, {"message": {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "calculate", "arguments": {"expression": "2*21"}}}]}, "done_reason": "stop"}))
    r = asyncio.run(llm.complete("ollama", "", "llama3.2", "sys", [llm.user_message("2*21?")], TOOLS))
    path, body = fake.requests[0]
    assert path == "/api/chat" and body["stream"] is False and body["options"]["num_ctx"] >= 8192
    assert 0 < body["options"]["num_predict"] <= 4096  # a small model must not write for ever
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert body["tools"][0]["function"]["name"] == "calculate"
    assert r.tool_calls[0].name == "calculate" and r.tool_calls[0].arguments == {"expression": "2*21"}

    # the next turn sends the call back with arguments as an object, and the result as a tool message
    history = [llm.user_message("2*21?"), r.assistant_message,
               *llm.tool_results_messages("openai", [(r.tool_calls[0], "42", False)])]
    fake.replies.append((200, {"message": {"role": "assistant", "content": "It is 42."}, "done_reason": "stop"}))
    r2 = asyncio.run(llm.complete("ollama", "", "llama3.2", "sys", history, TOOLS))
    sent = fake.requests[1][1]["messages"]
    assert sent[2]["tool_calls"][0]["function"]["arguments"] == {"expression": "2*21"}
    assert sent[3]["role"] == "tool" and sent[3]["content"] == "42"
    assert r2.text == "It is 42." and not r2.tool_calls


def test_clear_messages_for_local_ai_problems(fake, monkeypatch):
    fake.replies.append((404, {"error": "model \"llama3.2\" not found, try pulling it first"}))
    with pytest.raises(llm.LLMError, match="ollama pull llama3.2"):
        asyncio.run(llm.complete("ollama", "", "llama3.2", "s", [llm.user_message("hi")], []))
    fake.replies.append((200, {"message": {"role": "assistant", "content": "long"}, "done_reason": "length"}))
    assert asyncio.run(llm.complete("ollama", "", "llama3.2", "s", [llm.user_message("hi")], [])).stopped == "max_tokens"
    monkeypatch.setitem(llm.PROVIDERS, "ollama", {**llm.PROVIDERS["ollama"], "base_url": "http://127.0.0.1:9/v1"})
    with pytest.raises(llm.LLMError, match="not running"):
        asyncio.run(llm.complete("ollama", "", "llama3.2", "s", [llm.user_message("hi")], []))


def spec(name, desc):
    return {"name": name, "description": desc, "parameters": {}}


def test_small_brains_get_core_tools_plus_the_relevant_ones():
    specs = [spec(n, "core") for n in brains.CORE_TOOLS] + [
        spec("make_sheet", "Create an Excel spreadsheet with rows."),
        spec("make_slides", "Create a PowerPoint presentation."),
        spec("window_close", "Close a window by its title."),
        spec("contact_find", "Find contacts by name."),
    ] + [spec(f"filler_{i}", "Something unrelated entirely.") for i in range(40)]
    names = [t["name"] for t in brains.pick_tools(specs, "Make me a spreadsheet of my expenses")]
    assert names[: len(brains.CORE_TOOLS)] == brains.CORE_TOOLS
    assert "make_sheet" in names and "window_close" not in names and not any(n.startswith("filler") for n in names)
    names = [t["name"] for t in brains.pick_tools(specs, "yes, go on", keep=["window_close"])]
    assert "window_close" in names
    assert len(brains.pick_tools(specs, "presentation spreadsheet window contacts close find", limit=12)) <= 12


def test_vision_sends_the_image_the_way_ollama_expects(fake):
    fake.replies.append((200, {"message": {"role": "assistant", "content": "A red square."}, "done_reason": "stop"}))
    answer = asyncio.run(llm.look("ollama", "", "llava", "What is this?", b"\x89PNG fake"))
    msgs = fake.requests[0][1]["messages"]
    assert len(msgs) == 1  # the question alone, no system prompt: small local vision models answer it best
    msg = msgs[0]
    assert answer == "A red square." and fake.requests[0][1]["model"] == "llava"
    assert msg["content"] == "What is this?" and msg["images"] == [__import__("base64").b64encode(b"\x89PNG fake").decode()]


def test_a_tool_call_written_as_text_is_still_run(fake):
    tools = [{"name": "system_diagnose", "description": "Check this computer.", "parameters": {"type": "object"}}]
    for content in ['{"name": "system_diagnose", "parameters": {}}',
                    '```json\n{"name":"system_diagnose","arguments":{"deep":true}}\n```']:
        fake.replies.append((200, {"message": {"role": "assistant", "content": content}, "done_reason": "stop"}))
        r = asyncio.run(llm.complete("ollama", "", "llama3.2", "s", [llm.user_message("what is wrong?")], tools))
        assert [c.name for c in r.tool_calls] == ["system_diagnose"] and r.text == ""
    # a tool that was not offered, or JSON inside prose, is just text
    for content in ['{"name": "files_delete", "parameters": {"path": "x"}}', 'Here: {"name": "system_diagnose"}']:
        fake.replies.append((200, {"message": {"role": "assistant", "content": content}, "done_reason": "stop"}))
        r = asyncio.run(llm.complete("ollama", "", "llama3.2", "s", [llm.user_message("hi")], tools))
        assert not r.tool_calls and r.text == content


def test_requests_bring_in_the_tools_for_the_job():
    import atlas.brains as b
    from atlas.server import create_app

    specs = [t.spec() for t in create_app().state.assistant.tools.values()]

    def names(text):
        return [t["name"] for t in b.pick_tools(specs, text)]

    assert {"system_diagnose", "system_status"} <= set(names("Find out what's wrong with my computer."))
    assert {"daily_briefing", "calendar_list"} <= set(names("Prepare my day: what's on today?"))
    assert {"browser_tabs", "browser_tab_close"} <= set(names("close the YouTube tab in Edge"))
    assert "email_send" in names("email Sam the report")
    assert len(names("Find out what's wrong with my computer.")) <= 20
    # the other real-world missions the real-AI check runs
    assert "files_duplicates" in names("Find duplicate files in my Project folder.")
    assert {"contact_save", "contact_find"} <= set(names("Save Sam Rivera as a contact, phone +1 555 0100."))
    assert {"call_start", "contact_find"} <= set(names("Call Sam Rivera."))
    assert "watch_add" in names("Watch the file Project/notes.txt and tell me when it changes.")
    assert "doc_slides" in names("Make a PowerPoint presentation called solar.pptx about solar power.")
    assert "reminder_add" in names("Remind me to stretch in 10 minutes.")
    assert "calendar_add" in names("Put lunch with Sam on my calendar tomorrow at 1pm.")
    assert "undo_last" in names("Undo the last file change.")
    assert {"web_search", "web_read"} <= set(names("Research the boiling point of water on the web."))


def test_temperature_setting(monkeypatch):
    monkeypatch.delenv("ATLAS_OLLAMA_TEMPERATURE", raising=False)
    monkeypatch.setattr(llm, "OLLAMA_TEMPERATURE", None)
    assert "temperature" not in llm.ollama_options()  # the model's own
    monkeypatch.setattr(llm, "OLLAMA_TEMPERATURE", 0.3)
    assert llm.ollama_options()["temperature"] == 0.3
    for raw, want in (("0.1", 0.1), ("5", 2.0), ("-1", 0.0), ("warm", 0.3)):
        monkeypatch.setenv("ATLAS_OLLAMA_TEMPERATURE", raw)
        assert llm.ollama_options()["temperature"] == want, raw
    monkeypatch.setenv("ATLAS_OLLAMA_TEMPERATURE", "default")
    assert "temperature" not in llm.ollama_options()


def test_tool_calls_written_as_text_the_ways_a_real_model_wrote_them():
    from atlas.llm import _call_written_as_text as written

    offered = {"contact_save", "doc_slides", "system_diagnose"}
    # a missing ": " after "parameters" (a real contact_save)
    assert written('{"name":"contact_save","parameters{"name":"Sam Rivera","phone":"+1 555 0100"}}', offered) == {
        "name": "contact_save", "arguments": {"name": "Sam Rivera", "phone": "+1 555 0100"}}
    # a sentence first, the call at the end (a real doc_slides)
    got = written('Here is the revised output:\n\n{"name": "doc_slides", "parameters": {"path": "solar.pptx", '
                  '"slides": [{"title": "Sun"}]}}', offered)
    assert got == {"name": "doc_slides", "arguments": {"path": "solar.pptx", "slides": [{"title": "Sun"}]}}
    assert written('```json\n{"name": "system_diagnose", "parameters": {}}\n```', offered)["name"] == "system_diagnose"
    # quotes written as \" (a real reminder_add)
    assert written('{"name":"contact_save","parameters\\":{\\"name":"Sam","phone":"1"}}', offered) == {
        "name": "contact_save", "arguments": {"name": "Sam", "phone": "1"}}
    # not calls: a tool that was not offered, other JSON, text, a call in the middle of an answer
    for text in ('{"name": "files_delete", "parameters": {}}', 'Example: {"a": 1}', "Plain text.",
                 'I could run {"name": "system_diagnose", "parameters": {}} if you like.'):
        assert written(text, offered) is None, text


def test_a_call_cut_off_mid_way_is_closed_and_run():
    from atlas.llm import _call_written_as_text as written

    # what a real model wrote for a presentation, cut off before the end
    cut = ('{"name":"doc_slides","parameters":{"path":"solar.pptx","slides":[{"title":"What is solar power?",'
           '"bullets":[],"notes":""},{"title":"Benefits","bullets":["Clean", "Che')
    assert written(cut, {"doc_slides"}) == {"name": "doc_slides", "arguments": {"path": "solar.pptx", "slides": [
        {"title": "What is solar power?", "bullets": [], "notes": ""}, {"title": "Benefits", "bullets": ["Clean"]}]}}
    assert written('{"name":"other","parameters":{"a":', {"doc_slides"}) is None
    assert written('Here: {"name":"doc_slides","parameters":{"path":"x"', {"doc_slides"}) is None  # cut, after a sentence


def test_more_real_slips_in_written_calls():
    from atlas.llm import _call_written_as_text as written

    assert written('{"name":"web_search","parameters={"query":"boiling point"}}', {"web_search"}) == {
        "name": "web_search", "arguments": {"query": "boiling point"}}
    # a quote slip inside the last slide: everything up to the last good part is kept
    got = written('{"name":"doc_slides","parameters":{"path":"s.pptx","slides":[{"title":"Intro","bullets":[]},'
                  '{"title":"Benefits","bullets":["Clean "energy""]}]}}', {"doc_slides"})
    assert got["name"] == "doc_slides" and got["arguments"]["slides"][0] == {"title": "Intro", "bullets": []}


def test_token_counts_are_read_from_each_kind_of_answer(fake, monkeypatch):
    fake.replies.append((200, {"message": {"role": "assistant", "content": "Hi."}, "done_reason": "stop",
                               "prompt_eval_count": 812, "eval_count": 34}))
    r = asyncio.run(llm.complete("ollama", "", "llama3.2", "sys", [llm.user_message("hi")], []))
    assert (r.tokens_in, r.tokens_out) == (812, 34)
    # the OpenAI format (Groq, OpenAI, OpenRouter), against the same stand-in server
    monkeypatch.setitem(llm.PROVIDERS, "groq", {**llm.PROVIDERS["groq"], "base_url": fake.url + "/v1"})
    fake.replies.append((200, {"choices": [{"message": {"role": "assistant", "content": "Hello."}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1500, "completion_tokens": 12}}))
    r = asyncio.run(llm.complete("groq", "gsk_x", "m", "sys", [llm.user_message("hi")], []))
    assert (r.text, r.tokens_in, r.tokens_out) == ("Hello.", 1500, 12)
    fake.replies.append((200, {"choices": [{"message": {"role": "assistant", "content": "No usage."}}]}))
    r = asyncio.run(llm.complete("groq", "gsk_x", "m", "sys", [llm.user_message("hi")], []))
    assert (r.tokens_in, r.tokens_out) == (0, 0)  # a provider that reports nothing counts as nothing, not a guess
    fake.replies.append((429, {"error": {"message": "slow down"}}))
    with pytest.raises(llm.LLMError, match=r"\(429\)"):
        asyncio.run(llm.complete("groq", "gsk_x", "m", "sys", [llm.user_message("hi")], []))
