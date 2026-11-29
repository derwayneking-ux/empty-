#!/usr/bin/env python3
"""Build checks for King Gile: After Dark (CLAUDE.md section 6).

Engine-independent: they read the text files in data/ and fail the build on a
violation. Each check returns PASS, FAIL or WAITING (data the creator has not
supplied yet, so the rule cannot be judged either way). WAITING never counts
as PASS in the report.

Usage: python3 tools/checks/run_checks.py [data_dir]
Exit code 1 if any check FAILs.
"""
import csv
import json
import re
import sys
from pathlib import Path

VALID_TAGS = {"CREATOR_DEFINED", "CREATOR_INCOMPLETE", "CLIP_INTERPRETED", "PROPOSED", "TECH_REQUIREMENT"}
PASS, FAIL, WAITING = "PASS", "FAIL", "WAITING"


def _csv(d, name):
    with open(Path(d) / name, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for i, r in enumerate(rows, start=2):
        if None in r or None in r.values():
            raise ValueError(f"{name} line {i}: wrong number of columns (unquoted comma?)")
    return rows


def _json(d, name):
    with open(Path(d) / name, encoding="utf-8") as f:
        return json.load(f)


def _approved_ids(d):
    """IDs with a line '- YYYY-MM-DD | <ID> | ...' in approvals.md."""
    ids = set()
    text = (Path(d) / "approvals.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        m = re.match(r"^\s*-\s*\d{4}-\d{2}-\d{2}\s*\|\s*([^|]+?)\s*\|", line)
        if m:
            ids.add(m.group(1))
    return ids


def _bool(v):
    return str(v).strip().lower() == "true"


def check_character_separation(d):
    errs = []
    recs = _json(d, "characters.json")["records"]
    ids = [r["id"] for r in recs]
    if len(ids) != len(set(ids)):
        errs.append("duplicate record id")
    known = set(ids)
    seen_assets, seen_abilities, seen_moves = {}, {}, {}
    for r in recs:
        for kind, val in r.get("assets", {}).items():
            if val:
                prev = seen_assets.setdefault(val, r["id"])
                if prev != r["id"]:
                    errs.append(f"asset '{val}' shared by {prev} and {r['id']}")
        for a in r.get("ability_ids", []):
            prev = seen_abilities.setdefault(a, r["id"])
            if prev != r["id"]:
                errs.append(f"ability '{a}' shared by {prev} and {r['id']}")
        for m in r.get("move_list", []):
            prev = seen_moves.setdefault(m, r["id"])
            if prev != r["id"]:
                errs.append(f"move variant '{m}' in move lists of {prev} and {r['id']}")
    # Ownership in the data tables must agree with the records.
    for p in _csv(d, "powers.csv"):
        if p["owner_id"] not in known:
            errs.append(f"power {p['power_id']} owned by unknown record {p['owner_id']}")
        elif seen_abilities.get(p["power_id"]) not in (None, p["owner_id"]):
            errs.append(f"power {p['power_id']} owner mismatch")
    powers = {p["power_id"] for p in _csv(d, "powers.csv")}
    for a, owner in seen_abilities.items():
        if a not in powers:
            errs.append(f"{owner} lists ability '{a}' that is not in powers.csv")
    pid = [p["power_id"] for p in _csv(d, "powers.csv")]
    if len(pid) != len(set(pid)):
        errs.append("duplicate power_id in powers.csv")
    variants = _csv(d, "move_variants.csv")
    vid = [v["variant_id"] for v in variants]
    if len(vid) != len(set(vid)):
        errs.append("duplicate variant_id in move_variants.csv")
    owner_of = {v["variant_id"]: v["owner_id"] for v in variants}
    for v in variants:
        if v["owner_id"] not in known:
            errs.append(f"variant {v['variant_id']} owned by unknown record {v['owner_id']}")
    for m, rid in seen_moves.items():
        if owner_of.get(m) != rid:
            errs.append(f"{rid} lists move variant '{m}' it does not own")
    return (FAIL if errs else PASS), errs


def check_source_tags(d):
    errs = []
    approved = _approved_ids(d)
    rows = [("moves.csv", "move_id"), ("move_variants.csv", "variant_id"), ("powers.csv", "power_id")]
    for fname, key in rows:
        for r in _csv(d, fname):
            tag = (r.get("tag") or "").strip()
            if tag not in VALID_TAGS:
                errs.append(f"{fname}: {r[key]} has missing/invalid tag '{tag}'")
            elif tag == "PROPOSED" and r[key] not in approved:
                errs.append(f"{fname}: {r[key]} is PROPOSED with no approval line")
    moves = {m["move_id"] for m in _csv(d, "moves.csv")}
    for v in _csv(d, "move_variants.csv"):
        if v["move_id"] not in moves:
            errs.append(f"variant {v['variant_id']} points at unknown move {v['move_id']}")
    return (FAIL if errs else PASS), errs


def check_height_stages(d):
    errs, waits = [], []
    gates = {g["id"] for g in _json(d, "story_gates.json")["gates"]}
    stages = _csv(d, "height_stages.csv")
    by_owner = {}
    for s in stages:
        by_owner.setdefault(s["owner_id"], []).append(s)
        if s["story_gate"] not in gates:
            errs.append(f"{s['owner_id']} stage {s['stage']}: unknown story gate '{s['story_gate']}' (stages change only at story gates)")
        tests_ok = all(_bool(s[t]) for t in ("rig_test", "anim_test", "camera_test", "collision_test"))
        filled = all(s[f].strip() for f in ("rig_scale", "capsule_half_height_cm", "capsule_radius_cm", "camera_fp_offset_cm", "anim_set"))
        if _bool(s["in_use"]):
            if not filled:
                errs.append(f"{s['owner_id']} stage {s['stage']} is in use without its own rig/capsule/camera/anim data")
            if not tests_ok:
                errs.append(f"{s['owner_id']} stage {s['stage']} is in use without passing rig, animation, camera and collision tests")
        elif not (filled and tests_ok):
            waits.append(f"{s['owner_id']} stage {s['stage']}: not yet built/tested (not in use)")
    for owner, ss in by_owner.items():
        ss.sort(key=lambda s: int(s["stage"]))
        nums = [int(s["stage"]) for s in ss]
        if nums != list(range(1, len(nums) + 1)):
            errs.append(f"{owner}: stages must be numbered 1..n without gaps, got {nums}")
        hs = [float(s["height_cm"]) for s in ss]
        if any(b < a for a, b in zip(hs, hs[1:])):
            errs.append(f"{owner}: height decreases between stages {hs}")
    if errs:
        return FAIL, errs
    return (WAITING if waits else PASS), waits


def check_matthew_build(d):
    limits = _json(d, "body_limits.json")["limits"]
    recs = {r["id"]: r for r in _json(d, "characters.json")["records"]}
    lim = limits.get("ALLY_Matthew")
    if not lim:
        return FAIL, ["no leanness range defined for ALLY_Matthew"]
    val = recs["ALLY_Matthew"].get("build", {}).get(lim["metric"])
    if val is None:
        return WAITING, ["ALLY_Matthew has no body data yet (waiting on D6/D16)"]
    if not (lim["min"] <= float(val) <= lim["max"]):
        return FAIL, [f"ALLY_Matthew {lim['metric']}={val} outside range [{lim['min']}, {lim['max']}] (rule 8)"]
    return PASS, []


def check_scare_registry(d):
    errs = []
    rows = _csv(d, "scare_registry.csv")
    ids = [r["scare_id"] for r in rows]
    if len(ids) != len(set(ids)):
        errs.append("duplicate scare_id")
    last_form = {}
    for r in rows:
        for f in ("form", "region", "trigger", "conditions", "setup", "aftermath"):
            if not r[f].strip():
                errs.append(f"scare {r['scare_id']} missing '{f}'")
        try:
            if float(r["cooldown_s"]) <= 0:
                errs.append(f"scare {r['scare_id']} needs a positive cooldown")
        except ValueError:
            errs.append(f"scare {r['scare_id']} has no numeric cooldown")
        if last_form.get(r["region"]) == r["form"]:
            errs.append(f"scare {r['scare_id']}: same form '{r['form']}' twice in a row in {r['region']}")
        last_form[r["region"]] = r["form"]
    # Anything elsewhere that names a scare must be registered.
    referenced = set()
    for p in Path(d).glob("scare_refs*.csv"):
        referenced |= {r["scare_id"] for r in _csv(d, p.name)}
    for s in sorted(referenced - set(ids)):
        errs.append(f"scare '{s}' is used but not in the registry")
    return (FAIL if errs else PASS), errs


def check_world_state(d):
    errs = []
    for v in _json(d, "world_state.json")["variables"]:
        if not v.get("writers"):
            errs.append(f"variable {v['id']} has no writer")
        if not v.get("readers"):
            errs.append(f"variable {v['id']} is written but never read")
        elif set(v["readers"]) <= {"save_load", "debug_view"}:
            errs.append(f"variable {v['id']} is only read by save/debug, so the player never sees it")
    return (FAIL if errs else PASS), errs


def check_power_tracks(d):
    errs = []
    gates = {g["id"]: g for g in _json(d, "story_gates.json")["gates"]}
    for p in _csv(d, "powers.csv"):
        track = p["track"]
        if track not in {"COLOUR_MAGIC", "TELEKINESIS", "INVADER"}:
            errs.append(f"{p['power_id']}: unknown track '{track}'")
            continue
        if track == "TELEKINESIS":
            if p["owner_id"] != "PC_Derwayne":
                errs.append(f"{p['power_id']}: telekinesis belongs to PC_Derwayne only")
            g = gates.get(p["unlock_gate"])
            if not g or not g.get("late"):
                errs.append(f"{p['power_id']}: telekinesis must unlock at a late story gate, got '{p['unlock_gate']}'")
            if p["unlock_gate"] != "GATE_TELEKINESIS_LATE":
                errs.append(f"{p['power_id']}: telekinesis must use its own gate, not '{p['unlock_gate']}'")
        if track == "COLOUR_MAGIC":
            if "TK" in p["power_id"] or "telekinesis" in p["name"].lower():
                errs.append(f"{p['power_id']}: colour magic must not contain telekinesis")
            g = gates.get(p["unlock_gate"])
            if not g or not g.get("late"):
                errs.append(f"{p['power_id']}: colour magic must unlock late, got '{p['unlock_gate']}'")
            if p["unlock_gate"] == "GATE_TELEKINESIS_LATE":
                errs.append(f"{p['power_id']}: colour magic must not share the telekinesis gate")
        if track == "INVADER" and not p["owner_id"].startswith("INV_"):
            errs.append(f"{p['power_id']}: Invader power owned by non-Invader {p['owner_id']}")
        if track != "INVADER" and p["owner_id"].startswith("INV_"):
            errs.append(f"{p['power_id']}: Invader owns a trio-track power")
    return (FAIL if errs else PASS), errs


def check_truth_ledger(d):
    acc = _json(d, "truth_ledger_access.json")
    allowed = set(acc["allowed_readers"])
    errs = []
    if allowed != {"story"}:
        errs.append(f"allowed_readers must be exactly ['story'], got {sorted(allowed)}")
    bad = set(acc["declared_readers"]) - {"story"}
    if bad:
        errs.append(f"truth ledger read by non-story systems: {sorted(bad)}")
    return (FAIL if errs else PASS), errs


CHECKS = [
    ("1 character separation", check_character_separation),
    ("2 source tags", check_source_tags),
    ("3 height stages", check_height_stages),
    ("4 Matthew's build", check_matthew_build),
    ("5 scare registry", check_scare_registry),
    ("6 world-state variables", check_world_state),
    ("7 power tracks", check_power_tracks),
    ("8 truth ledger", check_truth_ledger),
]


def run_all(d):
    out = []
    for name, fn in CHECKS:
        try:
            status, msgs = fn(d)
        except Exception as e:  # a broken data file is a failure, not a crash
            status, msgs = FAIL, [f"could not run: {type(e).__name__}: {e}"]
        out.append((name, status, msgs))
    return out


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "data")
    results = run_all(d)
    for name, status, msgs in results:
        print(f"[{status:7}] {name}")
        for m in msgs:
            print(f"           - {m}")
    return 1 if any(s == FAIL for _, s, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
