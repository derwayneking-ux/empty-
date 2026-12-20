"""The public benchmark samples and their scoring (idea A147): every vendored question can be scored, a perfect
answer passes and a wrong one fails."""

import json

from atlas import bench

GSM = bench.load("gsm8k_sample.jsonl")
BFCL = bench.load("bfcl_simple_sample.jsonl")
JSON_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


def test_samples_are_fixed_and_complete():
    assert len(GSM) == 25 and len(BFCL) == 25
    assert all(float(x["answer"]) == float(x["answer"]) for x in GSM)
    assert len({x["id"] for x in GSM + BFCL}) == 50


def test_gsm_numbers():
    assert bench.last_number("She makes 9 * 2 = $18 every day.") == "18"
    assert bench.last_number("That is 1,250.50 dollars") == "1250.5"
    assert bench.gsm_reply_number("Working... 12 + 6\nANSWER: $1,200") == "1,200"
    assert bench.gsm_correct("1,200", "1200") and not bench.gsm_correct("no idea", "3")
    assert bench.gsm_correct(bench.gsm_reply_number("2 * 9 = 18\nANSWER: 18"), GSM[0]["answer"])


def _types(schema):
    if isinstance(schema, dict):
        if "type" in schema:
            yield schema["type"]
        for v in schema.values():
            yield from _types(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _types(v)


def test_every_question_becomes_valid_tools_and_a_perfect_call_passes():
    for item in BFCL:
        specs, names = bench.bfcl_tools(item["functions"])
        assert all(set(_types(s["parameters"])) <= JSON_TYPES for s in specs), item["id"]
        assert all(re_ok(s["name"]) for s in specs)
        (want, params), = item["ground_truth"][0].items()
        args = {p: next(a for a in allowed if a != "") for p, allowed in params.items() if any(a != "" for a in allowed)}
        safe = next(k for k, v in names.items() if v == want)
        assert bench.bfcl_correct(names[safe], json.loads(json.dumps(args)), item["ground_truth"]) == (True, "right call"), item["id"]


def re_ok(name):
    import re
    return re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) is not None


def test_wrong_calls_fail_with_a_reason():
    gt = [{"calculate_triangle_area": {"base": [10], "height": [5], "unit": ["units", ""]}}]
    assert bench.bfcl_correct("calculate_triangle_area", {"base": 10, "height": 5}, gt)[0]  # optional unit left out
    assert bench.bfcl_correct("calculate_triangle_area", {"base": "10", "height": 5.0, "unit": "Units"}, gt)[0]
    assert bench.bfcl_correct("calculate_triangle_area", {"base": 10}, gt) == (False, "missing height")
    assert bench.bfcl_correct("calculate_triangle_area", {"base": 11, "height": 5}, gt) == (False, "base=11")
    assert bench.bfcl_correct("calculate_triangle_area", {"base": 10, "height": 5, "colour": "red"}, gt)[1] == \
        "unexpected parameter colour"
    assert bench.bfcl_correct("", {}, gt) == (False, "called nothing")
