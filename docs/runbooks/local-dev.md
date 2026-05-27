# Local Development Runbook

## One-Command Setup

```powershell
setup.bat
```

```bash
chmod +x setup.sh
./setup.sh
```

The setup script creates `.env`, installs Python dependencies, starts Docker services, seeds medicines, pharmacies, and inventory, then verifies service health checks.

## Python Bootstrap

```powershell
python bootstrap.py --pharmacies 10000 --inventory 100000
```

Useful switches:

```powershell
python bootstrap.py --skip-docker --skip-seed
python bootstrap.py --skip-health
python bootstrap.py --pharmacies 1000 --inventory 10000
```

## Manual Infrastructure

```powershell
docker compose up -d mongo postgres redis chromadb prometheus grafana
```

## Manual Seed

```powershell
$env:PYTHONPATH=(Resolve-Path backend).Path
python scripts/seed_medicines.py
python backend/services/pharmacy-service/app/scripts/seed_pharmacies.py --count 10000
python backend/services/inventory-service/app/scripts/seed_inventory.py --records 100000
```

## Run Frontend

```powershell
cd frontend
npm install
npm run dev
```

## Health Checks

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/readiness
```
