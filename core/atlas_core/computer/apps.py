"""Application registry: what apps exist, how to start them, how to automate them.

Built-in entries describe common apps per platform. On Linux, installed .desktop files are
also discovered so any installed GUI app can be found by name. Each entry records the
automation methods that apply, its category (terminals get stricter risk handling) and
known limitations, as the stage-2 directive asks.
"""

from __future__ import annotations

import configparser
import difflib
import os
import platform
import shlex
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AppEntry:
    id: str
    name: str
    category: str  # editor, terminal, browser, files, office, calculator, ide, settings, other
    commands: dict[str, list[str]] = field(default_factory=dict)  # platform -> candidate executables
    aliases: list[str] = field(default_factory=list)
    automation: list[str] = field(default_factory=lambda: ["accessibility", "keyboard", "mouse"])
    apis: list[str] = field(default_factory=list)
    workflows: dict[str, str] = field(default_factory=dict)  # name -> short how-to the model can follow
    limitations: list[str] = field(default_factory=list)
    process_names: list[str] = field(default_factory=list)
    source: str = "builtin"
    # filled by discovery
    installed: bool = False
    executable: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_EDITOR_WF = {
    "create_document": "Launch, focus the main text area (role 'text'), set its text with computer_set_text, then save with the key combo ctrl+s, fill the file-name field in the save dialog and press Return. Verify with fs_read or fs_search.",
}

BUILTIN: list[AppEntry] = [
    AppEntry("text-editor", "Text editor", "editor",
             {"Linux": ["gnome-text-editor", "gedit", "mousepad", "kate", "pluma", "xed", "leafpad"], "Windows": ["notepad.exe"], "Darwin": ["TextEdit"]},
             aliases=["notepad", "gedit", "textedit", "editor", "notes"], workflows=_EDITOR_WF,
             process_names=["gnome-text-editor", "gedit", "mousepad", "kate", "pluma", "xed", "leafpad", "notepad.exe", "TextEdit"]),
    AppEntry("terminal", "Terminal", "terminal",
             {"Linux": ["gnome-terminal", "konsole", "xfce4-terminal", "kitty", "alacritty", "wezterm", "xterm"], "Windows": ["wt.exe", "cmd.exe", "powershell.exe"], "Darwin": ["Terminal", "iTerm"]},
             aliases=["console", "shell", "command prompt", "powershell", "cmd"],
             limitations=["Anything typed into a terminal is a command: every keystroke action here needs approval. Prefer the shell_run tool."],
             process_names=["gnome-terminal-server", "gnome-terminal", "konsole", "xfce4-terminal", "kitty", "alacritty", "wezterm-gui", "xterm", "uxterm",
                            "cmd.exe", "powershell.exe", "pwsh.exe", "WindowsTerminal.exe", "Terminal", "iTerm2", "bash", "zsh", "sh", "fish"]),
    AppEntry("file-manager", "File manager", "files",
             {"Linux": ["nautilus", "dolphin", "thunar", "nemo", "pcmanfm"], "Windows": ["explorer.exe"], "Darwin": ["Finder"]},
             aliases=["files", "explorer", "finder"], apis=["filesystem (fs_* tools)"],
             limitations=["For file work prefer the fs_* tools; they are verified and sandboxed."],
             process_names=["nautilus", "dolphin", "thunar", "nemo", "pcmanfm", "explorer.exe", "Finder"]),
    AppEntry("web-browser", "Web browser", "browser",
             {"Linux": ["firefox", "google-chrome", "chromium", "chromium-browser", "brave-browser"], "Windows": ["msedge.exe", "chrome.exe", "firefox.exe"], "Darwin": ["Safari", "Google Chrome", "Firefox"]},
             aliases=["browser", "firefox", "chrome", "edge", "safari", "internet"], apis=["Playwright (browser_* tools, isolated profile)"],
             limitations=["Use the browser_* tools for web tasks; they read the page structure instead of pixels and keep a separate profile."],
             process_names=["firefox", "chrome", "chromium", "brave", "msedge.exe", "chrome.exe", "firefox.exe", "Safari"]),
    AppEntry("calculator", "Calculator", "calculator",
             {"Linux": ["gnome-calculator", "kcalc", "galculator", "xcalc"], "Windows": ["calc.exe"], "Darwin": ["Calculator"]},
             aliases=["calc"], process_names=["gnome-calculator", "kcalc", "galculator", "xcalc", "CalculatorApp.exe", "Calculator"]),
    AppEntry("writer", "Word processor", "office",
             {"Linux": ["libreoffice --writer", "lowriter"], "Windows": ["winword.exe", "soffice.exe --writer"], "Darwin": ["Pages", "Microsoft Word"]},
             aliases=["word", "libreoffice writer", "document"], apis=["UNO (LibreOffice) / COM (Word) — not wired yet"],
             limitations=["Native document APIs (UNO, COM) are planned; today it is driven through accessibility and keyboard."],
             process_names=["soffice.bin", "WINWORD.EXE"]),
    AppEntry("spreadsheet", "Spreadsheet", "office",
             {"Linux": ["libreoffice --calc", "localc"], "Windows": ["excel.exe", "soffice.exe --calc"], "Darwin": ["Numbers", "Microsoft Excel"]},
             aliases=["excel", "calc sheet", "libreoffice calc", "sheets"], apis=["UNO (LibreOffice) / COM (Excel) — not wired yet"],
             limitations=["Native spreadsheet APIs are planned; today it is driven through accessibility and keyboard."],
             process_names=["soffice.bin", "EXCEL.EXE"]),
    AppEntry("code-editor", "Code editor", "ide",
             {"Linux": ["code", "codium", "gnome-builder"], "Windows": ["code.exe"], "Darwin": ["Visual Studio Code"]},
             aliases=["vscode", "vs code", "ide", "development environment"],
             limitations=["Electron apps expose a partial accessibility tree; expect to fall back to keyboard shortcuts."],
             process_names=["code", "codium", "Code.exe"]),
    AppEntry("settings", "System settings", "settings",
             {"Linux": ["gnome-control-center", "systemsettings", "xfce4-settings-manager"], "Windows": ["ms-settings:"], "Darwin": ["System Settings"]},
             aliases=["control panel", "preferences", "system preferences"],
             limitations=["Changing security or account settings always needs approval."],
             process_names=["gnome-control-center", "systemsettings", "SystemSettings.exe"]),
]

