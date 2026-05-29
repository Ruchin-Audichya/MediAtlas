"""Source-agnostic ingestion pipeline.

The pipeline is a small orchestrator over four pluggable stages:

  load_raw -> normalize -> validate -> deduplicate -> upsert

Each call returns an ``IngestionResult`` with a quality report so callers can
gate ingestion on pre-defined thresholds. The pipeline is intentionally
synchronous and dataset-shape-agnostic; concrete stage implementations for
the bundled drug-knowledge JSON live in ``shared.ingestion.sources.json_seed``.

Design principles:
  - **No invented facts.** Stages may transform shape, never content.
  - **Provenance is mandatory.** Every record gets ``source`` and
    ``source_rank`` stamped at normalize time.
  - **Higher source_rank wins.** Upsert rules consult source_rank so a
    licensed dataset always overrides a seed.
  - **Hard validation, soft quality scoring.** Validation errors halt the
    pipeline. Quality scoring only annotates the result.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Generic, TypeVar

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Generic type aliases for stage signatures.
RawT = TypeVar("RawT")
NormT = TypeVar("NormT")


@dataclass(frozen=True)
class IngestionStage(Generic[RawT, NormT]):
    """A single named stage in the pipeline.

    The four required stages are referenced by name so a pipeline can omit
    them when not relevant (e.g., a CLI dry-run skips upsert). Custom stages
    can be added freely.
    """

    name: str
    runner: Callable[..., Any]


class QualityReport(BaseModel):
    """Quality metrics for a finished ingestion."""

    total_input: int = 0
    total_normalized: int = 0
    duplicates_removed: int = 0
    validation_errors: list[str] = Field(default_factory=list)
    completeness: float = Field(default=0.0, ge=0, le=1)
    consistency: float = Field(default=0.0, ge=0, le=1)
    overall_score: float = Field(default=0.0, ge=0, le=1)

    def passes(self, threshold: float = 0.6) -> bool:
        return self.overall_score >= threshold and not self.validation_errors


class IngestionResult(BaseModel):
    """Top-level result of an ingestion run."""

    source: str
    source_rank: int
    monographs_written: int = 0
    interactions_written: int = 0
    combinations_written: int = 0
    skipped: int = 0
    quality: QualityReport = Field(default_factory=QualityReport)
    notes: list[str] = Field(default_factory=list)


@dataclass
class IngestionPipeline:
    """Compose ingestion stages into a single run.

    Concrete callers wire stage callables in:

        pipeline = IngestionPipeline(
            load=load_raw,
            normalize=normalize,
            validate=validate,
            dedupe=dedupe,
            upsert=upsert,
        )
        result = pipeline.run(payload, source="seed", source_rank=1, write=False)
    """

    load: Callable[[Any], dict[str, Any]]
    normalize: Callable[[dict[str, Any], str, int], dict[str, Any]]
    validate: Callable[[dict[str, Any]], list[str]]
    dedupe: Callable[[dict[str, Any]], tuple[dict[str, Any], int]]
    upsert: Callable[[dict[str, Any]], tuple[int, int, int]] | None = None

    def run(
        self,
        payload: Any,
        *,
        source: str,
        source_rank: int = 1,
        write: bool = False,
    ) -> IngestionResult:
        notes: list[str] = []

        raw = self.load(payload)
        normalized = self.normalize(raw, source, source_rank)
        errors = self.validate(normalized)
        deduped, duplicates = self.dedupe(normalized)
        report = self._score_quality(deduped, errors=errors, duplicates=duplicates)

        if errors:
            return IngestionResult(
                source=source,
                source_rank=source_rank,
                quality=report,
                notes=["validation failed; nothing was written", *notes],
            )

        if not write or self.upsert is None:
            notes.append("dry run; nothing was written")
            return IngestionResult(
                source=source,
                source_rank=source_rank,
                quality=report,
                notes=notes,
            )

        try:
            mono_count, itx_count, combo_count = self.upsert(deduped)
        except Exception as exc:  # noqa: BLE001
            logger.exception("ingestion_upsert_failed", extra={"source": source})
            return IngestionResult(
                source=source,
                source_rank=source_rank,
                quality=report,
                notes=[f"upsert failed: {exc!r}", *notes],
            )

        return IngestionResult(
            source=source,
            source_rank=source_rank,
            monographs_written=mono_count,
            interactions_written=itx_count,
            combinations_written=combo_count,
            quality=report,
            notes=notes,
        )

    @staticmethod
    def _score_quality(
        normalized: dict[str, Any],
        *,
        errors: list[str],
        duplicates: int,
    ) -> QualityReport:
        monos = normalized.get("monographs", [])
        interactions = normalized.get("interactions", [])
        combinations = normalized.get("combinations", {})

        # Completeness: fraction of monographs that carry uses, side_effects,
        # warnings, and a drug class. Higher is better.
        if monos:
            score_each: list[float] = []
            for mono in monos:
                fields_present = 0
                if mono.get("uses"):
                    fields_present += 1
                if mono.get("side_effects"):
                    fields_present += 1
                if mono.get("warnings"):
                    fields_present += 1
                if mono.get("drug_class"):
                    fields_present += 1
                score_each.append(fields_present / 4.0)
            completeness = sum(score_each) / len(score_each)
        else:
            completeness = 0.0

        # Consistency: every interaction references a known ingredient and
        # every combination component has a monograph.
        ingredient_keys = {mono.get("ingredient") for mono in monos}
        bad_refs = 0
        total_refs = 0
        for itx in interactions:
            for side in (itx.get("a"), itx.get("b")):
                total_refs += 1
                if side not in ingredient_keys:
                    bad_refs += 1
        for components in combinations.values():
            for comp in components or []:
                total_refs += 1
                if comp not in ingredient_keys:
                    bad_refs += 1
        consistency = 1.0 if total_refs == 0 else 1.0 - (bad_refs / total_refs)

        overall = round(min(1.0, completeness * 0.5 + consistency * 0.5), 4)
        return QualityReport(
            total_input=len(monos),
            total_normalized=len(monos),
            duplicates_removed=duplicates,
            validation_errors=errors,
            completeness=round(completeness, 4),
            consistency=round(consistency, 4),
            overall_score=overall,
        )
