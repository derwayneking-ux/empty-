# Notices

Atlas includes or uses the following third-party work.

## Superpowers
Copyright (c) Jesse Vincent. MIT License. https://github.com/obra/superpowers
Skill files in `core/atlas_core/data/skills/superpowers/`; full licence text in `LICENSE` there.

## Caveman
Copyright (c) Julius Brussee. Apache License 2.0. https://github.com/JuliusBrussee/caveman
Skill files in `core/atlas_core/data/skills/caveman/`; licence and notice in `LICENSE` and `NOTICE` there. Atlas's
"Terse" and "Ultra terse" talk styles are adapted from the caveman and ultracave skills.

## awesome-game-development-tools and awesome-GameDev-tool
CC0-1.0 (public domain dedication). Used as the source of the game-dev tool finder catalogue.

## GameDevMind-EN (Game Development Technology Map)
Copyright (c) 2022 Gong Lei. MIT License. https://github.com/gonglei007/GameDevMind-EN
Used as the source of the technology map.

## Unreal bridges
unreal-engine-mcp (Flopperam, MIT) and EngineWire / Unreal_mcp (ChiR24, MIT). Not included: Atlas talks to these
plugins when you install them in your Unreal project.

## openclaw-mcp 2.0.0
Copyright (c) Tomas Grasl. MIT License. https://www.npmjs.com/package/openclaw-mcp
Not included in Atlas. The OpenClaw preset starts it with `npx -y openclaw-mcp@2.0.0`, which downloads it from npm on
first use. Its source (the uploaded `openclaw-mcp-main.zip`, SHA-256 in `sources.json`) was reviewed: no shell or
`eval` calls, no telemetry, no install scripts, and `npm audit` of its lockfile found no known vulnerabilities. npx
resolves its dependencies within their declared version ranges, not from that lockfile.
