# MediAtlas Dataset & Data-Quality Strategy

Mission 6 deliverable. Principle: **do not hardcode medical facts.** Today the
catalog is a small curated seed (`MEDICINE_CATALOG`) used to make the system
runnable and demoable. This document describes how MediAtlas ingests real
datasets, validates them, deduplicates them, and keeps quality high — so the
in-process seed can be replaced by ingested data without changing API contracts.

---

## 1. Data domains

| Domain | Examples of real sources | Target store |
|---|---|---|
| Medicine / drug master | CDSCO/India drug lists, RxNorm, openFDA, manufacturer catalogs | `medicines` (Mongo) + registry index |
| Pharmaceutical attributes | Salt composition, ATC class, dosage forms, interactions | `medicines` enrichment |
| Inventory feeds | Pharmacy POS exports, distributor feeds, marketplace APIs | `inventory` (Mongo) |
| Pharmacy master | Store registries, geocoded locations, licenses | `pharmacies` (Mongo) |
| Demand / outbreak signals | Public health alerts, seasonality data | `disease_outbreaks`, feature warehouse |

---

## 2. Ingestion architecture (extends the existing Airflow path)

```
raw source ──► extract (idempotent) ──► staging (raw layer, PostgreSQL)
                                            │
                                            ▼
                              validate + normalize + dedupe (clean layer)
                                            │
                                            ▼
                          feature layer  ─┬─► registry index rebuild (medicines)
                                          └─► ML feature tables (forecasting)
```

- Reuse `pipelines/sql` (raw/clean/feature) and the Airflow DAG already in the repo.
- Every loader is **idempotent**: upsert by a stable natural key, never blind insert.
- Ingestion writes to staging first; promotion to `clean` only happens after validation passes.

### Stable keys
- Medicine: normalized name + active ingredient + strength → deterministic `medicine_id`.
- Pharmacy: license id (if available) else geocoded-name hash.
- Inventory: `pharmacy_id : medicine_name_normalized` (already used as Mongo `_id`).

---

## 3. Normalization strategy

Normalization is already the system's strength; the ingestion path should feed it,
not bypass it.

1. **Text normalization**: lowercase, strip non-alphanumerics (`normalize_text`).
2. **Brand ↔ generic mapping**: map every brand to its active ingredient; keep generic→brands index.
3. **Alias capture**: ingest known aliases/typos into the alias table; never invent them at query time only.
4. **Strength/form parsing**: extract `650`, `mg`, `syrup`, `gel` into structured fields.
5. **Unit/price normalization**: store price in a single currency + pack-size normalization.

Target: ingested rows produce the same `MedicineSearchResult` shape the registry
emits today, so downstream code is unchanged.

---

## 4. Validation strategy

Validation runs at two layers and **blocks promotion** on hard failures.

### 4.1 Schema validation (hard fail)
- Required fields present and typed (Pydantic models reused from `shared/schemas`).
- Bounds: `stock >= 0`, `price > 0`, `0 <= confidence <= 1`, valid enums.
- Referential integrity: every inventory row references a known pharmacy and a resolvable medicine.

### 4.2 Semantic validation (warn + quarantine)
- Duplicate normalized medicine names (already checked by `validate_medicine_intelligence.py`).
- Alias collisions across different medicines.
- Substitute links that point to unknown medicines or are empty.
- Expiry dates in the past on active inventory.
- Outlier prices (e.g., > 5× median for the same medicine) → quarantine for review.

The existing `scripts/validate_medicine_intelligence.py` is the seed of this layer
and should be extended to run inside the Airflow `clean` step, failing the DAG task
on hard errors and emitting metrics on soft ones.

---

## 5. Deduplication strategy

Layered, cheapest-first:

1. **Exact key dedupe**: collapse on the stable natural key (upsert).
2. **Normalized-name dedupe**: merge rows whose `normalize_text(name)` + active ingredient + strength match.
3. **Fuzzy dedupe (review queue)**: `SequenceMatcher`/token overlap above a threshold flags *candidate* duplicates for human/heuristic review rather than auto-merging — auto-merging brands is dangerous (e.g., different strengths).
4. **Survivorship rules**: when merging, prefer the record with the most complete fields, most recent `last_updated`, and a trusted source rank.

---

## 6. Data-quality scoring

Attach a per-record quality score so serving can prefer high-quality data and
analytics can track health over time.

| Signal | Weight |
|---|---|
| Completeness (required + enrichment fields present) | 0.35 |
| Source trust rank | 0.25 |
| Freshness (recency of `last_updated`) | 0.20 |
| Cross-source agreement | 0.20 |

Expose aggregate quality as a Prometheus gauge per domain; alert when it drops.

---

## 7. Replacing synthetic data with real feeds

The system is already shaped for this:
- API contracts are stable and typed → consumers don't change.
- The inventory simulator is just one **producer**; a real feed becomes another producer writing the same `InventoryItem` shape.
- The warehouse layers already separate raw/clean/feature, so real data flows through the same path.

Migration steps:
1. Point a loader at the real source, write to staging.
2. Run validation + dedupe; promote to `clean`.
3. Rebuild the registry index from `medicines` instead of the in-process seed.
4. Disable the simulator (or keep it only for non-real cities).
5. Keep `MEDICINE_CATALOG` as a fallback/bootstrap only.

---

## 8. Governance

- **Provenance**: every record carries `source`, `source_loaded_at`, `source_rank`.
- **Auditability**: raw layer is immutable; transformations are reproducible via Airflow.
- **Safety boundary**: MediAtlas stores operational + pharmaceutical attribute data. It does **not** store patient data — that stays in MediFast. No PHI crosses the boundary.
