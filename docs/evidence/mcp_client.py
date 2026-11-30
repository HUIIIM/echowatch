"""Minimal MCP client for evidence: starts the EchoWatch MCP server
over stdio and calls all four tools once.

Usage (from the project root, with the mcp SDK installed):

    .venv/bin/python evidence/mcp_client.py

Writes evidence/mcp-run-2026-10-13.md next to this script.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "listen.db"
OUT = ROOT / "evidence" / "mcp-run-2026-10-13.md"

CALLS = [
    ("search_mentions", {"keyword": "AI", "limit": 5}),
    ("sentiment_trend", {"keyword": "AI", "days": 14}),
    ("hot_events", {"limit": 5}),
    ("generate_brief", {"keyword": "AI", "period": "7d"}),
]


def _result_payload(result):
    """Extract a python payload from a CallToolResult.

    Shapes seen in the wild (mcp 1.x/2.x): structured content (possibly
    wrapped as {"result": ...}), one JSON text block, or one text
    block per row for list results.
    """
    sc = getattr(result, "structured_content", None)
    if sc is None:
        sc = getattr(result, "structuredContent", None)
    if sc is not None:
        if isinstance(sc, dict) and set(sc) == {"result"}:
            return sc["result"]
        return sc
    texts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    parsed, all_json = [], True
    for t in texts:
        try:
            parsed.append(json.loads(t))
        except (ValueError, TypeError):
            all_json = False
            parsed.append(t)
    if not parsed:
        return None
    if len(parsed) == 1:
        return parsed[0]
    return parsed if all_json else "\n".join(str(p) for p in parsed)


async def main() -> None:
    env = dict(os.environ)
    env["ECHOWATCH_DB_PATH"] = str(DB)
    env["PYTHONPATH"] = str(ROOT)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "listen_mvp.mcp_server"],
        env=env,
        cwd=str(ROOT),
    )
    lines = [
        "# MCP run evidence \u2014 2026-10-13",
        "",
        f"- Server command: `{sys.executable} -m listen_mvp.mcp_server` (stdio)",
        f"- Store: `{DB}`",
        "- Client: this script (evidence/mcp_client.py), official mcp SDK",
        "",
    ]
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            lines += [f"## list_tools \u2192 {len(names)} tools", "",
                      ", ".join(f"`{n}`" for n in names), ""]
            for name, args in CALLS:
                result = await session.call_tool(name, args)
                payload = _result_payload(result)
                lines += [f"## {name}({json.dumps(args)})", ""]
                if isinstance(payload, list):
                    lines.append(f"- Returned: {len(payload)} rows")
                    for row in payload[:3]:
                        lines.append(f"- Sample: `{json.dumps(row, ensure_ascii=False)[:300]}`")
                elif isinstance(payload, str):
                    head = "\n".join(payload.splitlines()[:3])
                    lines.append(f"- Returned: {len(payload)} chars of markdown")
                    lines.append(f"- Head: `{head[:200]}`")
                    lines.append(
                        "- Footer present: "
                        + ("yes" if "Built by vertciti" in payload else "NO")
                    )
                else:
                    lines.append(f"- Returned: `{str(payload)[:300]}`")
                lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
