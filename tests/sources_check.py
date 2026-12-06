"""Atlas's outside sources and every backup, checked live: each source on its own (so a backup is known to work
before it is needed), then each chain the way Atlas uses it. Run by CI with the API survey.

    python tests/sources_check.py
"""

from __future__ import annotations

import asyncio
import sys

from atlas import sources
from atlas.tools import ToolError

CHAINS = [
    ("place names", sources.PLACES, {"place": "Kingston, Jamaica"}),
    ("weather", sources.WEATHER, {"lat": 17.997, "lon": -76.793}),
    ("currency", sources.CURRENCY, {"amount": 100, "frm": "USD", "to": "EUR"}),
    ("definitions", sources.DICTIONARY, {"word": "serendipity"}),
    ("encyclopedia", sources.ENCYCLOPEDIA, {"topic": "Ada Lovelace", "lang": "en"}),
    ("holidays", sources.HOLIDAYS, {"code": "GB", "year": 2026}),
    ("news", [sources._feed_source(n, u) for n, u in sources.FEEDS["top"]], {}),
]


async def main() -> int:
    down_sources, down_tools = 0, 0
    for what, chain, query in CHAINS:
        print(f"{what}:")
        for s in chain:
            sources._failed_at.clear()
            try:
                result, by = await sources.first_answer([s], **query)
                print(f"  ok   {by}: {str(result)[:110]!r}")
            except ToolError as exc:
                print(f"  FAIL {s.name}: {exc}")
                down_sources += 1
    print("\nThe tools, as Atlas uses them (the first source that answers):")
    sources._failed_at.clear()
    for name, call in [("weather", sources.weather("Kingston, Jamaica")), ("currency", sources.convert(100, "USD", "JMD")),
                       ("define", sources.define("serendipity")), ("encyclopedia", sources.encyclopedia("Bob Marley")),
                       ("holidays", sources.holidays("GB", 2026)), ("news", sources.news("world")),
                       ("status", sources.service_status("claude"))]:
        try:
            print(f"  ok   {name}: {(await call).splitlines()[0][:140]}")
        except ToolError as exc:
            print(f"  FAIL {name}: {exc}")
            down_tools += 1
    total = sum(len(c) for _, c, _ in CHAINS)
    print(f"\n{total - down_sources} of {total} sources answered live; {7 - down_tools} of 7 tools answered.")
    return 1 if down_tools else 0  # one source down is what backups are for; a whole tool down is a failure


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
