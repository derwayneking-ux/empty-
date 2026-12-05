"""Start Atlas for the end-to-end robot, with a scripted stand-in AI (the real one is tested separately).

    python tests/e2e/serve.py PORT

The stand-in AI is set up only here, in the test harness: nothing in the shipped app can switch it on.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from atlas import launcher, llm  # noqa: E402


async def stand_in(provider, key, model, system, history, tools, timeout=300.0):
    last = history[-1]
    if last.get("role") == "tool":
        out = last["content"]
        if "did not allow" in out:
            text = "Understood, I did not run it because you did not allow it."
        else:
            m = re.search(r"echo: (\S+)", out)
            text = f"The tool said: echo {m.group(1)}" if m else "The tool answered: " + re.sub(r"<[^>]+>", "", out).strip()
        return llm.Reply(text, [], {"role": "assistant", "content": text})
    said = str(last.get("content", ""))
    plan = None
    if m := re.match(r"remember (.+)", said):
        plan = ("memory_save", {"fact": m.group(1)})
    elif m := re.match(r"save file (\S+) (.+)", said):
        plan = ("files_write", {"path": m.group(1), "content": m.group(2)})
    elif m := re.match(r"read file (\S+)", said):
        plan = ("files_read", {"path": m.group(1)})
    elif m := re.match(r"calc (.+)", said):
        plan = ("calculate", {"expression": m.group(1)})
    if plan:
        call = llm.ToolCall("call-1", plan[0], plan[1])
        return llm.Reply("", [call], {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call-1", "type": "function", "function": {"name": plan[0], "arguments": json.dumps(plan[1])}}]})
    m = re.match(r"use echo (\S+)", said)
    if m:
        args = {"server": "local", "tool": "echo", "arguments": {"text": m.group(1)}}
        call = llm.ToolCall("call-1", "mcp_call", args)
        return llm.Reply("", [call], {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call-1", "type": "function", "function": {"name": "mcp_call", "arguments": json.dumps(args)}}]})
    style = "ultra" if "Talk style: ultra terse" in system else "normal"
    name = re.search(r"You are (.+?), a capable personal assistant", system).group(1)
    text = f"Hello, I am {name} ({style}). You said: {said}"
    return llm.Reply(text, [], {"role": "assistant", "content": text})


if __name__ == "__main__":
    import os

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from test_mcp import FAKE_SERVER  # the stand-in MCP server the unit tests use

    data = Path(os.environ["ATLAS_DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    (data / "mcp_fake_server.py").write_text(FAKE_SERVER, encoding="utf-8")
    llm.complete = stand_in
    launcher.serve(int(sys.argv[1]), show=False)
