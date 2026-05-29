"""Drug knowledge graph traversal layer.

This module is a **read-only projection** over the existing world model:

  - ``MedicineRegistry`` (brands, generics, manufacturers, categories,
    symptoms, substitutes)
  - ``DrugKnowledgeBase`` (active-ingredient monographs, combinations,
    interactions)

It exposes a small graph API the rest of the platform can consume without
introducing a separate graph database. The graph is materialized on demand
into ``GraphSubgraph`` shapes; nothing is persisted that isn't already in the
underlying registry/dataset, so there is no possibility of drift between
"the drug data" and "the drug graph".

Confidence scoring blends:
  - resolution confidence from the registry,
  - the source rank of the monograph(s) involved,
  - the fraction of expected edges that were grounded in the dataset.
"""

from __future__ import annotations

from collections.abc import Iterable

from shared.intelligence.drug_knowledge import drug_knowledge
from shared.intelligence.medicine_registry import (
    GENERIC_TO_BRANDS,
    SYMPTOM_TO_MEDICINES,
    medicine_registry,
    normalize_text,
)
from shared.schemas.common import utc_now
from shared.schemas.drug import IngredientMonograph
from shared.schemas.graph import GraphEdge, GraphNode, GraphSubgraph

# Stable, deterministic id prefixes so two callers asking for the same anchor
# get identical node ids and can merge subgraphs by id.
_PREFIX = {
    "medicine": "med",
    "brand": "brand",
    "generic": "generic",
    "active_ingredient": "ai",
    "salt": "salt",
    "manufacturer": "mfr",
    "category": "cat",
    "drug_class": "class",
    "symptom": "sym",
    "disease": "dx",
    "side_effect": "se",
    "contraindication": "cx",
    "warning": "warn",
    "interaction": "itx",
}


def _node_id(node_type: str, label: str) -> str:
    return f"{_PREFIX.get(node_type, node_type)}:{normalize_text(label) or label.lower()}"


class _Builder:
    """Accumulator for a single traversal so dedupe is automatic."""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._edges: dict[tuple[str, str, str], GraphEdge] = {}

    def add_node(
        self,
        *,
        node_type: str,
        label: str,
        attributes: dict | None = None,
    ) -> str:
        node_id = _node_id(node_type, label)
        if node_id not in self._nodes:
            self._nodes[node_id] = GraphNode(
                id=node_id,
                type=node_type,  # type: ignore[arg-type]
                label=label,
                attributes=attributes or {},
            )
        elif attributes:
            # Merge new attributes without clobbering existing ones.
            existing = self._nodes[node_id].attributes
            for key, value in attributes.items():
                existing.setdefault(key, value)
        return node_id

    def add_edge(
        self,
        *,
        source: str,
        target: str,
        edge_type: str,
        weight: float = 1.0,
        attributes: dict | None = None,
    ) -> None:
        if source == target:
            return
        key = (source, target, edge_type)
        if key in self._edges:
            return
        self._edges[key] = GraphEdge(
            source=source,
            target=target,
            type=edge_type,  # type: ignore[arg-type]
            weight=max(0.0, min(1.0, weight)),
            attributes=attributes or {},
        )

    def export(self) -> tuple[list[GraphNode], list[GraphEdge]]:
        return list(self._nodes.values()), list(self._edges.values())


