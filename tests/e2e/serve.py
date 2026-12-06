"""Start Atlas for the end-to-end robot, with a scripted stand-in AI (the real one is tested separately).

    python tests/e2e/serve.py PORT

The stand-in AI is set up only here, in the test harness: nothing in the shipped app can switch it on. It plays every
role Atlas gives an AI: chat with tools, mission planner and verifier, council member and judge, and double-checker.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from atlas import launcher, llm  # noqa: E402


def _text(text):
    return llm.Reply(text, [], {"role": "assistant", "content": text})


def _call(name, args):
    call = llm.ToolCall("call-1", name, args)
    return llm.Reply("", [call], {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call-1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]})


def _describe_image(history):
    """What a vision brain would be sent: decode the picture for real and report its size and average colour."""
    import base64
    import io

    from PIL import Image, ImageStat

    for part in history[-1].get("content") or []:
        data = None
        if part.get("type") == "image_url":
            data = part["image_url"]["url"].split(",", 1)[1]
        elif part.get("type") == "image":
            data = part["source"]["data"]
        if data:
            img = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
            r, g, b = (round(x) for x in ImageStat.Stat(img).mean)
            return f"I see a picture of {img.width}x{img.height} pixels; its average colour is rgb({r}, {g}, {b})."
    return "I was not sent a picture."


async def stand_in(provider, key, model, system, history, tools, timeout=300.0):
    if "look at images" in system:
        return _text(_describe_image(history))
    first = str(history[0].get("content", "")) if history else ""
    last = dict(history[-1])
    content = last.get("content")
    if isinstance(content, list):  # Claude's format: tool results come back inside a user message
        results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
        if results:
            last = {"role": "tool", "content": "\n".join(str(r.get("content", "")) for r in results)}
        else:
            last = {"role": last.get("role"), "content": " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))}
    said = str(last.get("content", ""))
    # roles Atlas gives an AI besides chatting
    if "plan missions" in system:
        fact = re.search(r"Objective: (.+)", said).group(1)
        return _text(json.dumps({"steps": [{"title": f"Save: {fact}", "check": "it is in memory"}]}))
    if "verify missions" in system:
        ok = "(failed)" not in said and "memory_save" in said
        return _text(json.dumps({"complete": ok, "verdict": "The fact was saved by memory_save." if ok else "Not saved.",
                                 "missing": [] if ok else ["the fact"]}))
    if "in a debate" in system:
        return _text("Revised answer: 42, after reading the others.")
    if "lead a council" in system:
        return _text("The answer is 42. Council: all members agreed.")
    if "careful reviewer" in system:
        return _text("OK")
    if "Continue the user's draft" in system:
        return _text("The market was loud and bright, and the rain made everything smell of earth.")
    if "honest, experienced editor" in system:
        return _text("## What works\n- The opening line.\n## What does not work yet\n- Too short.\n## Next draft\n- Say more.")
    if "carrying out one step" in first:  # a mission step
        if last.get("role") == "tool":
            return _text("Done. RESULT: " + re.sub(r"<[^>]+>", "", said).strip())
        fact = re.search(r"Save: (.+)", first).group(1).strip()
        return _call("memory_save", {"fact": fact})
    if last.get("role") == "tool":
        if "did not allow" in said:
            return _text("Understood, I did not run it because you did not allow it.")
        m = re.search(r"echo: (\S+)", said)
        return _text(f"The tool said: echo {m.group(1)}" if m else "The tool answered: " + re.sub(r"<[^>]+>", "", said).strip())
    plan = None
    if m := re.match(r"remember (.+)", said):
        plan = ("memory_save", {"fact": m.group(1)})
    elif m := re.match(r"remind me (\S+) (in .+)", said):
        plan = ("reminder_add", {"text": m.group(1), "when": m.group(2)})
    elif m := re.match(r"save file (\S+) (.+)", said):
        plan = ("files_write", {"path": m.group(1), "content": m.group(2)})
    elif m := re.match(r"read file (\S+)", said):
        plan = ("files_read", {"path": m.group(1)})
    elif m := re.match(r"watch file (\S+)", said):
        plan = ("watch_add", {"target": m.group(1), "every_minutes": 5})
    elif m := re.match(r"define (\S+)", said):
        plan = ("word_define", {"word": m.group(1)})  # a lookup that only reads public information
    elif m := re.match(r"calc (.+)", said):
        plan = ("calculate", {"expression": m.group(1)})
    elif m := re.match(r"use echo (\S+)", said):
        plan = ("mcp_call", {"server": "local", "tool": "echo", "arguments": {"text": m.group(1)}})
    if plan:
        return _call(*plan)
    if "Answer the question" in said or "council" in said.lower():
        return _text("42")
    style = "ultra" if "Talk style: ultra terse" in system else "normal"
    name = re.search(r"You are (.+?), a capable personal assistant", system).group(1)
    return _text(f"Hello, I am {name} ({style}). You said: {said}")


if __name__ == "__main__":
    import os

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from test_mcp import FAKE_SERVER  # the stand-in MCP server the unit tests use

    data = Path(os.environ["ATLAS_DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    (data / "mcp_fake_server.py").write_text(FAKE_SERVER, encoding="utf-8")
    llm.complete = stand_in
    launcher.serve(int(sys.argv[1]), show=False)
