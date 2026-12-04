"""PC power and songs on this computer, the two useful ideas from the "Jarvis Desktop Voice Assistant" project (MIT).

That project shut the computer down the moment the word "shutdown" or "restart" appeared anywhere in what it heard
("restart the song" rebooted the PC), and forced it (`shutdown /f`), so unsaved work was lost. Atlas keeps the idea and
fixes both problems:

- Locking the screen happens straight away. Sleep, signing out, restarting and shutting down are DESTRUCTIVE, so Atlas
  always asks first, whatever the autonomy level.
- Restart and shut down wait 60 seconds and never force programs closed, so Windows still offers to save open work, and
  "cancel the shutdown" (action=cancel) stops it.

play_local_music plays a song file from the Music folder (play_music uses YouTube). It opens the file in the default
player and says so; it doesn't claim the song is playing.
"""

from __future__ import annotations

import asyncio
import os
import random
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

DELAY_S = 60
AUDIO = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac", ".wma", ".opus"}
ACTIONS = ["lock", "sleep", "sign_out", "restart", "shut_down", "cancel"]

# What each action runs. Lists, never a shell string. Windows sleep goes through powrprof in-process (see _sleep_windows).
WINDOWS = {
    "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
    "sign_out": ["shutdown", "/l"],
    "restart": ["shutdown", "/r", "/t", str(DELAY_S), "/c", "Atlas: restarting in 60 seconds. Save your work."],
    "shut_down": ["shutdown", "/s", "/t", str(DELAY_S), "/c", "Atlas: shutting down in 60 seconds. Save your work."],
    "cancel": ["shutdown", "/a"],
}
LINUX = {
    "lock": ["loginctl", "lock-session"],
    "sleep": ["systemctl", "suspend"],
    "sign_out": ["loginctl", "terminate-user", os.environ.get("USER", "")],
    "restart": ["shutdown", "-r", "+1"],
    "shut_down": ["shutdown", "-h", "+1"],
    "cancel": ["shutdown", "-c"],
}
DONE = {
    "lock": "Locked the screen.",
    "sleep": "Putting the computer to sleep now.",
    "sign_out": "Signing you out now.",
    "restart": "Restarting in 60 seconds. Programs are not forced closed, so Windows will offer to save open work. Say 'cancel the restart' to stop it.",
    "shut_down": "Shutting down in 60 seconds. Programs are not forced closed, so Windows will offer to save open work. Say 'cancel the shutdown' to stop it.",
    "cancel": "Cancelled the restart or shutdown.",
}


def power_risk(a: dict[str, Any]) -> Risk:
    return Risk.PERSONAL if a.get("action") in ("lock", "cancel") else Risk.DESTRUCTIVE


def _sleep_windows() -> None:
    # SetSuspendState(hibernate=False, force=False, wakeup_events=False). rundll32 can't pass these correctly and
    # hibernates instead on PCs where hibernation is on.
    import ctypes

    if not ctypes.windll.powrprof.SetSuspendState(False, False, False):  # type: ignore[attr-defined]
        raise OSError("Windows refused to sleep (SetSuspendState returned 0)")


