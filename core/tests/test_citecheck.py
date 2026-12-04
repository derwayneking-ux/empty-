"""Citation checker: every cited claim is checked against the page Atlas actually read (simulated pages, real engine)."""

import json

from atlas_core import citecheck
from atlas_core.providers.scripted import reply
from atlas_core.security import Risk
from atlas_core.tools import Tool, ToolResult, _obj

PAGES = {
    "https://example.org/rain": "Port of Spain weather records. Average yearly rainfall is 1,850 mm. The wet season runs June to December.",
    "https://example.org/pop": "Trinidad and Tobago census. The population in 2011 was 1,328,019 people. Port of Spain is the capital.",
    "https://example.org/ferry": "The inter-island ferry takes about 2.5 hours between Port of Spain and Scarborough.",
}

ANSWER = (
    "Port of Spain gets about 1,850 mm of rain a year (https://example.org/rain). "
    "The 2011 census counted 1,328,019 people (https://example.org/pop). "
    "The ferry to Scarborough takes about 2.5 hours (https://example.org/ferry). "
    "Port of Spain has the busiest airport in the Caribbean (https://example.org/pop)."
)


def _messages(urls):
    msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "name": "web_read", "arguments": {"url": u}}
                                                                 for i, u in enumerate(urls)]}]
    msgs += [{"role": "tool", "tool_call_id": f"c{i}", "name": "web_read", "content": PAGES[u]} for i, u in enumerate(urls)]
    return msgs


def test_claims_are_found_inline_and_from_a_numbered_source_list():
    got = citecheck.claims(ANSWER)
    assert [c["url"] for c in got] == ["https://example.org/rain", "https://example.org/pop", "https://example.org/ferry",
                                       "https://example.org/pop"]
    assert got[0]["claim"].startswith("Port of Spain gets about 1,850 mm")
    numbered = "The wet season runs June to December [1].\nThe capital is Port of Spain [2].\n\nSources:\n[1] https://example.org/rain\n[2] https://example.org/pop"
    got = citecheck.claims(numbered)
    assert [(c["url"]) for c in got] == ["https://example.org/rain", "https://example.org/pop"]
    assert citecheck.claims("No sources here, just an opinion.") == []


def test_precheck_catches_unread_pages_and_numbers_the_page_never_had():
    texts = citecheck.page_texts(_messages(["https://example.org/rain", "https://example.org/pop"]))
    items = [{"claim": "Rainfall is 2,400 mm a year", "url": "https://example.org/rain"},
             {"claim": "The ferry takes 2.5 hours", "url": "https://example.org/ferry"},
             {"claim": "The census counted 1,328,019 people", "url": "https://www.example.org/pop/"}]
    r = citecheck.precheck(items, texts)
    assert r[0]["verdict"] == "unsupported" and "2400" in r[0]["why"]
    assert r[1]["verdict"] == "unread"
    assert "verdict" not in r[2] and "1,328,019" in r[2]["excerpt"]  # same page despite www. and trailing slash


class _Router:
    def __init__(self, verdicts):
        self.verdicts, self.calls = verdicts, []

    async def complete(self, role, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        r = reply(json.dumps({"results": self.verdicts}))
        r.provider, r.model = "gemini", "g"
        return r


async def test_one_bad_citation_out_of_four_is_caught_by_a_different_brain():
    router = _Router([{"n": 1, "verdict": "supported", "why": "states 1,850 mm"},
                      {"n": 2, "verdict": "supported", "why": "census figure"},
                      {"n": 3, "verdict": "supported", "why": "2.5 hours"},
                      {"n": 4, "verdict": "unsupported", "why": "the page says nothing about airports"}])
    rep = await citecheck.check(router, ANSWER, _messages(list(PAGES)), prefer_not="groq")
    assert [c["verdict"] for c in rep["claims"]] == ["supported", "supported", "supported", "unsupported"]
    assert rep["ok"] is False and rep["summary"].startswith("3 of 4")
    assert rep["checked_by"] == {"provider": "gemini", "model": "g", "independent": True}
    assert router.calls[0]["prefer_not"] == "groq"
    sent = router.calls[0]["messages"][1].content
    assert "busiest airport" in sent and "<excerpt>" in sent
    assert "airport" in citecheck.feedback(rep) and "rain" not in citecheck.feedback(rep).split("\n", 1)[1]


async def test_brain_is_not_asked_when_every_claim_fails_the_quick_checks():
    router = _Router([])
    rep = await citecheck.check(router, "Rainfall is 9,999 mm (https://example.org/rain).", _messages(["https://example.org/rain"]))
    assert rep["claims"][0]["verdict"] == "unsupported" and router.calls == []


async def test_research_run_sends_a_bad_citation_back_once_then_passes(make_engine, scripted):
    eng = make_engine()

    async def web_read(a):
        return ToolResult(True, PAGES[a["url"]], {"url": a["url"]})

    eng.tools["web_read"] = Tool("web_read", "Read a web page.", _obj({"url": {"type": "string"}}, ["url"]), lambda a: Risk.READ, web_read, "web")
    fixed = ANSWER.replace(" Port of Spain has the busiest airport in the Caribbean (https://example.org/pop).", "")
    scripted.push(
        reply(json.dumps({"steps": ["read sources", "answer"], "uncertainty": "low"})),
        reply("", [("web_read", {"url": u}) for u in PAGES]),
        reply(ANSWER),
        reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []})),
        reply(json.dumps({"results": [{"n": 1, "verdict": "supported"}, {"n": 2, "verdict": "supported"},
                                      {"n": 3, "verdict": "supported"}, {"n": 4, "verdict": "unsupported", "why": "no airport"}]})),
        reply(fixed),
        reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []})),
        reply(json.dumps({"results": [{"n": 1, "verdict": "supported"}, {"n": 2, "verdict": "supported"}, {"n": 3, "verdict": "supported"}]})),
    )
    run = await eng.wait(eng.submit("research rainfall, population and the ferry for Port of Spain", mode="research"))
    assert run["status"] == "completed", run
    assert "airport" not in run["result"]
    assert run["verification"]["citations"]["ok"] is True
    sent_back = [m for c in scripted.calls for m in c["messages"] if m["role"] == "user" and "[Citation check]" in m["content"]]
    assert sent_back and "busiest airport" in sent_back[0]["content"]
    steps = [s["kind"] for s in eng.db.steps(run["id"])]
    assert steps.count("citations") == 2
