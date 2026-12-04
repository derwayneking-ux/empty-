"""Learn guides for the game-development projects Atlas was combined with.

Each guide says what the project is, what it is good for, how to set it up and where its licence allows it to be used.
The text is Atlas's own summary of each project's README and source tree (none of their code ships with Atlas; the
installer in third_party/ fetches the projects for anyone who wants them).
"""

from __future__ import annotations

import re
from typing import Any

GUIDES: list[dict[str, Any]] = [
    {
        "id": "unreal-enginewire",
        "title": "Drive the Unreal Editor with EngineWire (Atlas connects over MCP)",
        "kind": "bridge",
        "keywords": "unreal engine editor mcp enginewire level actor blueprint spawn ue5",
        "source": "https://github.com/ChiR24/Unreal_mcp",
        "license": "MIT",
        "summary": "An Unreal Editor plugin (Unreal Engine 5.0 to 5.8) that serves one MCP tool, 'unreal', with over 400 "
                   "editor capabilities: actors, assets, levels, materials, Blueprints, sequencer, screenshots and more. "
                   "Atlas talks to it directly over HTTP on this computer, so nothing else needs installing.",
        "sections": [
            ("Install the plugin", [
                "Easiest: get EngineWire on Fab, then in the Epic Games Launcher open Unreal Engine > Library > Fab Library "
                "and click Install to Engine for your engine version.",
                "Or from source: copy the plugin folder to <YourProject>/Plugins/EngineWire/ and open the project so "
                "Unreal builds it (a Blueprint-only project needs the Fab build or the prebuilt binaries).",
                "Open the project, enable EngineWire in Edit > Plugins and restart the editor.",
                "The status bar should read 'MCP :3000'. If it reads 'MCP off', turn on Enable Native MCP Server in "
                "Edit > Project Settings > Plugins > EngineWire and restart once more.",
            ]),
            ("Connect Atlas", [
                "In Atlas, open GameDev > Unreal and enter your project folder (the one with the .uproject file).",
                "Atlas reads the capability token from <Project>/Saved/MCP/capability-token and the port from "
                "Saved/MCP/endpoint.json when the editor writes one. The token never leaves this computer.",
                "Ask Atlas: 'is Unreal connected?', 'find how to spawn an actor in Unreal', 'list the actors in the level'.",
            ]),
            ("How Atlas uses it", [
                "unreal_find searches the capabilities (EngineWire's 'search'), unreal_describe shows one capability's exact "
                "parameters, and unreal_run executes it.",
                "Every change goes through Atlas's approvals. Capabilities that delete or need EngineWire's consent are "
                "treated as destructive, so Atlas always asks you first, whatever the autonomy level.",
            ]),
            ("Security", [
                "The plugin only listens on 127.0.0.1. Treat the capability token like a password; delete the file and "
                "restart the editor to make a new one.",
                "Atlas sends the token only to the address in endpoint.json while the editor process that wrote it is "
                "still running, so a port reused by another program never gets it.",
            ]),
        ],
        "links": [("Quick start", "https://github.com/ChiR24/Unreal_mcp/wiki/Quick-Start"),
                  ("Using the gateway", "https://github.com/ChiR24/Unreal_mcp/wiki/Using-the-Gateway")],
    },
    {
        "id": "unreal-flopperam",
        "title": "Build scenes and Blueprints with the UnrealMCP plugin (Flopperam)",
        "kind": "bridge",
        "keywords": "unreal engine editor flopperam unrealmcp blueprint actor spawn material physics ue5 55557",
        "source": "https://github.com/flopperam/unreal-engine-mcp",
        "license": "MIT",
        "summary": "An open-source C++ editor plugin (Unreal Engine 5.5 and later) that takes simple JSON commands on "
                   "127.0.0.1:55557: list, find, spawn, move and delete actors; create Blueprints with components, "
                   "physics and materials; and edit Blueprint graphs (nodes, pins, variables, functions). Atlas speaks "
                   "this protocol itself, so the project's Python server is not needed.",
        "sections": [
            ("Install the plugin", [
                "Copy the UnrealMCP folder from the project into <YourProject>/Plugins/ (or into the engine's "
                "Engine/Plugins folder to use it in every project).",
                "Open the project, enable UnrealMCP in Edit > Plugins and restart the editor. Unreal builds the plugin; "
                "a project needs C++ build tools for that (on macOS see the project's LOCAL_SETUP.md).",
                "With the editor open the plugin listens on 127.0.0.1:55557.",
            ]),
            ("Use it from Atlas", [
                "Ask 'is Unreal connected?' (Atlas sends the plugin's ping).",
                "Ask for scene work in plain words: 'spawn a point light called KeyLight 300 units up', "
                "'make a Blueprint BP_Crate with a cube mesh and physics', 'what is in BP_Player's event graph?'.",
                "unreal_run lists every command with its parameters. Reading is allowed straight away; changes ask first "
                "in Copilot mode, and deletes always ask.",
            ]),
            ("Limits", [
                "The plugin reads each command in one 8 KB read, so Atlas refuses commands bigger than that.",
                "It serves one client at a time: close other tools that hold its connection open.",
                "The project's hosted 'Flop MCP' is a different, paid product with its own plugin; add it under "
                "GameDev > MCP servers if you use it.",
            ]),
        ],
        "links": [("Local setup", "https://github.com/flopperam/unreal-engine-mcp/blob/main/LOCAL_SETUP.md")],
    },
    {
        "id": "blender-to-unreal",
        "title": "Send Blender models and animations to Unreal (Blender for Unreal Engine add-on)",
        "kind": "addon",
        "keywords": "blender unreal export fbx static skeletal mesh animation collision socket lod camera sequencer addon",
        "source": "https://github.com/xavier150/Blender-For-UnrealEngine-Addons",
        "license": "GPL-3.0 (installed into Blender separately; Atlas does not include it)",
        "summary": "A Blender add-on (Blender 2.8 and later; Unreal Engine 4.26 and 5) that batch-exports a scene's assets "
                   "into an Unreal-ready folder tree: static and skeletal meshes, animations (actions and NLA), Alembic, "
                   "collisions, sockets, LODs, splines and cameras. It checks for common mistakes first and writes a "
                   "Python script that imports everything into Unreal in one go.",
        "sections": [
            ("Install", [
                "Download the release zip from the project's Releases page (do not unzip it).",
                "In Blender: Edit > Preferences > Add-ons (Get Extensions on Blender 4.2 and later) > Install from Disk, "
                "pick the zip and tick the add-on.",
                "The panel appears in the 3D view's sidebar (press N), on the 'Unreal Engine' tab.",
            ]),
            ("A first export", [
                "Mark each object to export, choose static or skeletal mesh, and set the export folder.",
                "Run the checker, fix what it reports (scale, rotation, missing UVs or armature roots), then Export.",
                "In Unreal, run the generated import script (Tools > Execute Python Script) to bring everything in with "
                "the right settings.",
            ]),
            ("Good to know", [
                "Collisions are named meshes (UCX_, UBX_, USP_ prefixes) and sockets are empties; the wiki covers both.",
                "Apply scale and keep the unit scale at 0.01 for skeletal meshes when matching the UE Mannequin.",
            ]),
        ],
        "links": [("Wiki", "https://github.com/xavier150/Blender-For-UnrealEngine-Addons/wiki"),
                  ("Install guide", "https://github.com/xavier150/Blender-For-UnrealEngine-Addons/wiki/Download-And-Installation")],
    },
    {
        "id": "gameframework-ellanjiang",
        "title": "Game Framework for Unity (Ellan Jiang): 19 core modules",
        "kind": "framework",
        "keywords": "unity c# framework modules fsm procedure entity ui resource object pool event localization network data table",
        "source": "https://github.com/EllanJiang/GameFramework",
        "license": "MIT",
        "summary": "A C# framework for Unity that wraps the systems most games need into modules with one consistent "
                   "lifecycle. It is a good model for structuring a larger Unity game.",
        "sections": [
            ("The modules", [
                "Config: read-only global settings (starting speed, default volume).",
                "Data Node: runtime data kept in a tree of named nodes.",
                "Data Table: game data from spreadsheets in a format you define.",
                "Debugger: an in-game window with logs and stats in the editor and development builds; add your own panels.",
                "Download: background downloads with resume and several downloaders at once.",
                "Entity: everything spawned in the world, in groups; show, hide and attach (a weapon to a hand); reuse "
                "instead of destroy.",
                "Event: fire and listen for game events, so modules do not call each other directly.",
                "File System: a virtual file system that packs many small files and can read parts of a file.",
                "FSM: finite state machines for AI and game logic.",
                "Localization: per-language text and assets.",
                "Network: TCP socket connections (IPv4 and IPv6), several servers at once, custom packet handlers.",
                "Object Pool: reuse objects instead of creating and destroying them.",
                "Procedure: one state machine for the whole game's life (check resources, update, log in, play).",
                "Resource: asynchronous loading of every asset, with an update and version system.",
                "Scene: load and unload several scenes at once.",
                "Setting: player preferences in key-value form (PlayerPrefs or a file).",
                "Sound: sounds and sound groups, 2D or 3D, optionally following an entity.",
                "UI: forms and form groups with depth, pausing and reuse; works with uGUI or other UI kits.",
                "Web Request: HTTP GET and POST with several requests at once.",
            ]),
            ("Use it", [
                "This repository is the engine-independent core (open GameFramework.sln). In Unity you use it through the "
                "author's UnityGameFramework package; the StarForce sample game shows a complete project built on it.",
                "Fetch the source with: python third_party/install.py --only gameframework-ellanjiang",
                "Documentation (in Chinese) is at gameframework.cn.",
            ]),
        ],
        "links": [("Homepage", "https://gameframework.cn/")],
    },
    {
        "id": "gameframework-flipwebapps",
        "title": "Game Framework for Unity (Flip Web Apps): menus, levels, scores and more with little code",
        "kind": "framework",
        "keywords": "unity c# framework menus levels worlds characters scores unlock in-app purchase ads localisation dialogs",
        "source": "https://github.com/FlipWebApps/GameFramework",
        "license": "Flip Web Apps licence: free to use inside your games; the framework itself may not be redistributed",
        "summary": "A Unity framework with a GameManager and ready-made pieces for the structure most small games need, "
                   "so a game can be set up with very little code.",
        "sections": [
            ("What it gives you", [
                "A GameManager plus worlds, levels, characters and other game items, with the menus to pick them.",
                "Scores, progress and unlockable items; custom counters.",
                "Dialogs (settings, game over), localisation, a messaging system, debugging helpers and secured prefs.",
                "Hooks for in-app purchases, adverts, a 'free prize' and social sharing.",
                "Helper components for animation, UI and audio, and a demo scene (_Demo).",
            ]),
            ("Use it", [
                "Its author ships stable versions on the Unity Asset Store (free version and a paid extras bundle); the "
                "repository's main branch is marked experimental.",
                "Or fetch the source (python third_party/install.py --only gameframework-flipwebapps) and copy the folder "
                "into your project's Assets folder.",
                "It dates from the Unity 5 and 2017 era, so expect to fix API changes on a current Unity version.",
            ]),
        ],
        "links": [("Documentation", "http://www.flipwebapps.com/game-framework/")],
    },
    {
        "id": "sfml-book",
        "title": "SFML Game Development (book code): a C++ 2D game built chapter by chapter",
        "kind": "book",
        "keywords": "sfml c++ cpp 2d game loop scene graph states menus particles shaders audio network multiplayer cmake book",
        "source": "https://github.com/SFML/SFML-Game-Development-Book",
        "license": "Code: zlib-style licence that excludes commercial use. Art and sound: CC BY-NC-SA 3.0. Fine for learning.",
        "summary": "The code for the book 'SFML Game Development' (Moreira, Hansson and Haller, 2013). Each chapter folder "
                   "adds one layer to a top-down shooter, so you can read how a small engine grows.",
        "sections": [
            ("The chapters", [
                "1 Intro: a window, the game loop and a fixed time step.",
                "2 Resources: one holder that loads textures, fonts and sounds by ID and frees them safely.",
                "3 World: a scene graph (scene nodes, sprite nodes), entities and a scrolling world with layers.",
                "4 Input: commands and a command queue; the player maps keys to actions (events and real-time input).",
                "5 States: a state stack (title, menu, game, pause, loading) inside an Application class.",
                "6 Menus: GUI components (container, button, label) and a settings screen for key bindings.",
                "7 Gameplay: data tables, enemies with patterns, projectiles, pickups, collisions and game over.",
                "8 Graphics: sprite animation, particle systems and post effects (a bloom shader).",
                "9 Audio: a music player, sound effects and positional sound in the scene graph.",
                "10 Network: client-server multiplayer (game server, network nodes, a multiplayer game state).",
            ]),
            ("Build it", [
                "Install CMake and SFML 2 (2.6 works; SFML 3 changed the API, so the book's code needs SFML 2).",
                "Fetch the code: python third_party/install.py --only sfml-book",
                "cmake -S third_party/src/sfml-book -B build -DSFML_ROOT=<path to SFML> then "
                "cmake --build build --target install. Each chapter becomes its own program.",
            ]),
        ],
        "links": [("SFML", "https://www.sfml-dev.org/")],
    },
    {
        "id": "gamedevmind",
        "title": "Game development technology map (GameDevMind)",
        "kind": "map",
        "keywords": "roadmap map topics skills learn career client server engine graphics tools production",
        "source": "https://github.com/gonglei007/GameDevMind-EN",
        "license": "MIT",
        "summary": "Gong Lei's mind maps of the skills behind making games: client and server technology, engines and "
                   "graphics, tools, production and management. Atlas ships them as one searchable map of 448 topics.",
        "sections": [
            ("Use it", [
                "Ask 'show the game dev map', 'what should I learn for multiplayer servers?' or 'map: rendering'.",
                "The GameDev page shows the map as an outline you can open topic by topic.",
            ]),
        ],
        "links": [],
    },
    {
        "id": "tool-finder",
        "title": "Find game-dev tools (1,039 engines, editors and services)",
        "kind": "data",
        "keywords": "tools engines editors sprite pixel art audio sfx music level editor tilemap shader free open source",
        "source": "https://github.com/GameDev-Toolkit/awesome-GameDev-tool",
        "license": "CC0-1.0 (both lists)",
        "summary": "Two public-domain lists merged: awesome-GameDev-tool (24 sections tagged open source, free, freemium, "
                   "paid, browser and AI) and awesome-game-development-tools (repositories with licences and last-commit "
                   "dates).",
        "sections": [
            ("Use it", [
                "Ask 'free pixel art editors', 'open-source level editors', 'tools for game audio in the browser'.",
                "The GameDev page has the same finder with category and tag filters.",
            ]),
        ],
        "links": [("Second list", "https://github.com/devanasolver/awesome-game-development-tools")],
    },
]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", text.lower()))