def _run(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    return p.returncode, (p.stderr or p.stdout or "").strip()


class Power:
    def __init__(self, platform: str | None = None, run: Callable[[list[str]], tuple[int, str]] = _run,
                 sleep_windows: Callable[[], None] = _sleep_windows):
        self.platform = platform or sys.platform
        self.run = run
        self.sleep_windows = sleep_windows

    def do(self, action: str) -> str:
        if action not in ACTIONS:
            raise ToolError(f"Unknown power action {action!r}. Use one of: {', '.join(ACTIONS)}.")
        win = self.platform == "win32"
        if win and action == "sleep":
            try:
                self.sleep_windows()
            except OSError as exc:
                raise ToolError(f"Couldn't put the computer to sleep: {exc}") from exc
            return DONE[action]
        cmd = (WINDOWS if win else LINUX).get(action)
        if not cmd:
            raise ToolError(f"{action} isn't supported on this computer.")
        try:
            code, out = self.run(cmd)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ToolError(f"Couldn't {action.replace('_', ' ')}: {exc}") from exc
        if code != 0:
            if action == "cancel":
                return "There was no restart or shutdown waiting to be cancelled."
            raise ToolError(f"Couldn't {action.replace('_', ' ')}: the system said {out[:200] or f'exit code {code}'}.")
        return DONE[action]


# --------------------------------------------------------------------------- songs on this computer

_WORD = re.compile(r"[a-z0-9]+")


def _words(s: str) -> list[str]:
    return _WORD.findall(s.lower())


def songs(folder: Path, limit: int = 20000) -> list[Path]:
    out: list[Path] = []
    if not folder.is_dir():
        return out
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if Path(f).suffix.lower() in AUDIO:
                out.append(Path(root) / f)
                if len(out) >= limit:
                    return out
    return out


def score(query: str, path: Path, folder: Path) -> float:
    """How well a file matches what was asked: every word found in its name or folders scores best, else a fuzzy match.
    Folder names count, so "play Bob Marley" finds Music/Bob Marley/Legend/03 Could You Be Loved.mp3."""
    q = _words(query)
    if not q:
        return 0.0
    try:
        rel = path.relative_to(folder)
    except ValueError:
        rel = path
    name = " ".join(_words(" ".join(rel.with_suffix("").parts)))
    have = set(name.split())
    hit = sum(1 for w in q if w in have) / len(q)
    fuzzy = SequenceMatcher(None, " ".join(q), " ".join(_words(path.stem))).ratio()
    return max(hit, fuzzy * 0.9)


def pick(query: str, files: list[Path], folder: Path, rnd: random.Random | None = None) -> tuple[Path | None, list[Path]]:
    rnd = rnd or random.Random()
    if not files:
        return None, []
    if not query.strip():
        return rnd.choice(files), []
    ranked = sorted(((score(query, f, folder), f) for f in files), key=lambda x: -x[0])
    best = [f for s, f in ranked if s >= 0.75]
    if not best:
        return None, [f for _, f in ranked[:3]]
    return best[0], best[1:4]


def _open_file(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_pcpower_tools(power: Power | None = None, music: Path | None = None,
                        open_file: Callable[[Path], None] = _open_file) -> dict[str, Tool]:
    power = power or Power()
    folder = music or Path.home() / "Music"

    async def power_run(a: dict[str, Any]) -> ToolResult:
        action = a.get("action") or ""
        msg = await asyncio.to_thread(power.do, action)
        return ToolResult(True, msg, {"action": action})

    async def play_local(a: dict[str, Any]) -> ToolResult:
        q = (a.get("query") or "").strip()
        files = await asyncio.to_thread(songs, folder)
        if not files:
            raise ToolError(f"No song files in {folder}. play_music can play it from YouTube instead.")
        song, others = pick(q, files, folder)
        if song is None:
            close = ", ".join(f.stem for f in others)
            raise ToolError(f"No song matching {q!r} in {folder}" + (f" (closest: {close})" if close else "") +
                            ". play_music can play it from YouTube instead.")
        try:
            await asyncio.to_thread(open_file, song)
        except OSError as exc:
            raise ToolError(f"Couldn't open {song.name}: {exc}") from exc
        return ToolResult(True, f"Opened {song.stem} in the default music player (from {song.parent}). "
                                "I can't confirm it's playing, so don't say it is.",
                          {"file": str(song), "others": [str(f) for f in others]})

    return {
        "pc_power": Tool(
            "pc_power",
            "Lock, sleep, sign out, restart or shut down this computer, or cancel a pending restart/shutdown. Only when "
            "the user asks for that about the computer itself ('restart the song' is media_control).",
            _obj({"action": {"type": "string", "enum": ACTIONS}}, ["action"]), power_risk, power_run, "system"),
        "play_local_music": Tool(
            "play_local_music",
            "Play a song file from the user's Music folder on this computer ('play my music', 'play Legend from my "
            "computer'). No query plays a random song. For anything else use play_music.",
            _obj({"query": {"type": "string", "description": "Song, artist or album, or empty for any song"}}, []),
            lambda a: Risk.PERSONAL, play_local, "everyday"),
    }
