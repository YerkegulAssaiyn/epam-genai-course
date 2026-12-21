"""Shared types for all agents."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .mcp_client import ToolGateway


@dataclass
class AgentProfile:
    """'System prompt' of a rule-based agent: role, goal, tools, constraints."""
    name: str
    role: str
    goal: str
    allowed_servers: frozenset[str]
    constraints: tuple[str, ...] = ()


@dataclass
class AgentResponse:
    agent: str                      # "weather" | "news" | "orchestrator"
    kind: str                       # "weather" | "news" | "text" | "clarify" | "error"
    text: str                       # markdown shown in the chat
    data: dict[str, Any] | None = None
    via: str | None = None          # "mcp" | "fallback" | "cache"


@dataclass
class ScopedGateway:
    """Least-privilege view of the ToolGateway: an agent can only reach the
    MCP servers listed in its profile."""
    gateway: ToolGateway
    profile: AgentProfile
    calls: list[str] = field(default_factory=list)

    def call(self, server: str, tool: str, arguments: dict[str, Any]):
        if server not in self.profile.allowed_servers:
            raise PermissionError(f"{self.profile.name} is not allowed to use '{server}'")
        data, via = self.gateway.call(server, tool, arguments)
        self.calls.append(f"{server}.{tool} via {via}")
        return data, via
