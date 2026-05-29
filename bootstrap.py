from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
PYTHON = sys.executable


def run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print(f"[mediatlas] {' '.join(command)}")
    return subprocess.run(command, cwd=ROOT, check=check)


def docker_available() -> bool:
    return shutil.which("docker") is not None


def ensure_env() -> None:
    env_path = ROOT / ".env"
    example = ROOT / ".env.example"
    if not env_path.exists():
        shutil.copyfile(example, env_path)
        print("[mediatlas] created .env from .env.example")


def install_dependencies(skip_install: bool) -> None:
    if skip_install:
        return
    run([PYTHON, "-m", "pip", "install", "--upgrade", "pip"])
    run([PYTHON, "-m", "pip", "install", "-e", ".[dev]"])


def start_infrastructure(skip_docker: bool) -> None:
    if skip_docker:
        return
    if not docker_available():
        raise RuntimeError("Docker is required unless --skip-docker is used.")
    run(["docker", "compose", "up", "-d", "mongo", "postgres", "redis", "chromadb"])


def seed_data(pharmacies: int, inventory: int, skip_seed: bool) -> None:
    if skip_seed:
        return
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "backend")
    commands = [
        [PYTHON, "scripts/seed_medicines.py"],
        [PYTHON, "scripts/ingest_drug_knowledge.py", "--write"],
        [PYTHON, "backend/services/pharmacy-service/app/scripts/seed_pharmacies.py", "--count", str(pharmacies)],
        [PYTHON, "backend/services/inventory-service/app/scripts/seed_inventory.py", "--records", str(inventory)],
    ]
    for command in commands:
        print(f"[mediatlas] {' '.join(command)}")
        subprocess.run(command, cwd=ROOT, env=env, check=True)


def validate_intelligence() -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "backend")
    commands = [
        [PYTHON, "scripts/validate_medicine_intelligence.py"],
        [PYTHON, "scripts/ingest_drug_knowledge.py"],
    ]
    for command in commands:
        print(f"[mediatlas] {' '.join(command)}")
        subprocess.run(command, cwd=ROOT, env=env, check=True)


def start_services(skip_docker: bool) -> None:
    if skip_docker:
        print("[mediatlas] skipped service startup; run uvicorn manually or use Docker Compose.")
        return
    run(["docker", "compose", "up", "-d", "--build"])


def verify_health(skip_health: bool) -> None:
    if skip_health:
        return
    targets = {
        "gateway": "http://localhost:8000/health",
        "pharmacy": "http://localhost:8002/health",
        "inventory": "http://localhost:8003/health",
        "forecast": "http://localhost:8004/health",
        "substitute": "http://localhost:8005/health",
    }
    deadline = time.time() + 120
    pending = dict(targets)
    while pending and time.time() < deadline:
        for name, url in list(pending.items()):
            try:
                with urlopen(url, timeout=3) as response:
                    if response.status == 200:
                        print(f"[mediatlas] {name} health ok")
                        pending.pop(name)
            except URLError as exc:
                print(f"[mediatlas] waiting for {name}: {exc.__class__.__name__}")
        if pending:
            time.sleep(3)
    if pending:
        raise RuntimeError(f"health checks failed for: {', '.join(pending)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bootstrap MediAtlas locally.")
    parser.add_argument("--skip-install", action="store_true")
    parser.add_argument("--skip-docker", action="store_true")
    parser.add_argument("--skip-seed", action="store_true")
    parser.add_argument("--skip-health", action="store_true")
    parser.add_argument("--pharmacies", type=int, default=10_000)
    parser.add_argument("--inventory", type=int, default=100_000)
    return parser.parse_args()


def provision_tenant(skip_seed: bool) -> None:
    """Ensure a default tenant + API key exist on first boot.

    Idempotent: when a key already exists this is effectively a no-op. We
    skip when the operator passed --skip-seed because they're explicitly
    asking for a hands-off run that keeps existing data untouched.
    """
    if skip_seed:
        return
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "backend")
    command = [PYTHON, "scripts/provision_tenant.py"]
    print(f"[mediatlas] {' '.join(command)}")
    # Best-effort: a fresh Mongo without our indexes can race on first boot.
    # We surface the failure but don't break setup.
    subprocess.run(command, cwd=ROOT, env=env, check=False)


def main() -> None:
    args = parse_args()
    ensure_env()
    install_dependencies(args.skip_install)
    start_infrastructure(args.skip_docker)
    seed_data(args.pharmacies, args.inventory, args.skip_seed)
    validate_intelligence()
    start_services(args.skip_docker)
    verify_health(args.skip_health or args.skip_docker)
    provision_tenant(args.skip_seed)
    print("[mediatlas] setup complete")


if __name__ == "__main__":
    main()
