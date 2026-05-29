"""Dataset ingestion framework.

A small, source-agnostic pipeline for loading external drug knowledge into the
existing storage layer. Every ingestion goes through:

  load_raw -> normalize -> validate -> deduplicate -> score quality -> upsert

Each stage is a swappable function so new sources (RxNorm, openFDA, DrugBank,
national formularies) can plug in without touching the consumer code.
"""

from shared.ingestion.framework import (
    IngestionPipeline,
    IngestionResult,
    IngestionStage,
    QualityReport,
)

__all__ = [
    "IngestionPipeline",
    "IngestionResult",
    "IngestionStage",
    "QualityReport",
]
