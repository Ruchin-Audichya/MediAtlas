.PHONY: setup test lint sample-data train seed-medicines validate-intelligence

setup:
	python bootstrap.py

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

train:
	python ml/training/train_demand_forecast.py
