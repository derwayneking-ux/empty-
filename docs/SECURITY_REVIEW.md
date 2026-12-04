# Security and privacy review: combined Atlas (4 Dec 2026)

Scope: everything added when the uploaded projects were combined into Atlas: MCP client and `atlas mcp` command,
OpenClaw preset, skill packs, talk styles, game-dev catalogues and crafting planner, Unreal bridges, Prompt library,
the new API routes and desktop pages, and the desktop build dependencies.

## Fixed

| # | Problem | Impact | Fix | Test |
|---|---|---|---|---|
| 1 | Local MCP servers inherited Atlas's whole environment | Every API key in Atlas's environment (Groq, Anthropic, …) was readable by any local MCP server program | Local servers start with an allow-list environment (`mcp._SAFE_ENV`: HOME, PATH, temp folders, proxy settings, …) plus only the variables configured for that server | `test_mcp.py::test_local_servers_do_not_get_atlas_keys` |
| 2 | A server's error text reached the model unwrapped | Prompt injection through an error message | Server errors are wrapped as untrusted content like tool results | `test_server_errors_reach_the_model_as_untrusted` |
| 3 | No size limit on HTTP MCP answers; an SSE stream could hang | Memory exhaustion; a stuck task | JSON answers capped at 8 MB; SSE read line by line and returns as soon as the matching answer arrives; time limits on connect and on each request | `test_http_answer_size_is_capped`, `test_sse_answer_is_taken_as_soon_as_it_arrives` |
| 4 | `mcp_servers.json` written with default permissions | Tokens in server headers or env readable by other local users | Written 0600 through a temporary file and `os.replace` | `test_server_file_is_private` |
| 5 | The untrusted-content wrapper could be closed early | Text after a forged `</untrusted_content>` (any spacing or case), or a crafted source label, would read as trusted | Any spelling of the closing tag is defused; quotes, angle brackets and control characters removed from the label | `test_untrusted_wrapper_cannot_be_closed_early` |
| 6 | EngineWire code-running actions (python, console, exec, build, package, launch, …) were classed as CONTROL | In Autonomous mode they could run without asking | Classed as EXECUTE, which always asks | `test_unreal.py` EXECUTE cases |
| 7 | Skill folders could point elsewhere through links | A link named `SKILL.md` could read a private key; `/dev/zero` could hang the reader | Links and anything that is not a regular file inside the skills folder are refused; reads are capped | `test_skills.py` link and special-file tests |
| 8 | Invisible and bidirectional characters written literally in source (Trojan Source) | Code that reads differently from what runs | Replaced with `\u` escapes; a scan of the repository is clean | `test_skills.py` escape test |
| 9 | The Unreal project path could contain a line break | Extra settings lines injected into `atlas.env` | One line only (422 otherwise); `save_settings` also refuses line breaks | `test_api_more.py` newline test |
| 10 | Desktop build used vite 7.1.9 and vitest 3.2.4 with published advisories | Dev-server file disclosure while developing | vite 7.3.8, vitest 5.1.2; `npm audit`: 0 vulnerabilities | vitest 64/64 |

## Permission model for the new parts

- Every MCP tool call is EXTERNAL and always asks, in every autonomy mode. Listing a local server's tools starts its
  program, so it is EXECUTE (asks); listing a web server's tools is EXECUTE_SAFE.
- The per-server tool filter (`toolFilter.include` / `exclude`, OpenClaw's format) is enforced twice: hidden tools are
  not offered to the model, and a call to one is refused even if the model names it.
- A switched-off server is neither listed nor callable.
- The OpenClaw preset starts with only `openclaw_status`, `openclaw_instances` and `openclaw_chat`; every chat asks.
  Use an OpenClaw agent that only has the tools you want Atlas to reach.
- Skills are instructions only: they add no tools and change no approvals. Your own skills are checked for hidden text,
  instructions aimed at Atlas and risky commands; one that fails is given to the model as untrusted text.
- New API routes need the `x-atlas-client` header (403 otherwise), are behind the existing CORS and Host checks, and
  are not on the paired-phone allow list except the read-only Prompt library. Changes are written to the audit log.

## Checked and clean

- `pip-audit` of the core's dependencies: no known vulnerabilities.
- `bandit` on the new code: only low-severity notes and false positives.
- Secret scan of the repository: only test fixtures with fake values.
- Vendored skills (Superpowers, Caveman): no instructions to send data anywhere or to fetch and run code.
- openclaw-mcp source: no `child_process`, no `eval`, no telemetry, no install scripts; `npm audit` of its lockfile: 0.

## Remaining risks you should know

- The OpenClaw preset runs `npx -y openclaw-mcp@2.0.0`. The version is pinned, but npx picks its dependencies within
  their version ranges, not from its lockfile, so a later compromised dependency release could be installed. Install it
  once yourself (`npm i -g openclaw-mcp@2.0.0`) and point the server at that if you want it fixed.
- A local MCP server is a program running as you. The clean environment keeps Atlas's keys from it, but not your files.
  Only add servers you trust; Probe asks before starting one.
- An OpenClaw agent with shell access can do anything on the machine running OpenClaw. Atlas asks before each chat, but
  cannot limit what that agent does once asked.
- Not yet tried against real systems: a real MCP server, a real OpenClaw gateway, a real Unreal Editor (the bridges are
  tested only against simulated plugins).
