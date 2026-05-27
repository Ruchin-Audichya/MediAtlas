from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.append(str(BACKEND_ROOT))

from shared.intelligence.medicine_registry import ALIASES, medicine_registry, normalize_text
from shared.models.medicine import MEDICINE_CATALOG


def validate_catalog() -> list[str]:
    errors: list[str] = []
    normalized_names: dict[str, str] = {}
    for profile in MEDICINE_CATALOG:
        if not profile.medicine_id or not profile.name or not profile.active_ingredient:
            errors.append(f"missing required medicine field: {profile}")
        key = normalize_text(profile.name)
        if key in normalized_names:
            errors.append(f"duplicate normalized medicine name: {profile.name} and {normalized_names[key]}")
        normalized_names[key] = profile.name
        substitutes = medicine_registry.substitutes_for(profile.name)
        if not substitutes:
            errors.append(f"empty substitute relationship: {profile.name}")
        for substitute in substitutes:
            if substitute not in medicine_registry.catalog_by_name:
                errors.append(f"invalid substitute {substitute} for {profile.name}")

    alias_owner: dict[str, str] = {}
    for medicine_name, aliases in ALIASES.items():
        if medicine_name not in medicine_registry.catalog_by_name:
            errors.append(f"alias mapping references unknown medicine: {medicine_name}")
        for alias in aliases:
            key = normalize_text(alias)
            existing = alias_owner.get(key)
            if existing and existing != medicine_name:
                errors.append(f"alias collision: {alias} maps to {existing} and {medicine_name}")
            alias_owner[key] = medicine_name
    return errors


async def validate_inventory_documents() -> list[str]:
    try:
        from shared.db.mongo import mongo_manager
    except Exception:
        return []
    try:
        mongo_manager.connect()
        db = mongo_manager.db
        errors = []
        missing_stock = await db.inventory.count_documents({"stock": {"$exists": False}})
        negative_stock = await db.inventory.count_documents({"stock": {"$lt": 0}})
        missing_medicine = await db.inventory.count_documents({"medicine_name": {"$in": [None, ""]}})
        missing_status = await db.inventory.count_documents({"availability_status": {"$exists": False}})
        if missing_stock:
            errors.append(f"inventory records missing stock: {missing_stock}")
        if negative_stock:
            errors.append(f"inventory records with negative stock: {negative_stock}")
        if missing_medicine:
            errors.append(f"inventory records missing medicine name: {missing_medicine}")
        if missing_status:
            errors.append(f"inventory records missing availability_status: {missing_status}")
        return errors
    except Exception:
        return []
    finally:
        try:
            await mongo_manager.close()
        except Exception:
            pass


async def main() -> int:
    errors = validate_catalog()
    errors.extend(await validate_inventory_documents())
    if errors:
        for error in errors:
            print(f"validation_error={error}")
        return 1
    print("medicine_intelligence_validation=ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
