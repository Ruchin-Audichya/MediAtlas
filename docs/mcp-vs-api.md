# MCP vs HTTP API — when to use which

MediAtlas exposes the same engine over **two protocols**:

1. **HTTP API + `MediAtlasEngine` SDK** — the foundation. Universal, cacheable,
   streamable, used by any service or app.
2. **MCP server** — a thin adapter on top of the HTTP API for MCP-aware LLM
   clients (Claude Desktop, Cursor, future MCP agents).

Both speak to the same engine. There is no logic in the MCP adapter — it only
exposes existing endpoints as tools so MCP clients can auto-discover them.

---

## Quick decision

| Your client is… | Use |
|---|---|
| A backend service (MediFast Telegram bot, web app, mobile, cron job) | **HTTP API + Engine SDK** |
| Another LLM agent in your own product, called programmatically | **HTTP API + Engine SDK** |
| Claude Desktop, Cursor, or any tool that speaks MCP | **MCP server** |
| A CLI / IDE extension that wants tool autodiscovery | **MCP server** |
| A prototype where you want an LLM to "find" your platform with zero code | **MCP server** |

If you are not sure — **start with HTTP API**. It's the universal path. MCP is a
bonus distribution channel for MCP-aware clients.

---

## Why both exist

| | HTTP API + Engine SDK | MCP |
|---|---|---|
| Caller | Your code (Python, Node, anything) | An LLM client that speaks MCP |
| Discovery | OpenAPI / SDK docs | `tools/list` over JSON-RPC |
| Auth | JWT bearer (auto via Engine) | Local stdio (or token) |
| Streaming | SSE, webhooks | Single tool calls |
| Caching | Per-endpoint TTL | Same (transport-only adapter) |
| Universality | Any program | Only MCP-aware clients |

MCP is great for **distribution to LLM tools**. It is not a replacement for an
HTTP API — every MCP server still needs an underlying engine, and ours is the
HTTP gateway. Wrapping a transport-only adapter on top is the cleanest pattern.

---

## How to use the HTTP API (recommended for services)

```python
from integrations.client_sdk import MediAtlasEngine

engine = MediAtlasEngine.from_env()           # auto-discovers + auto-authenticates
packet = engine.context(
    q="Dolo",
    latitude=19.0760, longitude=72.8777, city="Mumbai",
    also_taking=["Ecosprin 75", "Combiflam"],
)
# packet["facts"]   -> prompt-ready statements
# packet["summary"] -> machine-readable verdict
```

Set up:

```bash
export MEDIATLAS_BASE_URL=http://localhost:8000
# optional: explicit service-account override
export MEDIATLAS_SERVICE_EMAIL=medifast-service@mediatlas.local
export MEDIATLAS_SERVICE_PASSWORD=...
```

`python -m mediatlas connect` prints the full env block after a fresh boot.

---

## How to use the MCP server (recommended for LLM tools)

Start the platform, then run the MCP server on stdio:

```bash
python -m mediatlas up        # one-time platform boot
python -m mediatlas mcp       # MCP server, reads JSON-RPC on stdin
```

### Claude Desktop config

Add this to `~/.config/Claude/claude_desktop_config.json` (or the OS equivalent):

```json
{
  "mcpServers": {
    "mediatlas": {
      "command": "python",
      "args": ["-m", "mediatlas", "mcp"],
      "env": {
        "MEDIATLAS_BASE_URL": "http://localhost:8000",
        "MEDIATLAS_SERVICE_EMAIL": "medifast-service@mediatlas.local",
        "MEDIATLAS_SERVICE_PASSWORD": "MediFastServicePassword!2026"
      }
    }
  }
}
```

After restart, Claude will auto-discover these tools:

| Tool | What it does |
|---|---|
| `mediatlas_ai_context` | One sophisticated packet (identity + availability + drug + interactions + facts) |
| `mediatlas_resolve_medicine` | Canonical resolution for a free-text query |
| `mediatlas_availability` | Nearby inventory, substitutes, forecast |
| `mediatlas_drug_info` | Reference monograph (uses, side effects, warnings) |
| `mediatlas_check_interactions` | Pairwise drug-drug interaction report |

### What's on the wire

Line-delimited JSON-RPC 2.0 over stdio:

```
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"mediatlas_drug_info","arguments":{"q":"Combiflam"}}}
```

---

## Boundary guarantees (both protocols)

- **Same engine, same answers.** MCP and HTTP return the same data structures
  for the same inputs. The MCP adapter does not add or remove logic.
- **Same disclaimer.** Drug data carries the reference-only disclaimer on both
  protocols. MediAtlas serves world-model facts; the calling app owns
  patient-specific safety reasoning and final wording.
- **Same auth model.** MCP uses the same service-account JWT under the hood —
  MCP clients don't see it because the engine handles it.

---

## Deployment patterns

| Pattern | HTTP | MCP |
|---|---|---|
| Production service-to-service (MediFast bot calls MediAtlas) | ✅ Primary | ❌ Not appropriate |
| Local LLM tooling (Claude Desktop on a developer's laptop) | Optional | ✅ Primary |
| Browser/mobile clients | ✅ Primary | ❌ Not appropriate |
| Public marketplace listing for AI agents | ✅ | ✅ Both |
| CI/automation jobs | ✅ Primary | ❌ |

---

## TL;DR

- **HTTP API is the protocol of record.** Everything else wraps it.
- **MCP is a free distribution channel** for MCP-aware LLM tooling.
- **MediFast uses HTTP** (it's a backend service). Use the Engine SDK.
- **Claude Desktop / Cursor users use MCP**, with zero integration code.

Both surfaces, one engine.
