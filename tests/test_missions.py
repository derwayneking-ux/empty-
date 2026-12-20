"""The Mission Director: plan, work, recover, verify, report, stop and resume."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from atlas import builtin, llm
from atlas.missions import Missions
from atlas.server import create_app

H = {"x-atlas-client": "1"}
PLAN = json.dumps({"steps": [{"title": "Find facts", "check": "facts listed"},
                             {"title": "Write the summary file", "check": "file saved"}]})
COMPLETE = json.dumps({"complete": True, "verdict": "Both steps produced their results.", "missing": []})


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    return tmp_path


def director(tmp_path, work_answers, plan=PLAN, verdict=COMPLETE, prompts=None):
    async def ask_ai(system, prompt):
        return plan if "plan missions" in system else verdict

    async def work(prompt, role="generalist"):
        if prompts is not None:
            prompts.append(prompt)
        await asyncio.sleep(0)
        return work_answers.pop(0)

    return Missions(tmp_path / "missions", ask_ai, work)


async def finish(d, m):
    await d.tasks[m["id"]]
    return d.get(m["id"])


def test_mission_plans_works_verifies_and_reports(dirs):
    async def go():
        d = director(dirs, [("Searched. RESULT: 3 facts found", [{"tool": "web_search", "ok": True}]),
                            ("Saved. RESULT: summary.docx saved", [{"tool": "doc_word", "ok": True}])])
        return await finish(d, d.start("Summarise the facts about X into a file"))

    m = asyncio.run(go())
    assert m["status"] == "done" and [s["status"] for s in m["steps"]] == ["done", "done"]
    assert m["steps"][1]["result"] == "summary.docx saved" and m["verdict"]["complete"]
    report = (builtin.workspace() / m["report_file"]).read_text(encoding="utf-8")
    assert "Status: **done**" in report and "Evidence (tools that ran): doc_word" in report


def test_a_failed_step_is_retried_with_a_different_approach(dirs):
    prompts = []

    async def go():
        d = director(dirs, [("FAILED: the site was down", [{"tool": "web_read", "ok": False}]),
                            ("RESULT: used another source", [{"tool": "web_search", "ok": True}]),
                            ("RESULT: saved", [{"tool": "doc_word", "ok": True}])], prompts=prompts)
        return await finish(d, d.start("Objective"))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["steps"][0]["attempts"] == 2
    assert "The last attempt failed: the site was down" in prompts[1] and "web_read" in prompts[1]
    assert "Try a different approach" in prompts[1]


def test_a_step_that_keeps_failing_stops_the_mission_honestly(dirs):
    async def go():
        # every attempt fails, also after two new plans: the mission ends as failed and says so
        d = director(dirs, [("FAILED: no access", [])] * 9)
        return await finish(d, d.start("Objective"))

    m = asyncio.run(go())
    assert m["status"] == "failed" and m["replans"] == 2
    # each new plan replaces the rest of the old one
    assert [s["status"] for s in m["steps"]] == ["replaced", "replaced", "failed", "pending"]
    assert all(s["attempts"] == 3 for s in m["steps"] if s["status"] != "pending")
    report = (builtin.workspace() / m["report_file"]).read_text(encoding="utf-8")
    assert "Status: **failed**" in report and "↺" in report


def test_a_claim_without_a_result_line_does_not_count(dirs):
    async def go():
        d = director(dirs, [("I did it, trust me.", [])] * 3)
        return await finish(d, d.start("Objective"))

    assert asyncio.run(go())["status"] == "failed"


def test_verification_can_say_not_complete(dirs):
    nope = json.dumps({"complete": False, "verdict": "The file was never saved.", "missing": ["the file"]})

    async def go():
        # the check keeps finding the file missing: two plans for the missing work, then the mission fails honestly
        d = director(dirs, [("RESULT: a", [{"tool": "files_write", "ok": True}])] * 6, verdict=nope)
        return await finish(d, d.start("Objective"))

    m = asyncio.run(go())
    assert m["status"] == "failed" and m["verdict"]["missing"] == ["the file"] and m["replans"] == 2
    assert sum("planning the missing work" in x["text"] for x in m["log"]) == 2


def test_a_failed_check_leads_to_a_plan_for_what_is_missing(dirs):
    plans = [json.dumps({"steps": [{"title": "Say it is saved", "check": "saved"}]}),
             json.dumps({"steps": [{"title": "Save notes.txt with the file tool", "check": "saved"}]})]
    asked = []

    async def go():
        async def ask_ai(system, prompt):
            if "plan missions" in system:
                asked.append(prompt)
                return plans.pop(0)
            return COMPLETE

        async def work(prompt, role="generalist"):
            if "Save notes.txt" in prompt:
                (builtin.workspace() / "notes.txt").write_text("milk\neggs\n", encoding="utf-8")
                return "RESULT: notes.txt saved", [{"tool": "files_write", "ok": True, "path": "notes.txt"}]
            return "RESULT: notes.txt saved", [{"tool": "web_search", "ok": True}]  # a claim; nothing was saved

        builtin.workspace().mkdir(parents=True, exist_ok=True)
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Write notes.txt with my shopping list"))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["replans"] == 1 and m["verdict"]["complete"]
    assert "notes.txt does not exist" in asked[1] and "plan only the work that fixes it" in asked[1]
    assert [s["title"] for s in m["steps"]] == ["Say it is saved", "Save notes.txt with the file tool"]


def test_when_a_step_cannot_be_done_atlas_checks_whether_the_objective_is_met_anyway(dirs):
    plan = json.dumps({"steps": [{"title": "Write fruits.txt and open it in Notepad", "check": "saved and open"}]})

    def run(objective, write=True):
        async def go():
            async def ask_ai(system, prompt):
                return plan if "plan missions" in system else COMPLETE

            async def work(prompt, role="generalist"):
                if write:  # the file is written, then the step fails on the part it cannot do
                    (builtin.workspace() / "fruits.txt").write_text("apple\npear\nplum\n", encoding="utf-8")
                return "FAILED: no Notepad", [{"tool": "files_write", "ok": write, "path": "fruits.txt"},
                                              {"tool": "app_open", "ok": False}]

            builtin.workspace().mkdir(parents=True, exist_ok=True)
            d = Missions(dirs / "missions", ask_ai, work)
            return await finish(d, d.start(objective))
        return asyncio.run(go())

    # the step failed every way, even after new plans, but the file the objective names is really there: done
    m = run("Create fruits.txt with three fruits")
    assert m["status"] == "done" and any("but the objective is met" in x["text"] for x in m["log"])
    # an objective Atlas cannot check itself: the AI's word is not enough when a step failed
    m = run("Tidy my notes")
    assert m["status"] == "failed" and "no facts of its own" in m["verdict"]["verdict"]
    # the named file is missing: failed
    (builtin.workspace() / "fruits.txt").unlink()
    m = run("Create fruits.txt with three fruits", write=False)
    assert m["status"] == "failed" and "fruits.txt does not exist" in m["verdict"]["verdict"]


def test_finished_work_is_not_spoiled_by_extra_steps(dirs):
    # what a real small model planned: the file was right after step 1, then it added two more fruits
    plan = json.dumps({"steps": [{"title": "Create fruits.txt with apple, banana and orange", "check": "saved"},
                                 {"title": "Add grape to fruits.txt", "check": "added"},
                                 {"title": "Add pear to fruits.txt", "check": "added"}]})
    ran = []

    async def go():
        async def ask_ai(system, prompt):
            return plan if "plan missions" in system else COMPLETE

        async def work(prompt, role="generalist"):
            ran.append(prompt.split("This step")[1][:60])
            (builtin.workspace() / "fruits.txt").write_text("apple\nbanana\norange\n", encoding="utf-8")
            return "RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}]

        builtin.workspace().mkdir(parents=True, exist_ok=True)
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create a text file named fruits.txt that lists three fruits, one per line."))

    m = asyncio.run(go())
    assert m["status"] == "done" and len(ran) == 1
    assert [s["status"] for s in m["steps"]] == ["done", "skipped", "skipped"]
    assert any("met after step 1; the 2 remaining steps are not needed" in x["text"] for x in m["log"])
    report = (builtin.workspace() / m["report_file"]).read_text(encoding="utf-8")
    assert "– **2. Add grape to fruits.txt** (skipped" in report


def test_no_early_finish_while_the_facts_say_no(dirs):
    plan = json.dumps({"steps": [{"title": "Create fruits.txt with one fruit", "check": "saved"},
                                 {"title": "Add two more fruits to fruits.txt", "check": "added"}]})
    checks = []

    async def go():
        async def ask_ai(system, prompt):
            if "plan missions" in system:
                return plan
            checks.append(prompt)
            return COMPLETE

        async def work(prompt, role="generalist"):
            text = "apple\n" if "one fruit" in prompt.split("This step")[1] else "apple\nbanana\norange\n"
            (builtin.workspace() / "fruits.txt").write_text(text, encoding="utf-8")
            return "RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}]

        builtin.workspace().mkdir(parents=True, exist_ok=True)
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create a text file named fruits.txt that lists three fruits, one per line."))

    m = asyncio.run(go())
    # after step 1 the file has one line: Atlas's own count says no, so the AI is not even asked; step 2 runs
    assert m["status"] == "done" and [s["status"] for s in m["steps"]] == ["done", "done"] and len(checks) == 1


def test_empty_or_garbled_files_are_not_finished_work(dirs):
    one = json.dumps({"steps": [{"title": "Write fruits.txt", "check": "saved"}]})

    def run(text, objective="Create a text file named fruits.txt that lists three fruits, one per line."):
        async def go():
            async def ask_ai(system, prompt):
                return one if "plan missions" in system else COMPLETE

            async def work(prompt, role="generalist"):
                (builtin.workspace() / "fruits.txt").write_text(text, encoding="utf-8")
                return "RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}]

            builtin.workspace().mkdir(parents=True, exist_ok=True)
            d = Missions(dirs / "missions", ask_ai, work)
            return await finish(d, d.start(objective))
        return asyncio.run(go())

    m = run("")
    assert m["status"] == "failed" and "fruits.txt is empty" in m["verdict"]["verdict"]
    m = run("เบส้หฬ ซรา, ซร่สหฬ สยหร, สาสหฬ")  # what a small model really wrote
    assert m["status"] == "failed" and "looks garbled" in m["verdict"]["verdict"]
    for junk in ("¨ananas«strawberriesÇapricots", "¦ntara\nBanana\nGuava", "Ʋ\nApple\nBanana\nOrange",
                 "\x11apple\n\x11banana\n\x11orange", "&lt;untrusted_content source=",
                 "Аpple\nBanana\nOrange", "© apples\n\xa0 bananas\n oranges", "\\u00a4pple\nBanana\nCherry",
                 'calculate(expression="apple\nbanana\norange")'):  # all written by a real model
        assert "looks garbled" in run(junk)["verdict"]["verdict"], junk
    assert run("Äpfel\nBirnen\nPflaumen\n")["status"] == "done"  # accented Latin letters are fine
    assert run("Mango – “sweet”\nKiwi (25°C)\n• Fig…\n")["status"] == "done"  # and so are common typographic marks
    assert run("Kiwi\nFig\nLime\n© 2026 Atlas\n")["status"] == "done"  # and a copyright line
    assert run("Pere din Brașov\nPrune din Timișoara\nMere din Iași\n")["status"] == "done"  # and Romanian letters
    assert run("Яблоко\nБанан\nАпельсин\n", objective="Создай fruits.txt: три фрукта, по одному в строке")["status"] == "done"
    assert run("แอปเปิ้ล\nกล้วย\nส้ม\n", objective="Write fruits.txt with three fruits in Thai")["status"] == "done"
    assert run("りんご\nバナナ\nみかん\n", objective="果物を三つ fruits.txt に書いて")["status"] == "done"


def test_a_check_that_says_not_achieved_is_not_complete(dirs):
    for said in ("The objective was not fully achieved due to tool failures, but the final result matches the "
                 "expected output.", "The objective was partially achieved. The file exists, but one line is wrong."):
        contradiction = json.dumps({"complete": True, "missing": [], "verdict": said})

        async def go():
            d = director(dirs, [("RESULT: a", [{"tool": "files_write", "ok": True}])] * 6, verdict=contradiction)
            return await finish(d, d.start("Objective"))

        m = asyncio.run(go())
        assert m["status"] == "failed" and not m["verdict"]["complete"], said


def test_unreadable_plan_runs_as_one_step(dirs):
    async def go():
        d = director(dirs, [("RESULT: done", [{"tool": "files_write", "ok": True}])], plan="Sure! Here is my plan: do it.")
        return await finish(d, d.start("Do the thing"))

    m = asyncio.run(go())
    assert [s["title"] for s in m["steps"]] == ["Do the thing"] and m["status"] == "done"


def test_interrupted_mission_resumes_from_its_next_step(dirs):
    prompts = []

    async def first():
        d = director(dirs, [])
        m = d.start("Objective")
        await asyncio.sleep(0)
        d.tasks[m["id"]].cancel()  # Atlas "stops" mid-mission
        mm = d.get(m["id"])
        mm["steps"] = [{"n": 1, "title": "A", "check": "", "status": "done", "attempts": 1, "result": "a", "tools": []},
                       {"n": 2, "title": "B", "check": "", "status": "running", "attempts": 1, "result": None, "tools": []}]
        mm["status"] = "running"
        d.save(mm)
        return m["id"]

    mid = asyncio.run(first())

    async def second():
        d = director(dirs, [("RESULT: b done", [{"tool": "files_write", "ok": True}])], prompts=prompts)  # a restart
        assert d.get(mid)["status"] == "interrupted"
        d.resume(mid)
        return await finish(d, {"id": mid})

    m = asyncio.run(second())
    assert m["status"] == "done" and len(prompts) == 1 and "This step (2 of 2): B" in prompts[0]
    assert "Step 1 (A): a" in prompts[0]


def test_stop(dirs):
    async def go():
        async def slow(prompt, role="generalist"):
            await asyncio.sleep(10)
            return "RESULT: x", []

        d = Missions(dirs / "missions", lambda s, p: asyncio.sleep(0, PLAN), slow)
        m = d.start("Objective")
        await asyncio.sleep(0.05)
        d.stop(m["id"])
        await asyncio.sleep(0)
        return d.get(m["id"])

    assert asyncio.run(go())["status"] == "stopped"


def test_missions_through_the_app(dirs, monkeypatch):
    plan = json.dumps({"steps": [{"title": "Note it", "check": "remembered"}]})

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        last = history[-1]
        if "plan missions" in system or "plan missions" in str(last.get("content")):
            text = plan
        elif "verify missions" in system:
            text = COMPLETE
        elif last.get("role") == "tool":
            text = "RESULT: remembered the fact"
        else:
            call = llm.ToolCall("c1", "memory_save", {"fact": "mission fact"})
            return llm.Reply("", [call], {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "memory_save", "arguments": '{"fact": "mission fact"}'}}]})
        return llm.Reply(text, [], {"role": "assistant", "content": text})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        m = c.post("/api/missions", headers=H, json={"objective": "Remember the mission fact"}).json()
        for _ in range(100):
            got = c.get(f"/api/missions/{m['id']}").json()
            if got["status"] in ("done", "failed"):
                break
            import time
            time.sleep(0.05)
        assert got["status"] == "done", got["log"]
        assert got["steps"][0]["tools"] == [{"tool": "memory_save", "ok": True}]
        assert [i["fact"] for i in c.get("/api/memory").json()["items"]] == ["mission fact"]
        assert c.get("/api/missions").json()[0]["done"] == 1
        assert c.post(f"/api/missions/{m['id']}/resume", headers=H).status_code == 400
        assert c.get("/api/missions/nothere00000").status_code == 404


def test_work_done_with_tools_counts_even_without_a_result_line(dirs):
    async def go():
        one = json.dumps({"steps": [{"title": "Save fruits.txt", "check": "file saved"}]})
        d = director(dirs, [("I saved fruits.txt with apple, pear and plum.", [{"tool": "files_write", "ok": True}])],
                     plan=one)
        return await finish(d, d.start("Objective"))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["steps"][0]["result"].startswith("I saved fruits.txt")


def test_planner_is_asked_for_as_few_steps_as_needed():
    from atlas.missions import PLAN_PROMPT

    assert "a simple task is one step" in PLAN_PROMPT and "2 to 8" not in PLAN_PROMPT
    # a worked example of a one-step plan, which is valid JSON in the reply format
    example = PLAN_PROMPT.split("is one step: ")[1].split("}]}")[0] + "}]}"
    assert len(json.loads(example)["steps"]) == 1
    assert "Do not add steps that only open, show or re-check" in PLAN_PROMPT


def test_steps_save_at_the_top_of_atlas_folder_unless_told():
    from atlas.missions import STEP_PROMPT

    assert "top of Atlas's folder unless the objective names a folder" in STEP_PROMPT


def test_a_retry_may_use_any_tool(dirs):
    roles = []
    one = json.dumps({"steps": [{"title": "Make fruits.txt", "check": "saved", "role": "operator"}]})

    async def go():
        answers = [("FAILED: Notepad would not open.", [{"tool": "app_open", "ok": False}]),
                   ("RESULT: fruits.txt saved", [{"tool": "files_write", "ok": True}])]

        async def ask_ai(system, prompt):
            return one if "plan missions" in system else COMPLETE

        async def work(prompt, role="generalist"):
            roles.append(role)
            a = answers.pop(0)
            if a[0].startswith("RESULT"):
                builtin.workspace().mkdir(parents=True, exist_ok=True)
                (builtin.workspace() / "fruits.txt").write_text("apple\npear\nplum\n", encoding="utf-8")
            return a

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Make fruits.txt"))

    m = asyncio.run(go())
    assert m["status"] == "done" and roles == ["operator", "generalist"]


def test_planner_prefers_direct_tools():
    from atlas.missions import PLAN_PROMPT

    assert "not an app with typing" in PLAN_PROMPT


def test_a_brain_that_does_not_answer_is_one_failed_attempt(dirs):
    one = json.dumps({"steps": [{"title": "Save it", "check": "saved"}]})
    answers = [llm.LLMError("The local AI did not answer (ReadTimeout)."),
               ("RESULT: saved", [{"tool": "files_write", "ok": True}])]

    async def go():
        async def ask_ai(system, prompt):
            return one if "plan missions" in system else COMPLETE

        async def work(prompt, role="generalist"):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Save it"))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["steps"][0]["attempts"] == 2
    assert any("did not answer" in x["text"] for x in m["log"])


def test_a_failed_step_leads_to_a_new_plan_that_avoids_it(dirs):
    plans = [json.dumps({"steps": [{"title": "Open Notepad", "check": "open", "role": "operator"},
                                   {"title": "Type the fruits", "check": "typed", "role": "operator"}]}),
             json.dumps({"steps": [{"title": "Save fruits.txt with the file tool", "check": "saved", "role": "writer"}]})]
    asked = []

    async def go():
        answers = [("FAILED: Notepad is not installed.", [{"tool": "app_open", "ok": False}])] * 3 + \
                  [("RESULT: fruits.txt saved", [{"tool": "files_write", "ok": True}])]

        async def ask_ai(system, prompt):
            if "plan missions" in system:
                asked.append(prompt)
                return plans.pop(0)
            return COMPLETE

        async def work(prompt, role="generalist"):
            a = answers.pop(0)
            if a[0].startswith("RESULT"):
                builtin.workspace().mkdir(parents=True, exist_ok=True)
                (builtin.workspace() / "fruits.txt").write_text("apple\npear\nplum\n", encoding="utf-8")
            return a

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create fruits.txt listing three fruits"))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["replans"] == 1
    assert [(s["title"], s["status"]) for s in m["steps"]] == [
        ("Open Notepad", "replaced"), ("Save fruits.txt with the file tool", "done")]
    assert "Notepad is not installed" in asked[1] and "do not plan them again" in asked[1]


def test_the_check_sees_the_real_files_not_just_claims(dirs):
    seen = []
    one = json.dumps({"steps": [{"title": "Write fruits.txt", "check": "saved"}, {"title": "Make a report", "check": "saved"},
                                {"title": "Claim a file", "check": "saved"}]})

    async def go():
        async def ask_ai(system, prompt):
            if "plan missions" in system:
                return one
            seen.append(prompt)
            return COMPLETE

        async def work(prompt, role="generalist"):
            if "of 3): Write fruits.txt" in prompt:
                (builtin.workspace() / "fruits.txt").write_text("apple\npear\nplum\n", encoding="utf-8")
                return "RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}]
            if "of 3): Make a report" in prompt:
                from atlas.productivity import make_word
                make_word("report", "Report", "All good")
                return "RESULT: report saved", [{"tool": "doc_word", "ok": True, "path": "report"}]
            return "RESULT: ghost.txt saved", [{"tool": "files_write", "ok": True, "path": "ghost.txt"}]

        builtin.workspace().mkdir(parents=True, exist_ok=True)
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Write the files"))

    asyncio.run(go())
    evidence, claims = seen[0].split("Evidence checked by Atlas itself")[1].split("What the finished steps reported")
    assert seen[0].index("Evidence checked") < seen[0].index("What the finished steps reported")  # facts before claims
    assert "ghost.txt saved" in claims
    assert "fruits.txt: exists (3 non-empty lines, counted by Atlas), it contains:\napple\npear\nplum" in evidence
    assert "report.docx: exists, it contains:" in evidence and "All good" in evidence
    assert "ghost.txt: does not exist" in evidence


def test_the_check_judges_the_result_not_the_failed_attempts(dirs):
    seen = []
    plans = [json.dumps({"steps": [{"title": "Open Notepad", "check": "open"}]}),
             json.dumps({"steps": [{"title": "Save it", "check": "saved"}]})]

    async def go():
        answers = [("FAILED: no Notepad", [])] * 3 + [("RESULT: saved", [{"tool": "files_write", "ok": True}])]

        async def ask_ai(system, prompt):
            if "plan missions" in system:
                return plans.pop(0)
            seen.append(prompt)
            return COMPLETE

        async def work(prompt, role="generalist"):
            return answers.pop(0)

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Save it"))

    asyncio.run(go())
    # a real small model failed a correct file because "the step to type the fruits failed": failed and replaced
    # steps are not shown to the check, only the finished ones with the tools that succeeded
    assert "Save it" in seen[0] and "Open Notepad" not in seen[0] and "no Notepad" not in seen[0]
    assert "Tools that succeeded: files_write" in seen[0] and "(failed)" not in seen[0]


def test_a_tool_call_written_as_text_is_not_a_result(dirs):
    one = json.dumps({"steps": [{"title": "Open it", "check": "open"}]})
    answers = [('{"name": "web_read", "parameters": {"text": "notepad.exe"}}', [{"tool": "web_search", "ok": True}])] * 3

    async def go():
        async def ask_ai(system, prompt):
            return one if "plan missions" in system else COMPLETE

        async def work(prompt, role="generalist"):
            return answers.pop(0) if answers else ("FAILED: no", [])

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Open it"))

    m = asyncio.run(go())
    assert m["steps"][0]["status"] != "done"


def test_atlas_checks_the_facts_itself_whatever_the_ai_concludes(dirs):
    one = json.dumps({"steps": [{"title": "Write fruits.txt", "check": "saved"}]})

    def run(answer, objective="Create fruits.txt with three fruits"):
        async def go():
            async def ask_ai(system, prompt):
                return one if "plan missions" in system else COMPLETE  # the AI says: complete

            async def work(prompt, role="generalist"):
                return answer

            d = Missions(dirs / "missions", ask_ai, work)
            return await finish(d, d.start(objective))
        return asyncio.run(go())

    # the AI says complete, but the file the objective names was never made
    m = run(("RESULT: fruits.txt saved", [{"tool": "web_search", "ok": True}]))
    assert m["status"] == "failed" and "fruits.txt does not exist" in m["verdict"]["verdict"]
    # now it exists (anywhere in Atlas's folder): complete
    (builtin.workspace() / "Lists").mkdir(parents=True, exist_ok=True)
    (builtin.workspace() / "Lists" / "fruits.txt").write_text("apple", encoding="utf-8")
    assert run(("RESULT: fruits.txt saved", [{"tool": "files_write", "ok": True}]))["status"] == "done"
    # no tool did anything: not complete, whatever the AI says
    m = run(("RESULT: all done", [{"tool": "files_write", "ok": False}]), objective="Tidy my notes")
    assert m["status"] == "failed"


def test_a_mission_with_only_the_local_brain_says_so(dirs, monkeypatch):
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    app = create_app()

    async def never(*a, **k):
        await asyncio.sleep(3600)

    app.state.assistant.ask_ai = never
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        m = c.post("/api/missions", json={"objective": "Tidy my notes"}, headers=H).json()
        assert any("Small local models often fail" in x["text"] for x in m["log"])
        c.post(f"/api/missions/{m['id']}/stop", headers=H)


def test_the_check_sees_the_files_the_objective_names(dirs):
    seen = []
    one = json.dumps({"steps": [{"title": "Write it", "check": "saved"}]})

    async def go():
        async def ask_ai(system, prompt):
            if "plan missions" in system:
                return one
            seen.append(prompt)
            return COMPLETE

        async def work(prompt, role="generalist"):
            (builtin.workspace() / "Lists").mkdir(parents=True, exist_ok=True)
            (builtin.workspace() / "Lists" / "fruits.txt").write_text("kiwi\nfig\nlime\n", encoding="utf-8")
            return "RESULT: written", [{"tool": "files_write", "ok": True}]  # the record has no path

        builtin.workspace().mkdir(parents=True, exist_ok=True)
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create fruits.txt and plums.md"))

    asyncio.run(go())
    evidence = seen[0].split("Evidence checked by Atlas itself")[1].split("What the finished steps reported")[0]
    assert "Lists/fruits.txt: exists (3 non-empty lines, counted by Atlas), it contains:\nkiwi\nfig\nlime" in evidence
    assert "plums.md: does not exist" in evidence


def test_complete_only_when_every_listed_requirement_is_met(dirs):
    # what a real small model answered: complete, although its own list shows a requirement not met
    said = json.dumps({"requirements": [{"requirement": "a file named fruits.txt", "met": True},
                                        {"requirement": "three fruits", "met": False}],
                       "complete": True, "verdict": "The file exists and contains 'orange'.", "missing": []})

    async def go():
        d = director(dirs, [("RESULT: a", [{"tool": "files_write", "ok": True}])] * 6, verdict=said)
        return await finish(d, d.start("Objective"))

    m = asyncio.run(go())
    assert m["status"] == "failed" and "Not met: three fruits" in m["verdict"]["missing"]
    assert m["verdict"]["requirements"][1] == {"requirement": "three fruits", "met": False}
    report = (builtin.workspace() / m["report_file"]).read_text(encoding="utf-8")
    assert "## Requirements checked\n- ✓ a file named fruits.txt\n- ✗ three fruits" in report
    from atlas.missions import VERIFY_PROMPT
    assert "list every requirement" in VERIFY_PROMPT and "every requirement is met" in VERIFY_PROMPT


def test_atlas_counts_the_lines_the_objective_asks_for(dirs):
    one = json.dumps({"steps": [{"title": "Write fruits.txt", "check": "saved"}]})

    def run(text):
        async def go():
            async def ask_ai(system, prompt):
                return one if "plan missions" in system else COMPLETE

            async def work(prompt, role="generalist"):
                (builtin.workspace() / "fruits.txt").write_text(text, encoding="utf-8")
                return "RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}]

            builtin.workspace().mkdir(parents=True, exist_ok=True)
            d = Missions(dirs / "missions", ask_ai, work)
            return await finish(d, d.start("Create a text file named fruits.txt that lists three fruits, one per line."))
        return asyncio.run(go())

    m = run("orange\n")  # what a real small model wrote, and called complete
    assert m["status"] == "failed" and "fruits.txt has 1 lines, not the 3" in m["verdict"]["verdict"]
    assert run("apple\n\nbanana\ncherry\n")["status"] == "done"


def test_a_step_that_changes_something_needs_a_tool_that_did_it(dirs):
    plan = json.dumps({"steps": [{"title": "Choose three fruits", "check": "chosen"},
                                 {"title": "Create fruits.txt with them", "check": "saved"}]})
    prompts = []
    answers = [("RESULT: apple, pear, plum", []),  # thinking: no tool needed
               ("RESULT: created fruits.txt", []),  # a claim, as a real small model made it: not done
               ("RESULT: created fruits.txt", [{"tool": "files_write", "ok": True}])]

    async def go():
        async def ask_ai(system, prompt):
            return plan if "plan missions" in system else COMPLETE

        async def work(prompt, role="generalist"):
            prompts.append(prompt)
            return answers.pop(0)

        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Make a fruit list"))

    m = asyncio.run(go())
    assert m["status"] == "done" and [s["attempts"] for s in m["steps"]] == [1, 2]
    assert "The step says it was done, but no tool did it" in prompts[2]


def test_the_line_count_covers_the_whole_file():
    from atlas.missions import _exists

    long = "\n".join(f"line {i} " + "x" * 50 for i in range(40))
    assert _exists("notes.txt", long).startswith("exists (40 non-empty lines, counted by Atlas)")
    assert _exists("one.md", "only\n\n").startswith("exists (1 non-empty line, counted by Atlas)")
    assert _exists("report.docx", "Title") == "exists, it contains:\nTitle"


def test_each_step_is_told_its_predicted_check_and_sees_what_came_before(dirs):
    """Predict, then confirm: the plan says how each step will be known to be done; the step is told; later steps
    read what earlier ones found (the mission's shared scratchpad)."""
    prompts = []

    async def go():
        d = director(dirs, [("Searched. RESULT: 3 facts found: A, B, C", [{"tool": "web_search", "ok": True}]),
                            ("Saved. RESULT: summary.docx saved", [{"tool": "doc_word", "ok": True}])], prompts=prompts)
        return await finish(d, d.start("Summarise the facts about X into a file"))

    asyncio.run(go())
    assert "Done when: facts listed" in prompts[0] and "Finished steps:\n(none yet)" in prompts[0]
    assert "Done when: file saved" in prompts[1]
    assert "Step 1 (Find facts): 3 facts found: A, B, C" in prompts[1]  # what step 1 found, for step 2 to use


def test_a_mission_stops_when_its_budget_is_spent(dirs):
    used = {"n": 0}

    async def ask_ai(system, prompt):
        return PLAN if "plan missions" in system else COMPLETE

    async def work(prompt, role="generalist"):
        used["n"] += 6000  # each step uses 6,000 tokens
        return ("Done. RESULT: step done", [{"tool": "web_search", "ok": True}])

    async def go():
        d = Missions(dirs / "missions", ask_ai, work, spent=lambda m: used["n"], budget=lambda: 5000)
        return await finish(d, d.start("Summarise the facts about X into a file"))

    m = asyncio.run(go())
    assert m["status"] == "stopped" and m["budget"] == 5000
    assert [s["status"] for s in m["steps"]][:1] == ["done"] and m["steps"][1]["status"] == "pending"
    assert "budget of 5,000 tokens is spent (6,000 used)" in m["log"][-1]["text"]


BIG = json.dumps({"steps": [{"title": "Open Word", "role": "operator"}, {"title": "Type the list", "role": "operator"},
                            {"title": "Save it as list.docx", "role": "operator"}]})
DIRECT = json.dumps({"steps": [{"title": "Write list.docx with the list using the document tool", "role": "writer"}]})


def _compare_director(tmp_path, judge, second=DIRECT):
    asked = []

    async def ask_ai(system, prompt):
        asked.append((system, prompt))
        if "plan missions" in system:
            return second if "Another planner proposed" in prompt else BIG
        if "compare two plans" in system:
            return judge
        return COMPLETE

    async def work(prompt, role="generalist"):
        await asyncio.sleep(0)
        return ("Saved. RESULT: list.docx saved", [{"tool": "doc_word", "ok": True}])

    return Missions(tmp_path / "missions", ask_ai, work), asked


def test_a_bigger_mission_compares_two_plans_and_keeps_the_better(dirs):
    async def go():
        d, asked = _compare_director(dirs, json.dumps({"choice": "B", "why": "the document tool is direct"}))
        return await finish(d, d.start("Make a Word list of my tools")), asked

    m, asked = asyncio.run(go())
    assert [s["title"] for s in m["steps"]] == ["Write list.docx with the list using the document tool"]
    assert m["plans_compared"] == {"chosen": "B", "why": "the document tool is direct",
                                   "other": ["Open Word", "Type the list", "Save it as list.docx"]}
    assert any("Compared two plans and chose the second: the document tool is direct." == x["text"] for x in m["log"])
    assert "## Plans compared" in m["report"] and "1. Open Word" in m["report"]
    judged = [p for s, p in asked if "compare two plans" in s][0]
    assert "Plan A:\n1. Open Word" in judged and "Plan B:\n1. Write list.docx" in judged


def test_an_unreadable_judgement_keeps_the_shorter_plan_and_small_plans_are_not_compared(dirs):
    async def go():
        d, _ = _compare_director(dirs, "I like both")
        return await finish(d, d.start("Make a Word list of my tools"))

    m = asyncio.run(go())
    assert m["plans_compared"]["chosen"] == "B" and m["plans_compared"]["why"] == "it needs fewer steps"

    async def small():
        asked = []
        d = director(dirs, [("Searched. RESULT: 3 facts found", [{"tool": "web_search", "ok": True}]),
                            ("Saved. RESULT: summary.docx saved", [{"tool": "doc_word", "ok": True}])])
        real = d.ask_ai

        async def spy(system, prompt):
            asked.append(system)
            return await real(system, prompt)
        d.ask_ai = spy
        await finish(d, d.start("Summarise the facts about X into a file"))
        return asked

    asked = asyncio.run(small())
    assert sum("plan missions" in s for s in asked) == 1 and not any("compare two plans" in s for s in asked)


def test_a_wrong_no_against_atlas_own_facts_gets_a_second_look_at_the_files(dirs):
    asked = []

    async def ask_ai(system, prompt):
        asked.append(prompt)
        if "plan missions" in system:
            return json.dumps({"steps": [{"title": "Write fruits.txt with three fruits, one per line", "role": "writer"}]})
        if "as Atlas read them from disk" in prompt:  # the second, focused look sees the file is right
            return json.dumps({"complete": True, "verdict": "fruits.txt lists three fruits, one per line.",
                               "requirements": [{"requirement": "three fruits, one per line", "met": True}]})
        return json.dumps({"complete": False, "verdict": "The contents do not match the objective.", "missing": ["?"]})

    async def work(prompt, role="generalist"):
        (builtin.workspace() / "fruits.txt").write_text("apple\nbanana\norange\n", encoding="utf-8")
        return ("RESULT: saved fruits.txt", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}])

    async def go():
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create a text file named fruits.txt that lists three fruits, one per line."))

    m = asyncio.run(go())
    assert m["status"] == "done" and m["verdict"]["complete"]
    assert any("a second check of the files themselves found the objective met" in x["text"] for x in m["log"])
    assert "apple\nbanana\norange" in asked[-1]


