# MediAtlas World Model — Overview

This document is the high-level overview of MediAtlas as a **healthcare world
model**. It is the architectural summary of how the platform serves both
operational ("can the user get this nearby?") and reference ("what is this
medicine, how safe is it?") questions from one external API.

---

## 1. What the world model contains

```
                            MediAtlas World Model
                            
  Identity                  Knowledge                  Operations
  --------                  ---------                  ----------
  Medicine resolver         Active-ingredient          Live inventory
  Brand → generic           monographs                 Pharmacy geosearch
  Symptom → medicine        Combinations              Demand forecast
  Aliases / typos           Drug-drug interactions    Substitute scoring
  Categories                Patient-safety facets      Pharmacy ranking
  Manufacturers             Drug-knowledge graph       Stock alerts / events

                           Composed Views
                           ---------------
                  AI Context Packet v2   User-Centric View
                  Fact Sheet (RAG)       Pharmacy Ranking (explainable)
                  Patient Safety Summary Graph subgraph
                  Combination Profile    Availability response
```

Every layer is a **read-only projection** of two sources of truth:

1. **The medicine catalog** (`backend/shared/models/medicine.py`)
   — branded products with active ingredients, manufacturers, category,
   side-effect profile, demand weight.
2. **The drug knowledge dataset** (`backend/shared/data/drug_knowledge_seed.json`)
   — per-ingredient monographs, ingredient-level combinations, pairwise
   interactions, all stamped with `source` + `source_rank` provenance.

There is intentionally **no separate graph database** and no parallel
ontology store. The graph view, the safety view, the fact sheet, and the
user-centric view are all materialized on demand from those two sources.

---

## 2. Entity types served

| Entity | Where | Notes |
|---|---|---|
| Medicine (brand) | catalog | resolved by `MedicineRegistry` |
| Brand | catalog | sibling of medicine |
| Generic | derived | merged across catalog by `active_ingredient` |
| Active ingredient (molecule) | knowledge dataset | the canonical key for monographs and interactions |
| Salt | aliases on monographs | (extension point for richer salt modeling) |
| Manufacturer | catalog | tuple per medicine |
| Category | catalog | retail-friendly buckets |
| Drug class | knowledge dataset | pharmacological class string |
| Symptom | curated mapping | `SYMPTOM_TO_MEDICINES` |
| Disease | (extension point) | currently surfaced via `disease_outbreaks` for forecast input only |
| Side effect | monograph | `{effect, frequency}` |
| Contraindication | monograph | string list |
| Warning | monograph | string list |
| Drug-drug interaction | knowledge dataset | `{a, b, severity, mechanism, recommendation}` |
| Pregnancy / age category | safety classifier | derived from monograph keywords |

Every entity above can be reached through the graph endpoint
(`GET /api/v1/drug/graph`) or as part of a packet (`GET /api/v1/ai/context`).

---

## 3. Relationships (graph view)

```
Medicine ─is_brand_of─► Brand
        ─has_generic──► Generic ─has_active_ingredient─► Active Ingredient
                                                              │
                                                              ├─in_drug_class─► Drug Class
                                                              ├─has_side_effect─► Side Effect (with frequency)
                                                              ├─has_contraindication─► Contraindication
                                                              ├─has_warning─► Warning
                                                              └─interacts_with─► Active Ingredient (with severity)
        ─in_category──► Category
        ─made_by──────► Manufacturer
        ─treats_symptom► Symptom
        ─substitute_of─► Medicine
        ─component_of──► Combination
```

Edges carry weights ∈ [0, 1] derived from frequency, severity, or relationship
type so consumers can filter for "strong" relationships.

---

## 4. Confidence scoring

MediAtlas exposes confidence at three layers, each with a clear definition:

1. **Resolution confidence** (`medicine.confidence`)
   — typo / alias / symbol matching strength from `MedicineRegistry`.
2. **Source rank** (`monograph.provenance.source_rank`)
   — provenance-based: 1 = seed, higher = authoritative ingestion.
3. **Packet confidence** (`packet.meta.confidence`)
   — composite blend of resolution + source rank − degradation haircut.

Specialized views (graph, safety, facts) carry their own confidence derived
from the same components, so a consumer can branch on confidence at any
layer.

---

## 5. Composed views — the AI surface

| View | Endpoint | What it bundles |
|---|---|---|
| **AI Context Packet v2** | `GET /api/v1/ai/context` | identity + summary + availability + drug + interactions + safety + facts + meta |
| **User-Centric View** | `GET /api/v1/ai/context/user-view` | one-liner + best pharmacy + alternatives + warnings + side effects + alert + tip |
| **Patient Safety** | `GET /api/v1/drug/safety` | common vs serious side effects + food/alcohol/pregnancy/breastfeeding/elderly/pediatric/driving |
| **Combination Profile** | `GET /api/v1/drug/combination` | per-ingredient contribution + propagated interactions |
| **Fact Sheet** | `GET /api/v1/drug/facts` | LLM-ready statements with category and provenance |
| **Graph Subgraph** | `GET /api/v1/drug/graph` | nodes + edges centered on a medicine |
| **Pharmacy Ranking** | `GET /api/v1/pharmacy/ranking` | per-factor breakdown + "A above B because…" explanations |
| **Availability** | `GET /api/v1/availability` | inventory + substitutes + forecast + summary |

---

## 6. Ingestion architecture

```
external dataset ─► load_raw ─► normalize ─► validate ─► dedupe ─► quality-score ─► upsert
                                                                                       │
                                                                                       ▼
                                                                              MongoDB (drug_knowledge,
                                                                              drug_interactions,
                                                                              drug_combinations)
```

- **Higher `source_rank` wins** on upsert collision.
- Validation is **hard** (errors halt the run); quality is **soft** (annotated
  on the result).
- Adding a new source = plugging in a new `load_raw` and `normalize` callable.
- See `docs/dataset-strategy.md` for the recommended licensed sources.

---

## 7. What this is **not**

- **Not a clinical decision support system.** No patient-specific reasoning,
  no diagnoses, no dosing decisions.
- **Not a conversational AI.** No prose generation, no Hinglish, no memory.
- **Not a full ontology.** RxNorm / SNOMED / ATC code mappings are an
  extension point, not implemented today.
- **Not a graph database.** The graph view is a projection over the existing
  storage to keep one source of truth.

These boundaries are the safety contract with consumers like MediFast: the
world model returns **reference data**, the consumer owns the rest.
