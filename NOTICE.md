# Notices

- **Caveman** by Julius Brussee (Apache-2.0, https://github.com/JuliusBrussee/caveman). Atlas's Terse and Ultra
  terse talk styles are adapted from its caveman and ultracave skills. "Caveman" is a trademark of Julius Brussee.
- **openclaw-mcp** 2.0.0 by Tomas Grasl (MIT, https://github.com/freema/openclaw-mcp). Not included in Atlas; the
  OpenClaw preset starts it with `npx -y openclaw-mcp@2.0.0`. Its source was reviewed: no shell or eval calls, no
  telemetry, no install scripts, and `npm audit` of its lockfile found no known vulnerabilities.
- OpenClaw's MCP settings format (`mcp.servers`, `enabled`, `connectionTimeoutMs`, `requestTimeoutMs`,
  `toolFilter`) and its `mcp add` / `mcp doctor --probe` commands are what Atlas's MCP settings and `atlas-cli mcp`
  follow.
- Python packages used at run time: FastAPI, Uvicorn, httpx, Pydantic (MIT/BSD) and the Anthropic Python SDK (MIT).
