"""Runtime MCP : démarre les 3 serveurs en threads et expose call_tool()."""
from __future__ import annotations

import asyncio
import threading

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from .config import get_settings
from .mcp_servers import approval_server, history_server, tickets_server

_SERVERS = {
    'history': (history_server, 'history_port'),
    'tickets': (tickets_server, 'tickets_port'),
    'approval': (approval_server, 'approval_port'),
}

_started = False
_lock = threading.Lock()


def _run_server(app, port: int):
    app.settings.host = "127.0.0.1"
    app.settings.port = port
    app.run(transport="streamable-http")


def ensure_servers():
    """Démarre les serveurs MCP une seule fois (threads daemon)."""
    global _started
    with _lock:
        if _started:
            return
        s = get_settings()
        for name, (app, port_attr) in _SERVERS.items():
            port = getattr(s, port_attr)
            t = threading.Thread(target=_run_server, args=(app, port),
                                 name=f"mcp-{name}", daemon=True)
            t.start()
        _started = True


async def _call(server: str, tool: str, args: dict) -> str:
    s = get_settings()
    port = getattr(s, _SERVERS[server][1])
    url = f"http://127.0.0.1:{port}/mcp"
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, args)
            parts = [c.text for c in result.content if getattr(c, 'text', None)]
            return "\n".join(parts)


def call_tool(server: str, tool: str, args: dict) -> str:
    """Appel synchrone d'un outil MCP (history/tickets/approval)."""
    ensure_servers()
    # Laisse le temps aux serveurs uvicorn de démarrer au premier appel
    s = get_settings()
    port = getattr(s, _SERVERS[server][1])
    for _ in range(50):
        try:
            httpx.get(f"http://127.0.0.1:{port}/mcp", timeout=0.3)
            break
        except Exception:
            import time
            time.sleep(0.1)
    return asyncio.run(_call(server, tool, args))
