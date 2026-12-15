"""Only one Atlas at a time: the lock cannot be held twice, and is free again once released."""

import subprocess
import sys

from atlas.launcher import InstanceLock


def test_the_lock_is_held_by_one_only(tmp_path):
    a, b = InstanceLock(tmp_path / "atlas.lock"), InstanceLock(tmp_path / "atlas.lock")
    assert a.acquire() and not b.acquire()
    a.release()
    assert b.acquire()
    b.release()


def test_another_process_cannot_take_it(tmp_path):
    lock = InstanceLock(tmp_path / "atlas.lock")
    assert lock.acquire()
    code = ("import sys; from pathlib import Path; from atlas.launcher import InstanceLock; "
            f"sys.exit(0 if InstanceLock(Path({str(tmp_path / 'atlas.lock')!r})).acquire() else 7)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 7
    lock.release()
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