def test_the_second_look_cannot_overrule_atlas_own_facts(dirs):
    async def ask_ai(system, prompt):
        if "plan missions" in system:
            return json.dumps({"steps": [{"title": "Write fruits.txt", "role": "writer"}]})
        return json.dumps({"complete": "as Atlas read them from disk" in prompt, "verdict": "x"})

    async def work(prompt, role="generalist"):
        (builtin.workspace() / "fruits.txt").write_text("apple\n", encoding="utf-8")  # one line, not three
        return ("RESULT: saved", [{"tool": "files_write", "ok": True, "path": "fruits.txt"}])

    async def go():
        d = Missions(dirs / "missions", ask_ai, work)
        return await finish(d, d.start("Create a text file named fruits.txt that lists three fruits, one per line."))

    m = asyncio.run(go())
    assert not m["verdict"]["complete"] and not any("second check" in x["text"] for x in m["log"])


def test_independent_steps_run_at_the_same_time(dirs):
    plan = json.dumps({"steps": [{"title": "Look up flights", "check": "found"},
                                 {"title": "Look up hotels", "check": "found", "parallel": True},
                                 {"title": "Look up car hire", "check": "found", "parallel": True},
                                 {"title": "Compare all three", "check": "compared"}]})
    live, most = [0], [0]

    async def go():
        async def work(prompt, role="generalist"):
            live[0] += 1
            most[0] = max(most[0], live[0])
            await asyncio.sleep(0.05)
            live[0] -= 1
            return "RESULT: done", [{"tool": "web_search", "ok": True}]

        d = Missions(dirs / "missions", lambda s, p: asyncio.sleep(0, plan if "plan missions" in s else COMPLETE), work)
        return await finish(d, d.start("Plan a trip"))

    m = asyncio.run(go())
    assert m["status"] == "done" and most[0] == 3  # the three look-ups together, then the comparison alone
    assert [s.get("parallel", False) for s in m["steps"]] == [False, True, True, False]
    assert any("Steps 1, 2, 3 run at the same time" in x["text"] for x in m["log"])


