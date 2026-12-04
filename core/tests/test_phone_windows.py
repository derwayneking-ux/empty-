"""The real Phone Link reader (UI Automation, from a worker thread like the app does) on a real Windows desktop,
against a stand-in Phone Link window (tests/apps/fake_phone_link.ps1). SIMULATED far end, REAL Windows UI Automation.

What this proves: Atlas finds a Phone Link-style window, reads the caller, the number and the call timer, presses
Accept, Call and End call through UI Automation and sees the result. What it can't prove: that Microsoft's Phone
Link names its controls this way today (check with /api/phone/diagnose on the laptop).
"""

from __future__ import annotations

import concurrent.futures
import platform
import subprocess
import time
from pathlib import Path

import psutil
import pytest

pytestmark = pytest.mark.skipif(platform.system() != "Windows", reason="needs a Windows desktop")
APP = Path(__file__).parent / "apps" / "fake_phone_link.ps1"
POOL = concurrent.futures.ThreadPoolExecutor(max_workers=1)  # not the main thread: how the app reads Phone Link


def in_thread(fn, *a):
    return POOL.submit(fn, *a).result(timeout=30)


def start(*args):
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-WindowStyle", "Hidden",
                             "-File", str(APP), *args])


def wait_for(driver, kind, seconds=15):
    end = time.time() + seconds
    snap = None
    while time.time() < end:
        snap = in_thread(driver.snapshot)
        if snap.kind == kind:
            return snap
        time.sleep(0.4)
    raise AssertionError(f"wanted {kind}, Phone Link stand-in reads as {snap and snap.public()}; tree: {in_thread(driver.dump)}")


@pytest.fixture
def driver():
    from atlas_core.phone.driver import WindowsPhoneLink

    procs = []
    d = WindowsPhoneLink(title_hint="phone link (test stand-in)")
    d.procs = procs
    yield d
    for p in procs:
        try:
            psutil.Process(p.pid).kill()
        except psutil.Error:
            pass


def test_incoming_call_is_read_answered_timed_and_ended(driver):
    driver.procs.append(start("-Mode", "incoming", "-Caller", "Mom"))
    snap = wait_for(driver, "incoming")
    assert snap.caller == "Mom" and {"accept", "decline"} <= set(snap.buttons)
    in_thread(snap.buttons["accept"])
    snap = wait_for(driver, "active")
    assert snap.timer and "end" in snap.buttons
    in_thread(snap.buttons["end"])
    wait_for(driver, "none")


def test_outgoing_call_through_the_service(driver, tmp_path):
    from atlas_core.contacts import Contacts
    from atlas_core.db import Database
    from atlas_core.phone import PhoneService

    class S:
        country = "TT"
        call_country_code = ""

    # The real tel: hand-off would open whatever app this runner has for phone links; open the stand-in dialer instead.
    driver.open_number = lambda n: driver.procs.append(start("-Mode", "dialer", "-Number", n, "-AnswerAfter", "3"))
    contacts = Contacts(Database(tmp_path / "a.db"), S())
    contacts.save("Test Contact", "868 555 0100")
    svc = PhoneService(driver, contacts, S())
    card = svc.prepare(contact="test contact")
    assert card["display"] == "+1 868 555 0100" and card["state"] == "awaiting_approval"
    svc.confirm(card["id"])
    states = []
    end = time.time() + 25
    while time.time() < end and svc.get(card["id"]).state != "connected":
        in_thread(svc.tick)
        states.append(svc.get(card["id"]).state)
        time.sleep(0.5)
    c = svc.get(card["id"])
    assert c.state == "connected", (states, c.events, in_thread(driver.dump))
    assert any("pressed its Call button" in e["note"] for e in c.events)  # the stand-in only filled the number
    out = in_thread(svc.hang_up, card["id"])
    end = time.time() + 10
    while time.time() < end and svc.get(card["id"]).state != "ended":
        in_thread(svc.tick)
        time.sleep(0.4)
    assert svc.get(card["id"]).state == "ended", out


def test_probe_answers_on_windows():
    from atlas_core.phone.driver import WindowsPhoneLink

    p = WindowsPhoneLink().probe()
    assert p["platform"] == "Windows" and p["bluetooth"] in ("on", "off", "none", "unknown")
    assert "phone_link" in p["tel_handler"]

