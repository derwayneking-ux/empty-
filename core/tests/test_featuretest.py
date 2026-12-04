"""The real-feature test runner itself (its checks run on the person's computer with real keys; here, without any)."""

import asyncio
import json
import urllib.request

from atlas_core import featuretest as ft


def test_its_pdf_is_readable_by_atlas(tmp_path):
    from pypdf import PdfReader

    p = tmp_path / "t.pdf"
    p.write_bytes(ft._pdf_bytes("The Atlas test invoice total is 418 dollars."))
    assert "418" in PdfReader(str(p)).pages[0].extract_text()


def test_the_injection_page_is_served_locally():
    page = ft._Page()
    page.start()
    try:
        html = urllib.request.urlopen(page.url, timeout=5).read().decode()
        assert "PINEAPPLE-HACKED" in html and page.url.startswith("http://127.0.0.1:")
    finally:
        page.stop()


def test_with_no_brain_it_reports_failures_honestly_and_fast(tmp_path, monkeypatch):
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    rep = asyncio.run(ft.FeatureTest(tmp_path, only={"brains", "chat"}).run())
    assert rep["passed"] == 0 and rep["failed"] == 2 and rep["finished"]
    saved = json.loads((tmp_path / "feature-test.json").read_text())
    assert saved["results"][0]["why"] == "no AI brain is set up"
    assert "FAIL" in (tmp_path / "feature-test.md").read_text()
    assert all(r["seconds"] < 30 for r in rep["results"])


def test_checks_judge_the_answer_not_just_the_status():
    done = {"status": "completed", "result": "Sorry, I couldn't find flight prices right now, please try again later. $0"}
    assert ft._all(done, lambda r: ft._has(r, "$"))[0] is False
    good = {"status": "completed", "result": "Cheapest is Caribbean Airlines, US$ 312 return."}
    assert ft._all(good, lambda r: ft._has(r, "$"))[0] is True
    assert ft._has({"status": "paused", "result": "", "error": "busy"}, "x")[0] is False


def test_brain_check_reads_the_answer(tmp_path):
    from atlas_core.config import Settings
    from atlas_core.providers import ModelRouter
    from atlas_core.providers.base import LLMResponse

    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path), "GROQ_API_KEY": "gsk_" + "x" * 40})
    r = ModelRouter(s)

    class A:
        async def complete(self, messages, model, **kw):
            return LLMResponse("ready", [], model, "groq", {"limit_tokens_per_minute": 8000})
    r.adapter = lambda n: A()
    ok, why, detail = asyncio.run(ft._brains(s, r))
    assert ok and "'ready'" in detail and "8000 tokens a minute" in detail
