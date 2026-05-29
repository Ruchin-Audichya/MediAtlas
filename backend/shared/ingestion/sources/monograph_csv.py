"""Generic CSV adapter for ingredient monographs.

Converts a flat CSV (one row per active ingredient) into the same payload
shape the rest of the ingestion pipeline expects (``monographs``,
``interactions``, ``combinations``). The same ``json_seed.normalize`` /
``json_seed.validate`` / ``json_seed.deduplicate`` stages then run on the
result, so a CSV-sourced dataset goes through identical validation as the
bundled JSON seed.

Expected columns (case-insensitive; any subset is acceptable):

    ingredient,             # required
    drug_class,
    aliases,                # pipe-separated
    uses,                   # pipe-separated
    mechanism,
    side_effects,           # pipe-separated entries of ``effect:frequency``
    contraindications,      # pipe-separated
    warnings,               # pipe-separated
    dosage_forms,           # pipe-separated
    prescription_required,  # bool-ish: True/False/Yes/No
    dosing_note

A companion "interactions CSV" can be supplied separately with columns
``a, b, severity, mechanism, recommendation`` and stitched in via
``payload_from_csvs``.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

VALID_FREQUENCY = {"common", "uncommon", "rare", "unknown"}
VALID_SEVERITY = {"minor", "moderate", "major"}


def _split_pipe(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split("|") if item and item.strip()]


def _bool(value: str | None) -> bool:
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "yes", "1", "y"}


def _parse_side_effects(value: str | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for entry in _split_pipe(value):
        if ":" in entry:
            effect, frequency = entry.rsplit(":", 1)
            frequency = frequency.strip().lower()
            if frequency not in VALID_FREQUENCY:
                frequency = "unknown"
        else:
            effect, frequency = entry, "unknown"
        effect = effect.strip()
        if effect:
            out.append({"effect": effect, "frequency": frequency})
    return out


def _row_to_monograph(row: dict[str, Any]) -> dict[str, Any] | None:
    """Convert one CSV row into a monograph-shaped dict.

    Header keys are matched case-insensitively. Returns ``None`` when the
    row has no ``ingredient`` value.
    """
    lower = {
        (key or "").lower().strip(): value
        for key, value in row.items()
        if key is not None
    }
    ingredient = (lower.get("ingredient") or "").strip()
    if not ingredient:
        return None
    return {
        "ingredient": ingredient,
        "drug_class": (lower.get("drug_class") or "").strip() or None,
        "aliases": _split_pipe(lower.get("aliases")),
        "uses": _split_pipe(lower.get("uses")),
        "mechanism": (lower.get("mechanism") or "").strip() or None,
        "side_effects": _parse_side_effects(lower.get("side_effects")),
        "contraindications": _split_pipe(lower.get("contraindications")),
        "warnings": _split_pipe(lower.get("warnings")),
        "dosage_forms": _split_pipe(lower.get("dosage_forms")),
        "prescription_required": _bool(lower.get("prescription_required")),
        "dosing_note": (lower.get("dosing_note") or "").strip() or None,
    }


def _row_to_interaction(row: dict[str, Any]) -> dict[str, Any] | None:
    lower = {
        (key or "").lower().strip(): value
        for key, value in row.items()
        if key is not None
    }
    a = (lower.get("a") or lower.get("ingredient_a") or "").strip()
    b = (lower.get("b") or lower.get("ingredient_b") or "").strip()
    severity = (lower.get("severity") or "").strip().lower()
    if not a or not b:
        return None
    return {
        "a": a,
        "b": b,
        "severity": severity,
        "mechanism": (lower.get("mechanism") or "").strip() or None,
        "recommendation": (lower.get("recommendation") or "").strip() or None,
    }


def load_monograph_csv(path: str | Path) -> list[dict[str, Any]]:
    csv_path = Path(path)
    monographs: list[dict[str, Any]] = []
    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            mono = _row_to_monograph(row)
            if mono is not None:
                monographs.append(mono)
    return monographs


def load_interaction_csv(path: str | Path) -> list[dict[str, Any]]:
    csv_path = Path(path)
    interactions: list[dict[str, Any]] = []
    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            itx = _row_to_interaction(row)
            if itx is not None:
                interactions.append(itx)
    return interactions


def payload_from_csvs(
    monograph_csv: str | Path,
    *,
    interaction_csv: str | Path | None = None,
    combinations: dict[str, list[str]] | None = None,
    schema_version: int = 1,
) -> dict[str, Any]:
    """Build the pipeline payload from one or two CSVs.

    Returns a dict shaped exactly like the bundled JSON seed, ready to feed
    into ``json_seed.normalize`` and the rest of the pipeline stages.
    """
    return {
        "schema_version": schema_version,
        "monographs": load_monograph_csv(monograph_csv),
        "interactions": (
            load_interaction_csv(interaction_csv) if interaction_csv else []
        ),
        "combinations": dict(combinations or {}),
    }


def merge_payloads(
    base: dict[str, Any], extra: dict[str, Any]
) -> dict[str, Any]:
    """Merge two pipeline payloads. ``extra`` wins on collision.

    Useful when bootstrapping with the bundled seed plus a new CSV in one
    pipeline run; saves callers from running two pipelines.
    """
    monos: dict[str, dict[str, Any]] = {
        m["ingredient"]: m for m in base.get("monographs", [])
    }
    for mono in extra.get("monographs", []):
        monos[mono["ingredient"]] = mono

    interactions: dict[frozenset[str], dict[str, Any]] = {
        frozenset({i["a"], i["b"]}): i
        for i in base.get("interactions", [])
        if i.get("a") and i.get("b")
    }
    for itx in extra.get("interactions", []):
        if itx.get("a") and itx.get("b"):
            interactions[frozenset({itx["a"], itx["b"]})] = itx

    combinations = dict(base.get("combinations", {}))
    combinations.update(extra.get("combinations", {}))

    return {
        "schema_version": max(
            int(base.get("schema_version", 1)),
            int(extra.get("schema_version", 1)),
        ),
        "monographs": list(monos.values()),
        "interactions": list(interactions.values()),
        "combinations": combinations,
    }
