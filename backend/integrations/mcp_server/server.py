"""MediAtlas MCP server (stdio + JSON-RPC 2.0).

Implements the small surface MCP-aware LLM clients actually need:

- ``initialize`` — protocol handshake.
- ``tools/list`` — return the tool catalog with JSON-Schema input shapes.
- ``tools/call`` — invoke a named tool with arguments and return its result.

All tool calls delegate to ``MediAtlasEngine`` so the HTTP API remains the single
source of truth for behavior. This adapter adds **no logic** — it only exposes
the existing platform over the MCP transport so tools like Claude Desktop or
Cursor can auto-discover MediAtlas with zero integration code.

Implemented dependency-free against the Python standard library so MediAtlas
can ship the MCP adapter without expanding the dependency tree.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any, BinaryIO

from integrations.client_sdk.engine import MediAtlasEngine
from integrations.mcp_server.tools import TOOLS, ToolSpec

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "mediatlas"
SERVER_VERSION = "0.1.0"


def _jsonrpc_result(request_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(request_id: Any, code: int, message: str, data: Any = None) -> dict:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _tool_descriptor(spec: ToolSpec) -> dict:
    return {
        "name": spec.name,
        "description": spec.description,
        "inputSchema": spec.input_schema,
    }


def _tool_text_content(payload: dict) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, default=str, indent=2)}],
        "isError": False,
    }


class MediAtlasMCPServer:
    """Minimal MCP server. Reads JSON-RPC 2.0 messages from stdin, writes to stdout."""

    def __init__(
        self,
        engine: MediAtlasEngine | None = None,
        tools: tuple[ToolSpec, ...] = TOOLS,
        stdin: BinaryIO | None = None,
        stdout: BinaryIO | None = None,
    ) -> None:
        self.engine = engine or MediAtlasEngine.from_env()
        self.tools = {tool.name: tool for tool in tools}
        self.stdin = stdin or sys.stdin.buffer
        self.stdout = stdout or sys.stdout.buffer

    # ----- public entry point ----------------------------------------------------

    def serve_forever(self) -> None:
        """Run the stdio loop until the client disconnects."""
        for raw in self._iter_messages(self.stdin):
            try:
                request = json.loads(raw)
            except json.JSONDecodeError as exc:
                self._write(_jsonrpc_error(None, -32700, "Parse error", str(exc)))
                continue
            response = self.handle(request)
            if response is not None:
                self._write(response)

    def handle(self, request: dict) -> dict | None:
        """Handle a single JSON-RPC request; return the response message (or None for notifications)."""
        method = request.get("method")
        request_id = request.get("id")
        params = request.get("params") or {}
        is_notification = "id" not in request

        try:
            if method == "initialize":
                return _jsonrpc_result(
                    request_id,
                    {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    },
                )
            if method in {"initialized", "notifications/initialized"}:
                return None
            if method == "tools/list":
                return _jsonrpc_result(
                    request_id,
                    {"tools": [_tool_descriptor(tool) for tool in self.tools.values()]},
                )
            if method == "tools/call":
                return self._handle_tool_call(request_id, params)
            if method == "ping":
                return _jsonrpc_result(request_id, {})
            if is_notification:
                return None
            return _jsonrpc_error(request_id, -32601, f"Method not found: {method}")
        except Exception as exc:  # noqa: BLE001
            logger.exception("mcp_handle_failed", extra={"method": method})
            if is_notification:
                return None
            return _jsonrpc_error(request_id, -32000, "Server error", repr(exc))

    # ----- tool dispatch ---------------------------------------------------------

    def _handle_tool_call(self, request_id: Any, params: dict) -> dict:
        name = params.get("name")
        arguments = params.get("arguments") or {}
        spec = self.tools.get(name)
        if spec is None:
            return _jsonrpc_error(request_id, -32602, f"Unknown tool: {name}")
        try:
            payload = spec.handler(self.engine, arguments)
        except Exception as exc:  # noqa: BLE001
            logger.exception("mcp_tool_failed", extra={"tool": name})
            return _jsonrpc_result(
                request_id,
                {
                    "content": [{"type": "text", "text": f"Tool error: {exc!r}"}],
                    "isError": True,
                },
            )
        return _jsonrpc_result(request_id, _tool_text_content(payload))

    # ----- transport: line-delimited JSON over stdio -----------------------------

    @staticmethod
    def _iter_messages(stream: BinaryIO):
        """Yield non-empty lines from stdin as raw text.

        We use line-delimited JSON (one JSON-RPC message per line). MCP also
        defines a Content-Length framing variant, but every well-known MCP
        client supports the line-delimited form, and it keeps this adapter
        dependency-free and easy to debug.
        """
        while True:
            line = stream.readline()
            if not line:
                return
            text = line.decode("utf-8").strip()
            if not text:
                continue
            yield text

    def _write(self, message: dict) -> None:
        data = (json.dumps(message, default=str) + "\n").encode("utf-8")
        self.stdout.write(data)
        self.stdout.flush()


def main() -> None:  # pragma: no cover - thin entry point
    logging.basicConfig(level=logging.INFO, format="[mediatlas-mcp] %(message)s", stream=sys.stderr)
    MediAtlasMCPServer().serve_forever()


if __name__ == "__main__":  # pragma: no cover
    main()