def find_guide(topic: str) -> dict[str, Any] | None:
    t = topic.strip().lower()
    for g in GUIDES:
        if t == g["id"]:
            return g
    want = _words(t)
    best, score = None, 0.0
    for g in GUIDES:
        s = 3 * len(want & _words(g["title"])) + 2 * len(want & _words(g["keywords"])) + len(want & _words(g["summary"]))
        if s > score:
            best, score = g, s
    return best


def index() -> list[dict[str, str]]:
    return [{"id": g["id"], "title": g["title"], "kind": g["kind"], "summary": g["summary"]} for g in GUIDES]


def render(g: dict[str, Any]) -> str:
    out = [g["title"], g["summary"], f"Source: {g['source']} (licence: {g['license']})"]
    for heading, items in g["sections"]:
        out.append(f"\n{heading}:")
        out += [f"- {line}" for line in items]
    if g.get("links"):
        out.append("\nMore: " + "; ".join(f"{name} <{url}>" for name, url in g["links"]))
    return "\n".join(out)


def public(g: dict[str, Any]) -> dict[str, Any]:
    """For the desktop page."""
    return {"id": g["id"], "title": g["title"], "kind": g["kind"], "summary": g["summary"], "source": g["source"],
            "license": g["license"], "sections": [{"title": h, "items": list(i)} for h, i in g["sections"]],
            "links": [{"name": n, "url": u} for n, u in g.get("links", [])]}
