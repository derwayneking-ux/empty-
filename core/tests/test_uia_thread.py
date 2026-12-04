"""Windows UI Automation runs on one long-lived thread (laptop log 27 Nov: 'CoInitialize has not been called' x3116)."""

import threading

from atlas_core.computer import uia_thread


def test_every_call_runs_on_the_same_thread_whoever_calls():
    seen = set()

    def where():
        seen.add(threading.current_thread().name)
        return threading.current_thread().name

    threads = [threading.Thread(target=lambda: uia_thread.run(where)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    uia_thread.run(where)
    assert len(seen) == 1 and next(iter(seen)).startswith("atlas-uia")
    assert len(uia_thread.started_com) == 1  # COM is started once, not per call


def test_errors_come_back_to_the_caller_and_nesting_does_not_deadlock():
    import pytest

    def boom():
        raise ValueError("no window")

    with pytest.raises(ValueError, match="no window"):
        uia_thread.run(boom)
    assert uia_thread.run(lambda: uia_thread.run(lambda: 7)) == 7


def test_windows_backend_and_phone_link_use_it():
    import inspect

    from atlas_core.computer import windows
    from atlas_core.phone import driver

    for name in ("ax_tree", "ax_read", "ax_action", "ax_set_text", "ax_focus"):
        assert "uia_thread" in inspect.getsource(getattr(windows.WindowsBackend, name).__wrapped__.__globals__["on_uia_thread"])
        assert hasattr(getattr(windows.WindowsBackend, name), "__wrapped__")
    assert "run(self._windows_here)" in inspect.getsource(driver.WindowsPhoneLink._windows)
