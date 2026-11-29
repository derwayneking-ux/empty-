"""Proves every build check by breaking it on purpose (CLAUDE.md section 6).

Each test copies data/ to a temp dir, injects one violation, and asserts the
matching check returns FAIL. test_clean_data asserts nothing FAILs on the real
data. Run: python3 -m unittest discover -s tests
"""
import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import run_checks as rc  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.d = self.tmp / "data"
        shutil.copytree(ROOT / "data", self.d)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def jload(self, n):
        return json.loads((self.d / n).read_text())

    def jsave(self, n, obj):
        (self.d / n).write_text(json.dumps(obj))

    def rows(self, n):
        with open(self.d / n, newline="") as f:
            return list(csv.DictReader(f))

    def save_rows(self, n, rows, fields=None):
        fields = fields or list(rows[0].keys())
        with open(self.d / n, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    def status(self, fn):
        return fn(str(self.d))[0]

    def char(self, chars, rid):
        return next(r for r in chars["records"] if r["id"] == rid)


class CleanData(Base):
    def test_clean_data_has_no_failures(self):
        for name, status, msgs in rc.run_all(str(self.d)):
            self.assertNotEqual(status, rc.FAIL, f"{name}: {msgs}")


class Check1Separation(Base):
    def test_shared_mesh_fails(self):
        c = self.jload("characters.json")
        self.char(c, "ALLY_Hailey")["assets"]["mesh"] = "SK_Hailey"
        self.char(c, "INV_HaileyR")["assets"]["mesh"] = "SK_Hailey"
        self.jsave("characters.json", c)
        self.assertEqual(self.status(rc.check_character_separation), rc.FAIL)

    def test_shared_ability_fails(self):
        c = self.jload("characters.json")
        self.char(c, "INV_DerwayneSecond")["ability_ids"].append("PW_AU_APEX_COMMAND")
        self.jsave("characters.json", c)
        self.assertEqual(self.status(rc.check_character_separation), rc.FAIL)

    def test_borrowed_move_variant_fails(self):
        c = self.jload("characters.json")
        self.char(c, "ALLY_Matthew")["move_list"].append("MVV_TRIP_WIRE__PC_Derwayne")
        self.jsave("characters.json", c)
        self.assertEqual(self.status(rc.check_character_separation), rc.FAIL)


class Check2Tags(Base):
    def test_untagged_move_fails(self):
        r = self.rows("moves.csv")
        r[0]["tag"] = ""
        self.save_rows("moves.csv", r)
        self.assertEqual(self.status(rc.check_source_tags), rc.FAIL)

    def test_proposed_without_approval_fails(self):
        r = self.rows("powers.csv")
        r[0]["tag"] = "PROPOSED"
        self.save_rows("powers.csv", r)
        self.assertEqual(self.status(rc.check_source_tags), rc.FAIL)

    def test_proposed_with_approval_passes(self):
        r = self.rows("powers.csv")
        r[0]["tag"] = "PROPOSED"
        self.save_rows("powers.csv", r)
        with open(self.d / "approvals.md", "a") as f:
            f.write(f"\n- 2026-12-01 | {r[0]['power_id']} | approved (test) | powers\n")
        self.assertEqual(self.status(rc.check_source_tags), rc.PASS)


class Check3Heights(Base):
    def test_in_use_without_tests_fails(self):
        r = self.rows("height_stages.csv")
        r[0]["in_use"] = "true"
        self.save_rows("height_stages.csv", r)
        self.assertEqual(self.status(rc.check_height_stages), rc.FAIL)

    def test_stage_without_story_gate_fails(self):
        r = self.rows("height_stages.csv")
        r[0]["story_gate"] = "MID_SCENE"
        self.save_rows("height_stages.csv", r)
        self.assertEqual(self.status(rc.check_height_stages), rc.FAIL)

    def test_shrinking_stage_fails(self):
        r = self.rows("height_stages.csv")
        extra = dict(r[0], stage="2", height_cm="150")
        self.save_rows("height_stages.csv", r + [extra])
        self.assertEqual(self.status(rc.check_height_stages), rc.FAIL)


class Check4Matthew(Base):
    def test_bodybuilder_matthew_fails(self):
        c = self.jload("characters.json")
        self.char(c, "ALLY_Matthew")["build"]["muscularity_index"] = 0.95
        self.jsave("characters.json", c)
        self.assertEqual(self.status(rc.check_matthew_build), rc.FAIL)

    def test_ordinary_matthew_passes(self):
        c = self.jload("characters.json")
        self.char(c, "ALLY_Matthew")["build"]["muscularity_index"] = 0.4
        self.jsave("characters.json", c)
        self.assertEqual(self.status(rc.check_matthew_build), rc.PASS)


class Check5Scares(Base):
    FIELDS = ["scare_id", "form", "region", "trigger", "cooldown_s", "conditions", "setup", "aftermath"]

    def scare(self, sid, form, cooldown="600"):
        return dict(scare_id=sid, form=form, region="INTAKE", trigger="t", cooldown_s=cooldown,
                    conditions="c", setup="s", aftermath="a")

    def test_unregistered_scare_fails(self):
        (self.d / "scare_refs_test.csv").write_text("scare_id\nSCR_UNLISTED\n")
        self.assertEqual(self.status(rc.check_scare_registry), rc.FAIL)

    def test_zero_cooldown_fails(self):
        self.save_rows("scare_registry.csv", [self.scare("SCR_1", "reflection", "0")], self.FIELDS)
        self.assertEqual(self.status(rc.check_scare_registry), rc.FAIL)

    def test_same_form_twice_in_region_fails(self):
        self.save_rows("scare_registry.csv", [self.scare("SCR_1", "reflection"), self.scare("SCR_2", "reflection")], self.FIELDS)
        self.assertEqual(self.status(rc.check_scare_registry), rc.FAIL)

    def test_valid_registered_scare_passes(self):
        self.save_rows("scare_registry.csv", [self.scare("SCR_1", "reflection")], self.FIELDS)
        (self.d / "scare_refs_test.csv").write_text("scare_id\nSCR_1\n")
        self.assertEqual(self.status(rc.check_scare_registry), rc.PASS)


class Check6WorldState(Base):
    def test_unread_variable_fails(self):
        w = self.jload("world_state.json")
        w["variables"].append({"id": "trust.hailey", "type": "int", "writers": ["dialogue"], "readers": []})
        self.jsave("world_state.json", w)
        self.assertEqual(self.status(rc.check_world_state), rc.FAIL)


class Check7PowerTracks(Base):
    def test_telekinesis_at_start_fails(self):
        r = self.rows("powers.csv")
        next(p for p in r if p["track"] == "TELEKINESIS")["unlock_gate"] = "GATE_START"
        self.save_rows("powers.csv", r)
        self.assertEqual(self.status(rc.check_power_tracks), rc.FAIL)

    def test_colour_magic_sharing_tk_gate_fails(self):
        r = self.rows("powers.csv")
        next(p for p in r if p["track"] == "COLOUR_MAGIC")["unlock_gate"] = "GATE_TELEKINESIS_LATE"
        self.save_rows("powers.csv", r)
        self.assertEqual(self.status(rc.check_power_tracks), rc.FAIL)

    def test_telekinesis_given_to_hailey_fails(self):
        r = self.rows("powers.csv")
        next(p for p in r if p["track"] == "TELEKINESIS")["owner_id"] = "ALLY_Hailey"
        self.save_rows("powers.csv", r)
        self.assertEqual(self.status(rc.check_power_tracks), rc.FAIL)


class Check8TruthLedger(Base):
    def test_pacing_director_reading_ledger_fails(self):
        a = self.jload("truth_ledger_access.json")
        a["declared_readers"].append("pacing_director")
        self.jsave("truth_ledger_access.json", a)
        self.assertEqual(self.status(rc.check_truth_ledger), rc.FAIL)


if __name__ == "__main__":
    unittest.main()
