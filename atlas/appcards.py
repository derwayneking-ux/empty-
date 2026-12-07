"""App knowledge cards: short, checked notes on how common Windows apps work (keyboard shortcuts, where things are,
traps to avoid), so Atlas drives an app the quick, reliable way instead of guessing at menus.

The operator gets the cards for the apps a task names, and the AI can look one up with app_tips.
"""

from __future__ import annotations

import re

from .security import Risk
from .tools import Tool, ToolResult, _obj

CARDS: dict[str, dict] = {
    "windows": {"names": ["windows", "desktop", "pc", "computer"], "card": (
        "Windows: Win+D shows the desktop; Win+E opens File Explorer; Win+I opens Settings; Win+L locks; "
        "Alt+Tab switches windows; Win+Left/Right snaps a window to half the screen, Win+Up maximizes; Win+V is "
        "clipboard history; Win+Shift+S takes a screen snip; Win+H starts voice typing; Win+. opens emoji; "
        "Ctrl+Shift+Esc opens Task Manager; Win+X opens the quick menu (Device Manager, Terminal, Disk Management).")},
    "notepad": {"names": ["notepad"], "card": (
        "Notepad: Ctrl+S save, Ctrl+Shift+S save as, Ctrl+F find, Ctrl+H replace, Ctrl+G go to line, Ctrl+A select "
        "all, F5 inserts the time and date. On Windows 11 it has tabs: Ctrl+N new tab, Ctrl+W close tab. Plain text "
        "only (no bold); to write a .md or .csv, type the name with its ending in Save as and choose All files.")},
    "word": {"names": ["word", "winword", "docx"], "card": (
        "Word: Ctrl+N new document, Ctrl+O open, Ctrl+S save, F12 save as, Ctrl+P print; Ctrl+B/I/U bold, italic, "
        "underline; Ctrl+L/E/R/J align left, centre, right, justify; Ctrl+Alt+1/2/3 Heading 1/2/3; Ctrl+Enter page "
        "break; Ctrl+K link; Ctrl+H find and replace; F7 spelling and grammar; Ctrl+Z undo. Atlas's doc_word tool "
        "writes a .docx directly and is quicker and safer than typing into Word.")},
    "excel": {"names": ["excel", "xlsx", "spreadsheet", "workbook"], "card": (
        "Excel: F2 edits the active cell; Alt+= inserts AutoSum; Ctrl+T makes a table; Ctrl+Shift+L turns filters "
        "on or off; Ctrl+arrow jumps to the edge of the data; Ctrl+Space selects the column, Shift+Space the row; "
        "Ctrl+D fills down; Ctrl+; enters today's date; F4 switches a reference between relative and absolute ($A$1); "
        "Ctrl+1 opens Format Cells; Ctrl+Page Down/Up moves between sheets, Shift+F11 adds a sheet; F12 save as. "
        "Atlas's doc_sheet tool writes an .xlsx (with formulas) directly.")},
    "powerpoint": {"names": ["powerpoint", "pptx", "slides", "presentation", "deck"], "card": (
        "PowerPoint: Ctrl+M new slide; F5 starts the show from the beginning, Shift+F5 from the current slide; Esc "
        "ends it; B or W blanks the screen black or white during a show; Ctrl+D duplicates the selected object; "
        "Ctrl+S save, F12 save as. Atlas's doc_slides tool makes a .pptx directly.")},
    "outlook": {"names": ["outlook"], "card": (
        "Outlook (classic): Ctrl+1 Mail, Ctrl+2 Calendar, Ctrl+3 People; Ctrl+N new item in the current view, "
        "Ctrl+Shift+M new message from anywhere; Ctrl+R reply, Ctrl+Shift+R reply all; Ctrl+E search. Trap: in "
        "Outlook Ctrl+F is FORWARD, not find (F4 finds text in an open message). Ctrl+Enter sends, so never press it "
        "unless the user approved sending.")},
    "browser": {"names": ["edge", "chrome", "firefox", "browser", "brave", "opera", "website", "web page", "tab", "tabs"],
                "card": (
        "Web browsers (Edge, Chrome, Firefox): Ctrl+L goes to the address bar; Ctrl+T new tab, Ctrl+W closes the "
        "tab, Ctrl+Shift+T reopens the last closed tab; Ctrl+Tab next tab, Ctrl+1 to Ctrl+8 a tab by number, Ctrl+9 "
        "the last tab; Ctrl+F find on the page; F5 reload; Alt+Left back; Ctrl+D bookmark; Ctrl+H history; Ctrl+J "
        "downloads; Ctrl+P print or save as PDF; Ctrl+Plus/Minus/0 zoom. Private window: Ctrl+Shift+N in Edge and "
        "Chrome, Ctrl+Shift+P in Firefox. Atlas's browser_tabs tools list and switch tabs without the keyboard.")},
    "explorer": {"names": ["file explorer", "explorer", "folder", "folders"], "card": (
        "File Explorer: Win+E opens it; Ctrl+L or Alt+D goes to the address bar (type a path and press Enter); "
        "Ctrl+Shift+N new folder; F2 rename; Ctrl+F or F3 search; Alt+Up goes to the parent folder; Alt+Enter shows "
        "properties; Delete sends to the Recycle Bin. Trap: Shift+Delete deletes for good, never use it. Atlas's "
        "file tools (files_move, files_list) are safer for work inside Atlas's folder and can be undone.")},
    "settings": {"names": ["settings", "wi-fi", "wifi", "bluetooth", "display", "brightness", "sound", "default app",
                           "windows update", "notifications", "printer"], "card": (
        "Windows Settings: Win+I opens it. Pages open directly with the settings_open tool or ms-settings: "
        "addresses: display, sound, network-wifi, bluetooth, windowsupdate, appsfeatures (installed apps), "
        "defaultapps, notifications, powersleep, storagesense, printers, dateandtime, regionlanguage, speech, "
        "privacy-webcam, privacy-microphone, personalization-background.")},
    "taskmanager": {"names": ["task manager"], "card": (
        "Task Manager: Ctrl+Shift+Esc opens it. Processes lists apps with their CPU and memory; End task closes one "
        "(unsaved work is lost); Startup apps turns off programs that start with Windows. Atlas's apps_not_responding "
        "and app_end tools do this more safely (asking the app to close first).")},
    "paint": {"names": ["paint", "mspaint"], "card": (
        "Paint: Ctrl+W resize and skew; Ctrl+E image properties (size in pixels); Ctrl+Shift+X crop to the "
        "selection; Ctrl+S save, F12 save as (PNG keeps text sharp, JPEG is smaller for photos).")},
    "teams": {"names": ["teams"], "card": (
        "Microsoft Teams: Ctrl+Shift+M mutes or unmutes; Ctrl+Shift+O turns the camera on or off; Ctrl+Shift+K "
        "raises or lowers your hand; Ctrl+Shift+H leaves the call; Ctrl+Shift+A accepts an audio call, Ctrl+Shift+D "
        "declines; Ctrl+E goes to search. Never join, leave or speak in a call without the user asking.")},
    "calculator": {"names": ["calculator", "calc"], "card": (
        "Calculator: Alt+1 Standard, Alt+2 Scientific, Alt+3 Graphing, Alt+4 Programmer, Alt+5 Date calculation; "
        "Esc clears. Atlas's calculate tool is exact and needs no window.")},
    "snipping": {"names": ["snipping tool", "snip", "screenshot", "screen shot"], "card": (
        "Screenshots: Win+Shift+S snips part of the screen to the clipboard; Win+PrtScn saves the whole screen to "
        "Pictures\\Screenshots. Atlas's screen_capture tool takes one directly.")},
}


def cards_for(text: str, limit: int = 3) -> list[str]:
    """The cards for the apps a text names (by whole word or phrase), most specific first."""
    low = text.lower()
    hits = []
    for key, c in CARDS.items():
        if key == "windows":
            continue
        if any(re.search(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", low) for n in c["names"]):
            hits.append(c["card"])
    return hits[:limit]


def build_appcard_tools() -> dict[str, Tool]:
    async def tips(a):
        app = str(a.get("app") or "").strip()
        found = cards_for(app, limit=2) or ([CARDS[app.lower()]["card"]] if app.lower() in CARDS else [])
        if not found:
            return ToolResult(True, "No card for that app yet. Cards: " + ", ".join(sorted(CARDS)) + ".")
        return ToolResult(True, "\n\n".join(found))

    return {
        "app_tips": Tool("app_tips", "How a common Windows app works: keyboard shortcuts, where things are, and traps to "
                         "avoid (Windows, Notepad, Word, Excel, PowerPoint, Outlook, browsers, File Explorer, Settings, "
                         "Task Manager, Paint, Teams, Calculator, screenshots).",
                         _obj({"app": {"type": "string"}}, ["app"]), lambda a: Risk.READ, tips),
    }
