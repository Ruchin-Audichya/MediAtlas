"""Drug knowledge graph contracts.

A thin, read-only graph view over the existing world-model entities:

  Medicine ─┬─► Brand
            ├─► Generic / Active Ingredient ─┬─► Salt
            │                                ├─► Side Effect
            │                                ├─► Contraindication
            │                                ├─► Warning
            │                                ├─► Drug Class
            │                                └─► Interaction(partner)
            ├─► Manufacturer
            ├─► Category
            ├─► Symptom (treats)
            └─► Disease (treats)

The graph is **not stored separately** — it is a projection over the registry +
``DrugKnowledgeBase``. That keeps a single source of truth (the monograph + the
medicine catalog) and avoids drift between two stores. Traversal helpers in
``shared.intelligence.drug_graph`` produce these shapes on demand.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

NodeType = Literal[
    "medicine",
    "brand",
    "generic",
    "salt",
    "active_ingredient",
    "manufacturer",
    "category",
    "drug_class",
    "disease",
    "symptom",
    "side_effect",
    "contraindication",
    "warning",
    "interaction",
    "pregnancy_category",
    "age_restriction",
]

EdgeType = Literal[
    "is_brand_of",
    "has_generic",
    "has_active_ingredient",
    "has_salt",
    "made_by",
    "in_category",
    "in_drug_class",
    "treats_symptom",
    "treats_disease",
    "has_side_effect",
    "has_contraindication",
    "has_warning",
    "interacts_with",
    "substitute_of",
    "component_of",
    "has_pregnancy_category",
    "has_age_restriction",
]


class GraphNode(BaseModel):
    id: str
    type: NodeType
    label: str
    attributes: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: str
    target: str
    type: EdgeType
    weight: float = Field(default=1.0, ge=0, le=1)
    attributes: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class GraphSubgraph(BaseModel):
    """A bounded subgraph centered on a single anchor node.

    ``confidence`` is a 0..1 derived score combining resolution confidence,
    source rank of the underlying monograph(s), and how many edges were
    grounded in the dataset.
    """

    schema_version: int = 1
    generated_at: datetime
    anchor: str
    depth: int = Field(default=1, ge=1, le=3)
    confidence: float = Field(default=0.0, ge=0, le=1)
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