class DrugGraph:
    """Read-only graph traversal over the existing world model."""

    def __init__(self) -> None:
        self.kb = drug_knowledge

    # ----- public API -------------------------------------------------------

    def neighbors_for_medicine(
        self,
        query: str,
        depth: int = 1,
    ) -> GraphSubgraph:
        """Return a bounded subgraph centered on a medicine query.

        ``depth=1`` returns direct neighbors (ingredients, side effects, brands,
        category, manufacturer, symptoms). ``depth=2`` adds one more hop —
        substitute medicines and interaction partners, plus their own
        ingredient → side-effect edges so the consumer can reason about whole
        clusters.
        """
        depth = max(1, min(3, depth))
        builder = _Builder()
        notes: list[str] = []
        anchor = ""
        confidence = 0.0
        edge_target = 0
        edge_grounded = 0

        match = medicine_registry.resolve(query)
        if match is not None:
            profile = match.profile
            anchor = _node_id("medicine", profile.name)
            confidence = match.confidence
            self._expand_medicine(builder, profile_name=profile.name, depth=depth)
            edge_target = 4 + len(profile.manufacturers)
            edge_grounded = sum(
                1
                for edge in builder._edges.values()
                if edge.source == anchor or edge.target == anchor
            )
        else:
            # Fallback: maybe it is an ingredient name typed directly.
            mono = self.kb.monograph_for(query)
            if mono is not None:
                anchor = _node_id("active_ingredient", mono.ingredient)
                confidence = 0.7
                self._expand_ingredient(builder, mono.ingredient, depth=depth)
                edge_target = max(1, len(mono.side_effects) + len(mono.warnings))
                edge_grounded = sum(
                    1
                    for edge in builder._edges.values()
                    if edge.source == anchor or edge.target == anchor
                )
            else:
                notes.append("query did not resolve to a known medicine or ingredient")

        nodes, edges = builder.export()
        if not nodes:
            return GraphSubgraph(
                generated_at=utc_now(),
                anchor=query,
                depth=depth,
                confidence=0.0,
                notes=notes,
            )

        # Confidence is a conservative average of resolution and grounding.
        grounding = (edge_grounded / edge_target) if edge_target else 1.0
        rank_factor = self._average_source_rank()
        blended = round(min(1.0, (confidence * 0.6) + (grounding * 0.25) + (rank_factor * 0.15)), 4)

        return GraphSubgraph(
            generated_at=utc_now(),
            anchor=anchor,
            depth=depth,
            confidence=blended,
            nodes=nodes,
            edges=edges,
            notes=notes,
        )

    def shortest_relationship(
        self,
        medicine_a: str,
        medicine_b: str,
        max_depth: int = 3,
    ) -> list[str]:
        """Return a chain of node ids connecting two medicines, or [].

        BFS over the projected graph. Useful for "why is this medicine related
        to that one?" and for generating short explanations.
        """
        sub_a = self.neighbors_for_medicine(medicine_a, depth=max_depth)
        sub_b = self.neighbors_for_medicine(medicine_b, depth=max_depth)
        if not sub_a.nodes or not sub_b.nodes:
            return []
        graph: dict[str, set[str]] = {}
        for edge in [*sub_a.edges, *sub_b.edges]:
            graph.setdefault(edge.source, set()).add(edge.target)
            graph.setdefault(edge.target, set()).add(edge.source)

        start = sub_a.anchor
        target = sub_b.anchor
        if start == target:
            return [start]
        if start not in graph:
            return []
        seen = {start}
        prev: dict[str, str] = {}
        frontier = [start]
        while frontier:
            next_frontier: list[str] = []
            for node in frontier:
                for neighbor in graph.get(node, ()):
                    if neighbor in seen:
                        continue
                    seen.add(neighbor)
                    prev[neighbor] = node
                    if neighbor == target:
                        path = [neighbor]
                        cursor = neighbor
                        while cursor in prev:
                            cursor = prev[cursor]
                            path.append(cursor)
                        return list(reversed(path))
                    next_frontier.append(neighbor)
            frontier = next_frontier
        return []

    # ----- internal expansion helpers ---------------------------------------

    def _expand_medicine(self, builder: _Builder, *, profile_name: str, depth: int) -> None:
        profile = medicine_registry.catalog_by_name.get(profile_name)
        if profile is None:
            return

        med_id = builder.add_node(
            node_type="medicine",
            label=profile.name,
            attributes={
                "medicine_id": profile.medicine_id,
                "category": profile.category,
                "demand_weight": profile.demand_weight,
            },
        )
        brand_id = builder.add_node(node_type="brand", label=profile.name)
        builder.add_edge(source=med_id, target=brand_id, edge_type="is_brand_of")

        generic_id = builder.add_node(node_type="generic", label=profile.active_ingredient)
        builder.add_edge(source=med_id, target=generic_id, edge_type="has_generic")

        cat_id = builder.add_node(node_type="category", label=profile.category)
        builder.add_edge(source=med_id, target=cat_id, edge_type="in_category")

        for manufacturer in profile.manufacturers:
            mfr_id = builder.add_node(node_type="manufacturer", label=manufacturer)
            builder.add_edge(source=med_id, target=mfr_id, edge_type="made_by")

        # Symptom edges.
        for symptom, names in SYMPTOM_TO_MEDICINES.items():
            if profile.name in names:
                sym_id = builder.add_node(node_type="symptom", label=symptom)
                builder.add_edge(source=med_id, target=sym_id, edge_type="treats_symptom")

        # Active-ingredient sub-tree (always at least depth 1 worth of detail).
        for component in self.kb.components_for_ingredient(profile.active_ingredient):
            self._expand_ingredient(builder, component, depth=max(1, depth))
            ai_id = _node_id("active_ingredient", component)
            builder.add_edge(source=generic_id, target=ai_id, edge_type="has_active_ingredient")
            builder.add_edge(source=ai_id, target=generic_id, edge_type="component_of", weight=0.7)

        if depth >= 2:
            # Substitutes (other brands).
            for substitute in medicine_registry.substitutes_for(profile.name):
                sub_id = builder.add_node(node_type="medicine", label=substitute)
                builder.add_edge(source=med_id, target=sub_id, edge_type="substitute_of", weight=0.6)
                # We deliberately do NOT recurse; one hop is enough for the
                # graph view. Going deeper risks unbounded fan-out.

    def _expand_ingredient(
        self,
        builder: _Builder,
        ingredient: str,
        *,
        depth: int,
    ) -> None:
        mono = self.kb.monograph_for(ingredient)
        if mono is None:
            return
        ai_id = builder.add_node(
            node_type="active_ingredient",
            label=mono.ingredient,
            attributes={
                "drug_class": mono.drug_class,
                "prescription_required": mono.prescription_required,
                "source_rank": mono.provenance.source_rank,
            },
        )

        if mono.drug_class:
            class_id = builder.add_node(node_type="drug_class", label=mono.drug_class)
            builder.add_edge(source=ai_id, target=class_id, edge_type="in_drug_class")

        for effect in mono.side_effects:
            se_id = builder.add_node(
                node_type="side_effect",
                label=effect.effect,
                attributes={"frequency": effect.frequency},
            )
            builder.add_edge(
                source=ai_id,
                target=se_id,
                edge_type="has_side_effect",
                weight=_frequency_weight(effect.frequency),
                attributes={"frequency": effect.frequency},
            )

        for cx in mono.contraindications:
            cx_id = builder.add_node(node_type="contraindication", label=cx)
            builder.add_edge(source=ai_id, target=cx_id, edge_type="has_contraindication")

        for warn in mono.warnings:
            warn_id = builder.add_node(node_type="warning", label=warn)
            builder.add_edge(source=ai_id, target=warn_id, edge_type="has_warning")

        # Brand expansion: surface all brands that share this generic.
        brand_names: Iterable[str] = GENERIC_TO_BRANDS.get(mono.ingredient, ())
        for brand in brand_names:
            brand_id = builder.add_node(node_type="brand", label=brand)
            builder.add_edge(source=brand_id, target=ai_id, edge_type="has_active_ingredient")

        if depth >= 2:
            partners = self.kb._interacts_with([mono.ingredient])  # noqa: SLF001
            for partner in partners:
                partner_id = builder.add_node(node_type="active_ingredient", label=partner)
                key = frozenset({mono.ingredient, partner})
                itx = self.kb.interactions.get(key)
                builder.add_edge(
                    source=ai_id,
                    target=partner_id,
                    edge_type="interacts_with",
                    weight=_severity_weight(itx.severity) if itx else 0.5,
                    attributes={"severity": itx.severity if itx else "unknown"},
                )

    # ----- confidence helpers -----------------------------------------------

    def _average_source_rank(self) -> float:
        """Map the dataset's average source_rank to a 0..1 confidence factor.

        Rank 1 (seed) -> 0.40. Rank 2 -> 0.65. Rank 3+ -> 0.90. Linear in
        between with a cap, so future authoritative ingestions automatically
        raise confidence without any code change.
        """
        if not self.kb.monographs:
            return 0.4
        avg = sum(m.provenance.source_rank for m in self.kb.monographs.values()) / len(
            self.kb.monographs
        )
        if avg <= 1.0:
            return 0.40
        if avg <= 2.0:
            return 0.40 + (avg - 1.0) * 0.25
        return min(0.90, 0.65 + (avg - 2.0) * 0.25)


def _frequency_weight(frequency: str) -> float:
    return {"common": 0.9, "uncommon": 0.6, "rare": 0.3, "unknown": 0.4}.get(frequency, 0.4)


def _severity_weight(severity: str | None) -> float:
    return {"major": 0.95, "moderate": 0.7, "minor": 0.4}.get(severity or "", 0.5)


# Single shared instance — cheap to construct, but consistent with how
# ``drug_knowledge`` is exposed elsewhere.
drug_graph = DrugGraph()
