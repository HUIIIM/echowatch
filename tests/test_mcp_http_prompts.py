"""MCP prompts library and the token-gated streamable-HTTP transport.

Run with pytest, or directly: python3 tests/test_mcp_http_prompts.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import mcp_server


def _call(app, headers):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/mcp", "headers": headers}
    asyncio.run(app(scope, receive, send))
    return sent


def test_token_gate():
    reached = []

    async def inner(scope, receive, send):
        reached.append(True)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    gate = mcp_server._TokenGate(inner, "tok-123")
    assert _call(gate, [])[0]["status"] == 401 and not reached
    assert _call(gate, [(b"authorization", b"Bearer wrong")])[0]["status"] == 401
    assert _call(gate, [(b"authorization", b"Bearer tok-123")])[0]["status"] == 200
    assert _call(gate, [(b"x-api-key", b"tok-123")])[0]["status"] == 200
    try:
        mcp_server.http_app("")
        raise AssertionError("HTTP transport must refuse to start without a token")
    except ValueError:
        pass


def test_prompts_registered_and_filled():
    try:
        server = mcp_server.build_server(":memory:")
    except ImportError:  # pragma: no cover - mcp extra not installed
        print("skip: mcp not installed")
        return
    names = [p.name for p in asyncio.run(server.list_prompts())]
    assert names == list(mcp_server.PROMPTS)
    result = asyncio.run(server.get_prompt("alert_response", {"subscription": "Acme"}))
    text = result.messages[0].content.text
    assert "situation(subscription='Acme'" in text and "triage_mention" in text and "never estimate" in text
    bench = asyncio.run(server.get_prompt("competitive_benchmark", {}))
    assert "window='7d'" in bench.messages[0].content.text  # default filled


if __name__ == "__main__":
    test_token_gate()
    test_prompts_registered_and_filled()
    print("test_mcp_http_prompts: 2/2 PASS")
