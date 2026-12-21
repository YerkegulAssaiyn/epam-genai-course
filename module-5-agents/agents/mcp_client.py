"""
MCP client layer.

* MCPClient      - talks to MCP servers over stdio using the official `mcp` SDK.
* ToolGateway    - what agents use. Adds caching, timing, an audit trail and a
                   fallback: if an MCP server cannot be started or reached, the
                   same function is called in-process so the app keeps working.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "mcp_config" / "servers.json"


class MCPCallError(RuntimeError):
    """Raised when an MCP server could not be reached or the tool failed."""


def load_config(path: Path = CONFIG_PATH) -> dict[str, dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["mcpServers"]


class MCPClient:
    """Minimal stdio MCP client: one short-lived session per call (simple and
    robust inside Streamlit's rerun model)."""

    def __init__(self, servers: dict[str, dict[str, Any]], timeout: float = 25.0):
        self.servers = servers
        self.timeout = timeout

    def _params(self, server: str):
        from mcp import StdioServerParameters

        spec = self.servers[server]
        command = spec["command"]
        if command in ("python", "python3", "py"):
            command = sys.executable  # same interpreter / virtualenv as the app
        args = [str(ROOT / a) if a.endswith(".py") else a for a in spec.get("args", [])]
        env = {**os.environ, **spec.get("env", {}), "PYTHONIOENCODING": "utf-8"}
        return StdioServerParameters(command=command, args=args, env=env, cwd=str(ROOT))

    async def _session_call(self, server: str, fn):
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        async with stdio_client(self._params(server)) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)

    def _run(self, coro):
        try:
            return asyncio.run(asyncio.wait_for(coro, self.timeout))
        except Exception as exc:  # includes ExceptionGroup from anyio
            raise MCPCallError(f"{type(exc).__name__}: {exc}") from exc

    def call_tool(self, server: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def _call(session):
            return await session.call_tool(tool, arguments)

        result = self._run(self._session_call(server, _call))
        text = "".join(getattr(c, "text", "") for c in result.content)
        if result.isError:
            raise MCPCallError(f"Tool {server}.{tool} returned an error: {text}")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise MCPCallError(f"Tool {server}.{tool} returned non-JSON output") from exc

    def list_tools(self, server: str) -> list[str]:
        async def _list(session):
            return await session.list_tools()

        result = self._run(self._session_call(server, _list))
        return [t.name for t in result.tools]


@dataclass
class ToolCallRecord:
    server: str
    tool: str
    arguments: dict[str, Any]
    via: str            # "mcp" | "fallback" | "cache"
    duration_ms: int
    ok: bool
    note: str = ""


@dataclass
class ToolGateway:
    """Single entry point for agents to use tools (least privilege: an agent
    only gets the server names it is allowed to call)."""

    client: MCPClient
    fallbacks: dict[str, Callable[..., dict[str, Any]]] = field(default_factory=dict)
    ttl: dict[str, int] = field(default_factory=dict)
    use_mcp: bool = True
    audit_log: list[ToolCallRecord] = field(default_factory=list)
    _cache: dict[str, tuple[float, dict[str, Any]]] = field(default_factory=dict)

    @classmethod
    def from_config(cls, path: Path = CONFIG_PATH, use_mcp: bool = True) -> "ToolGateway":
        servers = load_config(path)
        fallbacks: dict[str, Callable[..., dict[str, Any]]] = {}
        ttl: dict[str, int] = {}
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        for name, spec in servers.items():
            ttl[name] = int(spec.get("cache_ttl_seconds", 0))
            if spec.get("fallback"):
                module, func = spec["fallback"].split(":")
                fallbacks[name] = getattr(importlib.import_module(module), func)
        return cls(client=MCPClient(servers), fallbacks=fallbacks, ttl=ttl, use_mcp=use_mcp)

    # Maps an MCP tool call to the equivalent in-process fallback call.
    @staticmethod
    def _fallback_args(server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        if server == "news" and tool == "get_top_headlines":
            return {"topic": None, "limit": args.get("limit", 5)}
        return dict(args)

    def call(self, server: str, tool: str, arguments: dict[str, Any]) -> tuple[dict[str, Any], str]:
        key = f"{server}.{tool}:{json.dumps(arguments, sort_keys=True)}"
        now = time.time()
        cached = self._cache.get(key)
        if cached and now - cached[0] < self.ttl.get(server, 0):
            self._record(server, tool, arguments, "cache", 0, True)
            return cached[1], "cache"

        start = time.perf_counter()
        data: dict[str, Any] | None = None
        via = "mcp"
        note = ""
        if self.use_mcp:
            try:
                data = self.client.call_tool(server, tool, arguments)
            except MCPCallError as exc:
                note = f"MCP unavailable -> fallback ({exc})"
                log.warning("MCP call %s.%s failed: %s", server, tool, exc)
        if data is None:
            via = "fallback"
            fn = self.fallbacks.get(server)
            if fn is None:
                self._record(server, tool, arguments, via, self._ms(start), False, note)
                raise MCPCallError(f"No route to server '{server}'")
            data = fn(**self._fallback_args(server, tool, arguments))

        ok = bool(data.get("ok"))
        self._record(server, tool, arguments, via, self._ms(start), ok, note)
        if ok:
            self._cache[key] = (now, data)
        return data, via

    def health(self) -> dict[str, dict[str, Any]]:
        report = {}
        for name in self.client.servers:
            start = time.perf_counter()
            try:
                tools = self.client.list_tools(name)
                report[name] = {"ok": True, "tools": tools, "ms": self._ms(start)}
            except MCPCallError as exc:
                report[name] = {"ok": False, "error": str(exc), "ms": self._ms(start)}
        return report

    @staticmethod
    def _ms(start: float) -> int:
        return int((time.perf_counter() - start) * 1000)

    def _record(self, server, tool, arguments, via, ms, ok, note="") -> None:
        self.audit_log.append(ToolCallRecord(server, tool, dict(arguments), via, ms, ok, note))
        if len(self.audit_log) > 1000:  # keep the log bounded
            del self.audit_log[:-500]
