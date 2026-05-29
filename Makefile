.PHONY: setup start connect status test lint sample-data train seed-medicines validate-intelligence ingest-drug-knowledge

setup:
	python bootstrap.py

start:
	python -m mediatlas up

connect:
	python -m mediatlas connect

status:
	python -m mediatlas status

mcp:
	python -m mediatlas mcp

test:
	pytest

lint:
	ruff check backend tests ml

sample-data:
	python ml/features/build_features.py

seed-medicines:
	python scripts/seed_medicines.py

validate-intelligence:
	python scripts/validate_medicine_intelligence.py

ingest-drug-knowledge:
	python scripts/ingest_drug_knowledge.py --write

train:
	python ml/training/train_demand_forecast.py
