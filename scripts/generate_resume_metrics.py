from __future__ import annotations

import asyncio
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.db.mongo import mongo_manager


ROOT = Path(__file__).resolve().parents[1]


async def mongo_counts() -> dict[str, int | None]:
    try:
        mongo_manager.connect()
        db = mongo_manager.db
        return {
            "pharmacies": await db.pharmacies.count_documents({}),
            "inventory_records": await db.inventory.count_documents({}),
            "inventory_updates_processed": await db.raw_events.count_documents({"type": "StockUpdated"}),
            "low_stock_alerts": await db.stock_alerts.count_documents({}),
            "restock_completed_events": await db.raw_events.count_documents({"type": "RestockCompleted"}),
            "disease_outbreaks": await db.disease_outbreaks.count_documents({}),
            "webhook_deliveries": await db.webhook_deliveries.count_documents({}),
        }
    except Exception:
        return {
            "pharmacies": None,
            "inventory_records": None,
            "inventory_updates_processed": None,
            "low_stock_alerts": None,
            "restock_completed_events": None,
            "disease_outbreaks": None,
            "webhook_deliveries": None,
        }
    finally:
        await mongo_manager.close()


def model_metrics() -> dict[str, Any]:
    metrics_path = ROOT / "ml" / "models" / "metrics.json"
    if not metrics_path.exists():
        return {"forecast_mape_percent": None, "forecast_rmse": None, "best_model": None}
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    best_model = data.get("best_model")
    best_metrics = data.get("metrics", {}).get(best_model, {}) if best_model else {}
    return {
        "forecast_mape_percent": best_metrics.get("mape"),
        "forecast_rmse": best_metrics.get("rmse"),
        "best_model": best_model,
    }


def load_test_metrics() -> dict[str, Any]:
    report_dir = ROOT / "load_tests" / "reports"
    stats_files = sorted(report_dir.glob("*_stats.csv")) if report_dir.exists() else []
    if not stats_files:
        return {"average_api_latency_ms": None, "requests_per_second": None, "error_rate_percent": None}
    latest = stats_files[-1]
    total_requests = 0
    weighted_latency = 0.0
    failures = 0
    rps = 0.0
    with latest.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("Name") == "Aggregated":
                total_requests = int(float(row.get("Request Count", 0) or 0))
                failures = int(float(row.get("Failure Count", 0) or 0))
                weighted_latency = float(row.get("Average Response Time", 0) or 0)
                rps = float(row.get("Requests/s", 0) or 0)
                break
    error_rate = (failures / total_requests * 100) if total_requests else None
    return {
        "average_api_latency_ms": round(weighted_latency, 2) if total_requests else None,
        "requests_per_second": round(rps, 2) if total_requests else None,
        "error_rate_percent": round(error_rate, 3) if error_rate is not None else None,
    }


def derived_metrics(counts: dict[str, int | None]) -> dict[str, float | None]:
    alerts = counts.get("low_stock_alerts")
    restocks = counts.get("restock_completed_events")
    if alerts is None or restocks is None or alerts == 0:
        recovery_rate = None
    else:
        recovery_rate = round(min(100.0, restocks / alerts * 100), 2)
    return {"restock_recovery_rate_percent": recovery_rate}


async def generate_metrics() -> dict[str, Any]:
    counts = await mongo_counts()
    metrics = {
        "generated_at": datetime.now(UTC).isoformat(),
        **counts,
        **derived_metrics(counts),
        **model_metrics(),
        **load_test_metrics(),
    }
    return metrics


def format_value(value: Any) -> str:
    if value is None:
        return "not available; run the relevant seed, simulation, training, or load test"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


async def write_report(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    metrics = await generate_metrics()
    (output_dir / "resume_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    markdown = ["# MediAtlas Resume Metrics", ""]
    for key, value in metrics.items():
        markdown.append(f"- {key.replace('_', ' ').title()}: {format_value(value)}")
    (output_dir / "resume_metrics.md").write_text("\n".join(markdown), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(write_report(ROOT / "docs" / "reports"))
    print("wrote=docs/reports/resume_metrics.json")

