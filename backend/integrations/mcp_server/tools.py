"""MCP tool definitions for MediAtlas.

Tools are intentionally a small, sharp set — the same operations any AI client
genuinely needs. Each one is a thin wrapper that calls the existing HTTP API
through ``MediAtlasEngine``, so the contract surface is unified across HTTP and
MCP and there is no logic duplication.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from integrations.client_sdk.engine import MediAtlasEngine


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[MediAtlasEngine, dict[str, Any]], dict[str, Any]]


def _ai_context(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.context(
        q=args["q"],
        latitude=args.get("latitude"),
        longitude=args.get("longitude"),
        radius_km=float(args.get("radius_km", 5.0)),
        city=args.get("city"),
        also_taking=args.get("also_taking"),
        include_availability=bool(args.get("include_availability", True)),
        include_drug=bool(args.get("include_drug", True)),
        include_interactions=bool(args.get("include_interactions", True)),
        limit=int(args.get("limit", 10)),
    )


def _resolve(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.resolve_medicine(args["q"])


def _availability(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_availability(
        q=args["q"],
        latitude=args.get("latitude"),
        longitude=args.get("longitude"),
        radius_km=float(args.get("radius_km", 5.0)),
        city=args.get("city"),
        include_forecast=bool(args.get("include_forecast", True)),
        include_substitutes=bool(args.get("include_substitutes", True)),
        limit=int(args.get("limit", 10)),
    )


def _drug_info(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_drug_info(args["q"])


def _interactions(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.check_interactions(list(args["medicines"]))


def _safety(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_drug_safety(args["q"])


def _combination(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_drug_combination(args["q"])


def _facts(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_drug_facts(args["q"], max_facts=int(args.get("max_facts", 12)))


def _graph(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_drug_graph(args["q"], depth=int(args.get("depth", 1)))


def _ranking(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_pharmacy_ranking(
        medicine=args["medicine"],
        latitude=args.get("latitude"),
        longitude=args.get("longitude"),
        radius_km=float(args.get("radius_km", 5.0)),
        limit=int(args.get("limit", 10)),
    )


def _user_view(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.get_user_view(
        q=args["q"],
        latitude=args.get("latitude"),
        longitude=args.get("longitude"),
        radius_km=float(args.get("radius_km", 5.0)),
        city=args.get("city"),
        also_taking=args.get("also_taking"),
        limit=int(args.get("limit", 10)),
    )


def _brands(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.search_brands(args["q"], limit=int(args.get("limit", 10)))


def _brands_by_ingredient(engine: MediAtlasEngine, args: dict[str, Any]) -> dict[str, Any]:
    return engine.client.brands_by_ingredient(
        args["ingredient"], limit=int(args.get("limit", 25))
    )


_LOC_PROPS: dict[str, Any] = {
    "latitude": {"type": "number", "minimum": -90, "maximum": 90},
    "longitude": {"type": "number", "minimum": -180, "maximum": 180},
    "radius_km": {"type": "number", "minimum": 0.1, "maximum": 50, "default": 5.0},
}


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="mediatlas_ai_context",
        description=(
            "One sophisticated AI-ready packet for a medicine query: identity, "
            "nearby availability, drug knowledge (uses, side effects, "
            "contraindications, warnings), drug-drug interactions across the "
            "user's other medicines, and a flat ``facts`` array ready to drop "
            "into an LLM prompt. This is the recommended single tool for most "
            "AI assistants."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {
                    "type": "string",
                    "description": "Free-text medicine name, brand, alias, typo, or symptom.",
                },
                "city": {"type": "string", "description": "City for forecast context."},
                "also_taking": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Other medicines the user already takes (for interaction checks).",
                },
                "include_availability": {"type": "boolean", "default": True},
                "include_drug": {"type": "boolean", "default": True},
                "include_interactions": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                **_LOC_PROPS,
            },
            "required": ["q"],
        },
        handler=_ai_context,
    ),
    ToolSpec(
        name="mediatlas_resolve_medicine",
        description=(
            "Canonical resolution for a free-text medicine query (typo-tolerant, "
            "symptom-aware). Returns resolved name, generic, confidence, aliases, "
            "and ranked alternative matches."
        ),
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
        handler=_resolve,
    ),
    ToolSpec(
        name="mediatlas_availability",
        description=(
            "Nearby availability intelligence for a medicine: ranked inventory, "
            "substitutes, forecast, and a machine-readable summary."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "city": {"type": "string"},
                "include_forecast": {"type": "boolean", "default": True},
                "include_substitutes": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                **_LOC_PROPS,
            },
            "required": ["q"],
        },
        handler=_availability,
    ),
    ToolSpec(
        name="mediatlas_drug_info",
        description=(
            "Reference drug monograph: uses, side effects (with frequency), "
            "contraindications, warnings, dosage forms, prescription status, "
            "and the molecules it is known to interact with. Combination drugs "
            "are decomposed into their components and the facts merged."
        ),
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
        handler=_drug_info,
    ),
    ToolSpec(
        name="mediatlas_check_interactions",
        description=(
            "Pairwise drug-drug interaction report across a list of medicines. "
            "Each medicine resolves to its active ingredient(s); interactions "
            "are graded minor/moderate/major and the most severe is surfaced "
            "first."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "medicines": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 2,
                }
            },
            "required": ["medicines"],
        },
        handler=_interactions,
    ),
    ToolSpec(
        name="mediatlas_drug_safety",
        description=(
            "Patient-safety projection for a medicine. Returns common vs "
            "serious side effects plus categorized food, alcohol, pregnancy, "
            "breastfeeding, elderly, pediatric, and driving warnings. "
            "Reference data only."
        ),
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
        handler=_safety,
    ),
    ToolSpec(
        name="mediatlas_drug_combination",
        description=(
            "Per-component contribution view of a combination drug "
            "(e.g., Combiflam, Montek LC). Decomposes into ingredient "
            "contributions and propagated interactions."
        ),
        input_schema={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        },
        handler=_combination,
    ),
    ToolSpec(
        name="mediatlas_drug_facts",
        description=(
            "LLM-ready fact sheet: short, prompt-droppable statements with "
            "category, source ingredient, and confidence. Designed for direct "
            "insertion into a RAG ``Reference facts`` section."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "max_facts": {"type": "integer", "minimum": 1, "maximum": 30, "default": 12},
            },
            "required": ["q"],
        },
        handler=_facts,
    ),
    ToolSpec(
        name="mediatlas_drug_graph",
        description=(
            "Bounded knowledge-graph subgraph centered on a medicine query. "
            "Returns nodes (medicine, brand, generic, ingredient, side effect, "
            "warning, manufacturer, category, symptom, interaction) and edges "
            "with weights. Read-only projection over the existing world model."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "depth": {"type": "integer", "minimum": 1, "maximum": 3, "default": 1},
            },
            "required": ["q"],
        },
        handler=_graph,
    ),
    ToolSpec(
        name="mediatlas_pharmacy_ranking",
        description=(
            "Explainable pharmacy ranking for a medicine with per-factor "
            "score breakdown (stock, distance, forecast, delivery, rating, "
            "hours, confidence) and 'A ranked above B because…' pairwise "
            "explanations."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "medicine": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                **_LOC_PROPS,
            },
            "required": ["medicine"],
        },
        handler=_ranking,
    ),
    ToolSpec(
        name="mediatlas_user_view",
        description=(
            "Compact, render-ready, end-user-centric view of the world-model "
            "packet. One-liner, best pharmacy, alternatives, must-know "
            "warnings, common side effects, interaction alert, and tip. "
            "Designed to drop directly into a chat UI."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "city": {"type": "string"},
                "also_taking": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                **_LOC_PROPS,
            },
            "required": ["q"],
        },
        handler=_user_view,
    ),
    ToolSpec(
        name="mediatlas_search_brands",
        description=(
            "Search the ingested Indian brand catalog (e.g., the A-Z medicines "
            "dataset) by free-text name. Returns matching brands with "
            "manufacturer, pack, MRP, parsed composition, and the union of "
            "ingredient keys across the matches."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["q"],
        },
        handler=_brands,
    ),
    ToolSpec(
        name="mediatlas_brands_by_ingredient",
        description=(
            "All ingested brands containing a given active ingredient — the "
            "'show me everything with Paracetamol' query. Returns up to "
            "``limit`` BrandRecord rows."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "ingredient": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 25},
            },
            "required": ["ingredient"],
        },
        handler=_brands_by_ingredient,
    ),
)


def build_tools() -> tuple[ToolSpec, ...]:
    return TOOLS