TERMINAL_PROCESSES = {p.lower() for p in BUILTIN[1].process_names}


def split_command(cmd: str) -> list[str]:
    """Split a stored command line. Windows paths keep their backslashes."""
    if platform.system() == "Windows":
        return [a[1:-1] if len(a) >= 2 and a[0] == a[-1] == '"' else a for a in shlex.split(cmd, posix=False)]
    return shlex.split(cmd)


def _windows_app_path(exe: str) -> str | None:
    """Apps such as Edge, Chrome, Word and Excel are registered under App Paths, not PATH."""
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                path = winreg.QueryValue(k, None)
        except OSError:
            continue
        path = path.strip('"')
        if path and os.path.exists(path):
            return path
    return None


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("-", " ").replace("_", " ").split())


def _desktop_dirs() -> list[Path]:
    dirs = [Path(os.path.expanduser("~/.local/share/applications"))]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        dirs.append(Path(d) / "applications")
    return dirs


def _parse_desktop(path: Path) -> AppEntry | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        cp.read(path, encoding="utf-8")
        sec = cp["Desktop Entry"]
    except (configparser.Error, KeyError, UnicodeDecodeError):
        return None
    if sec.get("Type") != "Application" or sec.get("NoDisplay", "false").lower() == "true" or sec.get("Hidden", "false").lower() == "true":
        return None
    exec_line = sec.get("Exec", "")
    try:
        argv = [a for a in shlex.split(exec_line) if not a.startswith("%")]
    except ValueError:
        return None
    if not argv:
        return None
    name = sec.get("Name", path.stem)
    cats = sec.get("Categories", "").lower()
    category = "terminal" if "terminalemulator" in cats else "browser" if "webbrowser" in cats else "editor" if "texteditor" in cats else "other"
    exe = os.path.basename(argv[0])
    return AppEntry(id=f"desktop:{path.stem}", name=name, category=category, commands={"Linux": [shlex.join(argv)]},
                    aliases=[path.stem, exe], source=str(path), process_names=[exe])


class AppRegistry:
    def __init__(self, allowlist: list[str] | None = None, discover: bool = True):
        self.system = platform.system()
        self.allowlist = {_norm(a) for a in (allowlist or [])}
        self.entries: dict[str, AppEntry] = {e.id: AppEntry(**{**asdict(e)}) for e in BUILTIN}
        for e in self.entries.values():
            self._probe(e)
        if discover and self.system == "Linux":
            self._discover_linux()

    def _probe(self, e: AppEntry) -> None:
        for cmd in e.commands.get(self.system, []):
            exe = split_command(cmd)[0]
            if self.system == "Windows" and exe.endswith(":"):
                e.installed, e.executable = True, cmd  # a Windows URI (ms-settings:) is always there
                return
            found = shutil.which(exe) or (_windows_app_path(exe) if self.system == "Windows" else None)
            if found:
                e.installed, e.executable = True, (cmd if shutil.which(exe) else subprocess.list2cmdline([found, *split_command(cmd)[1:]]))
                return

    def _discover_linux(self) -> None:
        seen = set()
        for d in _desktop_dirs():
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.desktop")):
                if f.name in seen:
                    continue
                seen.add(f.name)
                e = _parse_desktop(f)
                if not e:
                    continue
                exe = shlex.split(e.commands["Linux"][0])[0]
                if not shutil.which(exe):
                    continue
                e.installed, e.executable = True, e.commands["Linux"][0]
                if any(exe == shlex.split(b.executable or " ")[0] for b in self.entries.values() if b.executable):
                    continue  # already represented by a built-in entry
                self.entries[e.id] = e

    def list(self, installed_only: bool = False) -> list[AppEntry]:
        return [e for e in self.entries.values() if e.installed or not installed_only]

    def resolve(self, query: str) -> AppEntry | None:
        q = _norm(query)
        for e in self.entries.values():
            if not e.installed:
                continue
            names = [_norm(e.id), _norm(e.name), *(_norm(a) for a in e.aliases)]
            if e.executable:
                names.append(_norm(os.path.basename(shlex.split(e.executable)[0])))
            if q in names:
                return e
        return None

    def suggestions(self, query: str, n: int = 5) -> list[str]:
        names = {e.name: e for e in self.list(installed_only=True)}
        keys = list(names) + [a for e in self.list(True) for a in e.aliases]
        return difflib.get_close_matches(query, keys, n=n, cutoff=0.4) or sorted(names)[:n]

    def trusted(self, entry: AppEntry) -> bool:
        exe = os.path.basename(shlex.split(entry.executable or entry.id)[0])
        return bool({_norm(entry.id), _norm(entry.name), _norm(exe), *(_norm(a) for a in entry.aliases)} & self.allowlist)

    def category_of_process(self, process_name: str) -> str:
        p = (process_name or "").lower()
        if p in TERMINAL_PROCESSES:
            return "terminal"
        for e in self.entries.values():
            if p and p in {n.lower() for n in e.process_names}:
                return e.category
        return "other"
