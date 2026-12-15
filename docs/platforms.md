# Atlas on Mac and Linux later

Atlas is built for Windows first, but the Windows-only parts sit behind small, separate pieces, so another system only
needs new versions of those pieces. Everything else (the window, chat, AI brains, memory, missions, documents, research,
calendar, MCP servers, backups) is plain Python and web code that already runs on Mac and Linux: the test suite runs on
Linux on every build.

On a system other than Windows, every Windows-only feature says so plainly ("… works on Windows only") instead of
crashing; `tests/test_platforms.py` calls all of Atlas's tools on Linux on every build to keep it that way.

## The Windows-only pieces, and what a Mac or Linux version needs

| Piece | File | Windows uses | Mac | Linux |
|---|---|---|---|---|
| Windows, apps, keyboard and mouse | `computer.py` | user32 (window list, focus, layouts, frozen apps) | Accessibility API (AppleScript / `osascript`) | `wmctrl`, `xdotool` (X11); limited on Wayland |
| Buttons, menus and fields by name | `uia.py` | UI Automation (comtypes) | AX API (`pyobjc`) | AT-SPI (`pyatspi`) |
| Voices and audiobooks | `audiobook.py`, `dubbing.py` | SAPI (System.Speech) | `say` command | `espeak-ng` or Piper |
| Offline speech-to-text and captions | `stt.py` | Windows speech recogniser | Whisper (whisper.cpp) | Whisper (whisper.cpp) |
| Text in pictures (OCR) | `ocr.py` | Windows.Media.Ocr | Vision framework | Tesseract |
| Clipboard history | `clipboard.py` | Win32 clipboard | `NSPasteboard` | `wl-paste` / `xclip` |
| Installing programs | `software.py` | winget | Homebrew | apt / dnf / flatpak |
| Restore points | `restore.py` | Checkpoint-Computer | Time Machine local snapshot | Timeshift / Btrfs snapshot |
| Tray icon | `tray.py` | pystray (Win32) | pystray (AppKit) | pystray (AppIndicator) |
| Installer and updates | `packaging/atlas.iss`, `updater.py` | Inno Setup, PowerShell helper | a `.dmg` / `.pkg` | AppImage or `.deb` |
| Data and documents folders | `config.py`, `builtin.py` | Known Folders (Documents) | `~/Documents` | XDG user dirs |
| Start-up, single copy, window | `launcher.py` | Edge app window, msvcrt lock | Chrome/Edge app window, fcntl lock (works now) | same (works now) |

Already working on Mac and Linux today: the single-copy lock, the app window (Edge or Chrome in app mode), offline
mode, the local AI (Ollama), the knowledge library, video editing (ffmpeg), music under narration, translation,
the notes app, sync folders and repair.
