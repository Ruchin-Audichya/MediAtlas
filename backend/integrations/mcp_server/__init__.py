"""MediAtlas MCP server adapter.

A thin Model Context Protocol adapter on top of the HTTP API. The HTTP API
remains the source of truth; this module exposes a subset of MediAtlas tools
over JSON-RPC 2.0 on stdio so MCP-aware LLM clients (Claude Desktop, Cursor,
etc.) can auto-discover and call them with zero integration code.

For programmatic consumers (MediFast Telegram bot, web apps, mobile, services)
the HTTP API + ``MediAtlasEngine`` SDK remains the recommended entry point.
"""

from integrations.mcp_server.server import MediAtlasMCPServer
from integrations.mcp_server.tools import build_tools

__all__ = ["MediAtlasMCPServer", "build_tools"]