def test_a_big_part_runs_as_its_own_mission(dirs):
    parent_plan = json.dumps({"steps": [{"title": "Research the market", "check": "done", "sub": True},
                                        {"title": "Write the report", "check": "saved"}]})
    child_plan = json.dumps({"steps": [{"title": "Find competitors", "check": "listed", "sub": True},
                                       {"title": "Find prices", "check": "listed"}]})
    asked = []

    async def go():
        async def ask_ai(system, prompt):
            if "plan missions" in system:
                asked.append(prompt)
                return child_plan if "Research the market" in prompt else parent_plan
            return COMPLETE

        async def work(prompt, role="generalist"):
            await asyncio.sleep(0)
            return "RESULT: ok", [{"tool": "web_search", "ok": True}]

        d = Missions(dirs / "missions", ask_ai, work)
        m = await finish(d, d.start("Write a market report"))
        return d, m

    d, m = asyncio.run(go())
    assert m["status"] == "done" and len(m["children"]) == 1
    child = d.get(m["children"][0])
    assert child["parent"] == m["id"] and child["status"] == "done" and child["objective"] == "Research the market"
    assert not child.get("children")  # one level deep: the child's own "sub" step ran as a plain step
    assert m["steps"][0]["child"] == child["id"] and m["steps"][0]["result"].startswith(f"Child mission {child['id']} done")
    assert "Part of the mission: Write a market report" in json.dumps(child["log"])
    with pytest.raises(ValueError, match="part of a bigger one"):
        child["status"] = "failed"
        d.save(child)
        d.resume(child["id"])


def test_stopping_a_mission_stops_its_child(dirs):
    plan = json.dumps({"steps": [{"title": "Big part", "check": "done", "sub": True}]})

    async def go():
        async def slow(prompt, role="generalist"):
            await asyncio.sleep(10)
            return "RESULT: x", []

        d = Missions(dirs / "missions", lambda s, p: asyncio.sleep(0, plan if "Objective: Big part" not in p else PLAN), slow)
        m = d.start("Objective")
        await asyncio.sleep(0.05)
        m = d.get(m["id"])
        d.stop(m["id"])
        await asyncio.sleep(0)
        return d.get(m["id"]), d.get(m["children"][0])

    parent, child = asyncio.run(go())
    assert parent["status"] == "stopped" and child["status"] == "stopped"
