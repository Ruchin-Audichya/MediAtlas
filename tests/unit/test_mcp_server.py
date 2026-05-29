"""Unit tests for the MediAtlas MCP adapter.

The MCP server delegates to ``MediAtlasEngine``; these tests inject a fake
engine so the JSON-RPC dispatch logic is exercised without a live gateway.
"""

from __future__ import annotations

import json
from typing import Any

from integrations.mcp_server.server import (
    PROTOCOL_VERSION,
    SERVER_NAME,
    MediAtlasMCPServer,
)
from integrations.mcp_server.tools import TOOLS


class FakeClient:
    def resolve_medicine(self, q: str) -> dict[str, Any]:
        return {"resolved_name": "Dolo650", "confidence": 1.0, "query": q}

    def get_availability(self, **kwargs: Any) -> dict[str, Any]:
        return {"summary": {"available_nearby": True}, "echo": kwargs}

    def get_drug_info(self, q: str) -> dict[str, Any]:
        return {"resolved_name": "Combiflam", "is_combination": True, "query": q}

    def check_interactions(self, medicines: list[str]) -> dict[str, Any]:
        return {"interaction_count": len(medicines) - 1, "medicines": medicines}


class FakeEngine:
    def __init__(self) -> None:
        self.client = FakeClient()
        self.last_context_args: dict[str, Any] | None = None

    def context(self, **kwargs: Any) -> dict[str, Any]:
        self.last_context_args = kwargs
        return {"medicine": {"resolved_name": "Dolo650"}, "facts": ["Identified medicine: Dolo650."]}


def _server() -> tuple[MediAtlasMCPServer, FakeEngine]:
    engine = FakeEngine()
    return MediAtlasMCPServer(engine=engine, tools=TOOLS), engine


def test_initialize_returns_protocol_and_server_info() -> None:
    server, _ = _server()
    response = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert response["id"] == 1
    result = response["result"]
    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["serverInfo"]["name"] == SERVER_NAME
    assert "tools" in result["capabilities"]


def test_initialized_notification_has_no_response() -> None:
    server, _ = _server()
    assert server.handle({"jsonrpc": "2.0", "method": "initialized"}) is None
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_tools_list_returns_all_tool_specs() -> None:
    server, _ = _server()
    response = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in response["result"]["tools"]}
    assert {"mediatlas_ai_context", "mediatlas_resolve_medicine", "mediatlas_drug_info"} <= names
    # Every tool must have a JSON schema input.
    for tool in response["result"]["tools"]:
        assert tool["inputSchema"]["type"] == "object"
        assert "properties" in tool["inputSchema"]


def test_tools_call_routes_to_engine_context() -> None:
    server, engine = _server()
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "mediatlas_ai_context",
                "arguments": {
                    "q": "Dolo",
                    "latitude": 19.076,
                    "longitude": 72.8777,
                    "city": "Mumbai",
                    "also_taking": ["Ecosprin 75"],
                },
            },
        }
    )
    assert engine.last_context_args is not None
    assert engine.last_context_args["q"] == "Dolo"
    assert engine.last_context_args["city"] == "Mumbai"
    assert engine.last_context_args["also_taking"] == ["Ecosprin 75"]
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["medicine"]["resolved_name"] == "Dolo650"
    assert response["result"]["isError"] is False


def test_tools_call_unknown_tool_returns_error() -> None:
    server, _ = _server()
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "mediatlas_does_not_exist", "arguments": {}},
        }
    )
    assert "error" in response
    assert response["error"]["code"] == -32602


def test_tools_call_handler_exception_returns_iserror_true() -> None:
    server, engine = _server()

    def boom(_engine, _args):
        raise RuntimeError("downstream failed")

    # Replace one tool's handler with a failing one for this test.
    boom_tool = next(t for t in TOOLS if t.name == "mediatlas_drug_info")
    server.tools["mediatlas_drug_info"] = boom_tool.__class__(  # type: ignore[call-arg]
        name=boom_tool.name,
        description=boom_tool.description,
        input_schema=boom_tool.input_schema,
        handler=boom,
    )
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "mediatlas_drug_info", "arguments": {"q": "Dolo"}},
        }
    )
    # MCP convention: surface tool failures as a result with isError=True
    # rather than a JSON-RPC error, so the LLM client can still display them.
    assert "result" in response
    assert response["result"]["isError"] is True


def test_unknown_method_returns_method_not_found_error() -> None:
    server, _ = _server()
    response = server.handle({"jsonrpc": "2.0", "id": 6, "method": "nope/whatever"})
    assert response["error"]["code"] == -32601


def test_ping_returns_empty_result() -> None:
    server, _ = _server()
    response = server.handle({"jsonrpc": "2.0", "id": 7, "method": "ping"})
    assert response == {"jsonrpc": "2.0", "id": 7, "result": {}}
