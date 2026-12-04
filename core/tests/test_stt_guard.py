"""Speech-to-text drops what Whisper itself scores as not speech (idea from a review of isair/jarvis, re-implemented).

SIMULATED: the speech service is an httpx MockTransport answering the way Groq's verbose_json does. Not yet checked
against live Groq.
"""

from __future__ import annotations

import httpx
import pytest

from atlas_core.providers.openai_chat import OpenAIChatProvider, speech_only


def seg(text, no_speech=0.02, logprob=-0.2, ratio=1.3):
    return {"text": text, "no_speech_prob": no_speech, "avg_logprob": logprob, "compression_ratio": ratio}


def test_made_up_lines_on_noise_are_dropped_and_real_speech_kept():
    payload = {"text": " Research flights to Miami. Thanks for watching!",
               "segments": [seg(" Research flights to Miami."), seg(" Thanks for watching!", no_speech=0.91, logprob=-0.4)]}
    assert speech_only(payload) == "Research flights to Miami."


def test_whispers_own_rule_needs_both_no_speech_and_low_confidence():
    # likely silence AND unsure of the words: dropped
    assert speech_only({"segments": [seg("Og þú laxur", no_speech=0.7, logprob=-1.4)]}) == ""
    # likely silence but sure of the words (a quiet, clear "stop"): kept
    assert speech_only({"segments": [seg("Stop.", no_speech=0.7, logprob=-0.3)]}) == "Stop."


def test_a_repeating_loop_is_dropped():
    loop = "I'm going to go to the store. " * 8
    assert speech_only({"segments": [seg("Play some music."), seg(loop, ratio=3.1)]}) == "Play some music."


def test_replies_without_segments_pass_through():
    assert speech_only({"text": "hello there"}) == "hello there"
    assert speech_only({"text": "hello", "segments": []}) == "hello"
    assert speech_only({}) == ""
    assert speech_only({"segments": [seg("ok", no_speech=None, logprob="bad")]}) == "ok"


@pytest.mark.asyncio
async def test_whisper_models_are_asked_for_segment_scores():
    asked = []

    def handle(req: httpx.Request) -> httpx.Response:
        fmt = req.content.split(b'name="response_format"')[1].split(b"\r\n\r\n")[1].split(b"\r\n")[0].decode()
        asked.append(fmt)
        if fmt == "verbose_json":
            return httpx.Response(200, json={"text": " What's the weather? Subtitles by Amara.org",
                                             "segments": [seg(" What's the weather?"),
                                                          seg(" Subtitles by Amara.org", no_speech=0.95, logprob=-0.6)]})
        return httpx.Response(200, json={"text": "plain"})

    p = OpenAIChatProvider("groq", "https://api.groq.test/openai/v1", "gsk_test", max_retries=0,
                           transport=httpx.MockTransport(handle))
    assert await p.transcribe(b"x" * 100, "speech.webm", "whisper-large-v3-turbo") == "What's the weather?"
    # a model that isn't Whisper keeps the plain format it supports
    assert await p.transcribe(b"x" * 100, "speech.webm", "gpt-4o-mini-transcribe") == "plain"
    assert asked == ["verbose_json", "json"]
    await p.aclose()
