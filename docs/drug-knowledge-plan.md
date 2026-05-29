# Drug Knowledge World-Model Plan

Goal: make MediAtlas a **drug knowledge world model** that any AI app can query for
reference drug data — side effects, drug-drug interactions, contraindications,
warnings, uses, dosage forms/strengths, and prescription status — alongside the
existing inventory/availability intelligence.

This extends, and does not replace, the operational layer. An AI app can now answer
both "can the user get this near them?" (availability) and "what should I know about
this drug and its combinations?" (knowledge) from one platform.

---

## 1. Design principles

1. **Facts live in a dataset, not in logic.** Monographs and interactions live in a
   versioned, provenanced dataset (`backend/shared/data/drug_knowledge_seed.json`).
   Code loads, validates, and serves them. This honors the "do not hardcode medical
   facts" rule and means authoritative sources can replace the seed via the same
   ingestion path.
2. **Model interactions at the molecule (active-ingredient) level.** Interactions are
   a property of molecules, not brands. Modeling at the ingredient level means every
   brand (Dolo650, Crocin, Calpol) inherits Paracetamol's monograph and interactions
   automatically, and combination drugs decompose into their components.
3. **Reference data only — safety reasoning stays with the consumer.** MediAtlas
   returns structured facts and qualitative guidance. It does not give patient-specific
   advice, dosing decisions, or diagnoses. The consuming AI app (e.g., MediFast) owns
   the safety layer and final wording.
4. **Ingestion-ready, provenance-first.** Every record carries `source`,
   `source_rank`, and `last_updated`. The seed is rank 1 ("seed_reference"); real
   licensed datasets ingest at higher rank and win on merge.

> Production note: the bundled seed uses widely-documented, textbook-level
> pharmacology for common medicines so the platform is useful out of the box. For a
> production healthcare deployment, replace/augment it with an authoritative licensed
> source (RxNorm, openFDA, DrugBank, or a national formulary) through the ingestion
> pipeline. Treat the seed as reference scaffolding, not a clinical authority.

---

## 2. Data model

### Ingredient monograph (keyed by canonical ingredient name)
- `ingredient`, `aliases`
- `drug_class` (therapeutic class)
- `uses` (indications / what it treats)
- `mechanism` (short)
- `side_effects`: list of `{effect, frequency}` where frequency ∈ {common, uncommon, rare}
- `contraindications`: conditions where the drug should be avoided
- `warnings`: precautions (pregnancy, liver, kidney, alcohol, elderly, etc.)
- `dosage_forms`, `prescription_required`
- `dosing_note` (qualitative, reference only)
- provenance: `source`, `source_rank`, `last_updated`

### Combination decomposition
- `combinations`: maps a multi-molecule active-ingredient string (e.g.
  `"Ibuprofen Paracetamol"`) to its component ingredients (`["Ibuprofen", "Paracetamol"]`).

### Drug-drug interaction (ingredient ↔ ingredient)
- `a`, `b` (canonical ingredient names, order-independent)
- `severity` ∈ {minor, moderate, major}
- `mechanism`, `recommendation` (qualitative)
- provenance

---

## 3. API surface (new)

All under `/api/v1`, JWT-protected.

| Endpoint | Purpose |
|---|---|
| `GET /drug/info?q=<medicine>` | Full monograph for a resolved medicine (merges component ingredients for combos; includes brands, uses, side effects, interactions-with list, warnings) |
| `GET /drug/interactions?medicines=Dolo650,Combiflam,Ecosprin` | Pairwise interaction report across a medicine list — the key feature for checking a user's medication set |

These compose with `/availability`: an AI app can resolve a medicine, check stock,
and pull its monograph + interaction profile, all from one platform.

## 4. SDK

- `client.get_drug_info(q)` → monograph
- `client.check_interactions(["Dolo650", "Combiflam"])` → interaction report

Both use the same graceful-fallback envelope as the rest of the SDK.

## 5. Ingestion & validation

- `scripts/ingest_drug_knowledge.py` validates the dataset and upserts into Mongo
  `drug_knowledge` and `drug_interactions` collections (idempotent, provenance-stamped).
- Validation (hard-fail): schema/bounds, interactions reference known ingredients,
  combination components have monographs, no duplicate ingredient keys, severity enum valid.
- At serving time the `DrugKnowledgeBase` loads from the bundled seed; a future flag
  can prefer Mongo-ingested data when present (real feed > seed by `source_rank`).

## 6. Boundaries (what stays out)

- No patient-specific dosing, no diagnosis, no "should this patient take X".
- No allergy reasoning against a specific patient — MediAtlas exposes contraindication
  *data*; the consumer reasons about the specific user.
- No conversational text.

## 7. Phasing

- **Now (this change):** schema, seed dataset, knowledge base, `/drug/info`,
  `/drug/interactions`, SDK, ingestion script, validation, tests, docs.
- **Next:** ingest an authoritative dataset at higher `source_rank`; add ATC codes;
  add severity-graded interaction evidence levels; expose a `/drug/search` faceted by
  class/use.
