# Third-party projects combined into Atlas

`sources.json` is the record of every project that went into Atlas: where it came from, its licence, how it is used and,
for uploaded zips and packages, the SHA-256 that was checked.

| Project | Licence | How Atlas uses it | Source |
|---|---|---|---|
| Atlas (Enhanced source, 2 Dec 2026) | LicenseRef-Owner | The Atlas app itself | uploaded zip |
| Atlas (source-latest) | LicenseRef-Owner | Older Atlas copy, replaced by the base | uploaded zip |
| JARVIS-OpenAI-Voice-Assistant | MIT | Ideas only, no code copied | https://github.com/batuhanerenler/JARVIS-OpenAI-Voice-Assistant |
| JARVIS-1 (CraftJarvis) | NOASSERTION | Ideas only, no code copied | https://github.com/CraftJarvis/JARVIS-1 |
| open-jarvis (Android agent) | MIT | Ideas only, no code copied | https://github.com/tokenarc/open-jarvis |
| OpenJarvis | Apache-2.0 | Ideas only, no code copied | https://github.com/open-jarvis/OpenJarvis |
| superpowers | MIT | Copied into Atlas with its licence | https://github.com/obra/superpowers |
| caveman | Apache-2.0 | Copied into Atlas with its licence | https://github.com/JuliusBrussee/caveman |
| awesome-game-development-tools | CC0-1.0 | Data turned into Atlas catalogues | https://github.com/devanasolver/awesome-game-development-tools |
| awesome-GameDev-tool | CC0-1.0 | Data turned into Atlas catalogues | https://github.com/GameDev-Toolkit/awesome-GameDev-tool |
| GameDevMind-EN (Game Development Technology Map) | MIT | Data turned into Atlas catalogues | https://github.com/gonglei007/GameDevMind-EN |
| Game Framework (Unity, EllanJiang) | MIT | Linked and summarised, not included | https://github.com/EllanJiang/GameFramework |
| Game Framework (Unity, Flip Web Apps) | LicenseRef-FlipWebApps | Linked and summarised, not included | https://github.com/FlipWebApps/GameFramework |
| SFML Game Development (book source) | LicenseRef-SFML-Book | Linked and summarised, not included | https://github.com/SFML/SFML-Game-Development-Book |
| unreal-engine-mcp (Flopperam) | MIT | Atlas talks to it; you install it yourself | https://github.com/flopperam/unreal-engine-mcp |
| EngineWire / Unreal_mcp | MIT | Atlas talks to it; you install it yourself | https://github.com/ChiR24/Unreal_mcp |
| OpenClaw MCP (bridge to an OpenClaw gateway) | MIT | Started by the OpenClaw preset (npx downloads it) | https://github.com/freema/openclaw-mcp (npm openclaw-mcp@2.0.0) |
| Blender For Unreal Engine (add-on) | GPL-3.0-only | Linked and summarised, not included | https://github.com/xavier150/Blender-For-UnrealEngine-Addons |

## Getting the full upstream projects

Atlas builds and runs without any of them: what it uses is already in `core/atlas_core/data/`. To get the full projects
(for example the Unreal plugins for your Unreal project) into `third_party/src/` (git-ignored):

```
python third_party/install.py --list
python third_party/install.py                         # clone from GitHub
python third_party/install.py --from-zips ~/Downloads # unpack the zips you uploaded; each sha256 must match
```

Zips are unpacked safely: absolute paths, `..` and links inside an archive are refused.

## Licences

- Copied in with their licence files: Superpowers (MIT, `core/atlas_core/data/skills/superpowers/LICENSE`) and Caveman
  (Apache-2.0, `core/atlas_core/data/skills/caveman/LICENSE` and `NOTICE`).
- Data: the two awesome-lists are CC0-1.0; GameDevMind is MIT (Copyright (c) 2022 Gong Lei). Each catalogue file names
  its source.
- Not included because their licence limits reuse: Blender For Unreal Engine (GPL-3.0), the SFML book code
  (non-commercial), Flip Web Apps' Game Framework, and JARVIS-1 (no licence). Atlas links to them and summarises them.
- openclaw-mcp (MIT, by Tomas Grasl) is not copied into Atlas. The OpenClaw preset runs `npx -y openclaw-mcp@2.0.0`,
  which downloads it from npm the first time. See `NOTICE.md`.
