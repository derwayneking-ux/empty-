"""All Windows UI Automation work runs on one thread that starts COM once and keeps it.

Why (laptop log, 27 Nov): "Can not load UIAutomationCore.dll ... [WinError -2147221008] CoInitialize has not been called",
3,116 times. UI Automation is COM. Atlas called it from many worker threads, each wrapping its call in uiautomation's
UIAutomationInitializerInThread, which starts COM and stops it again at the end of the call. The library keeps ONE
automation object for the whole process, created in whichever thread used it first, and that object is not valid in
other threads or after its thread stopped COM; when it was never created successfully, every later call tried again
and failed again. With a single long-lived thread that starts COM once and never stops it, the object is created
once, in a thread that has COM, and every control is used in the thread that made it, as the library requires.
"""

from __future__ import annotations

import concurrent.futures as cf
import sys
import threading
from typing import Any, Callable, TypeVar

T = TypeVar("T")
NAME = "atlas-uia"
_pool: cf.ThreadPoolExecutor | None = None
_lock = threading.Lock()
started_com: list[str] = []  # for tests and diagnostics: how COM was started in the UIA thread


def _start_com() -> None:
    if sys.platform != "win32":
        started_com.append("not windows")
        return
    try:
        import comtypes  # the library uiautomation is built on

        # The same mode uiautomation's own initializer asks for (comtypes' default), so its per-call start and stop
        # just count up and down on top of this one, and COM stays started in this thread.
        comtypes.CoInitializeEx()
        started_com.append("comtypes default (apartment) mode")
    except Exception as exc:  # noqa: BLE001 - already started in another mode is fine; anything else is reported by the call
        started_com.append(f"comtypes: {exc}")


def _executor() -> cf.ThreadPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix=NAME, initializer=_start_com)
        return _pool


def in_uia_thread() -> bool:
    return threading.current_thread().name.startswith(NAME)


def run(fn: Callable[..., T], *args: Any, timeout: float = 60.0, **kwargs: Any) -> T:
    """Run fn in the UI Automation thread and return its result (or raise its error)."""
    if in_uia_thread():
        return fn(*args, **kwargs)
    return _executor().submit(fn, *args, **kwargs).result(timeout=timeout)


def on_uia_thread(fn: Callable[..., T]) -> Callable[..., T]:
    import functools

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> T:
        return run(fn, *args, **kwargs)

    return wrapper
