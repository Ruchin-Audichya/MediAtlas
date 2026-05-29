"""``python -m mediatlas`` entry point.

Provides the one-command end-to-end MediAtlas experience:

    python -m mediatlas up      # full bootstrap + auto-provision client account
    python -m mediatlas connect # provision/refresh a service account and print env vars
    python -m mediatlas status  # check whether services are healthy

The ``up`` flow runs the existing bootstrap (containers + seed + drug-knowledge
ingestion + service start), then ensures a MediFast service account exists and
prints a copy-paste env block that any AI app can drop in to auto-connect via
``MediAtlasEngine``.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def _import_bootstrap():
    sys.path.insert(0, str(ROOT))
    import bootstrap  # noqa: WPS433 -- import is intentional and lazy

    return bootstrap


def _wait_for_gateway(base_url: str, deadline_seconds: int = 90) -> bool:
    deadline = time.time() + deadline_seconds
    while time.time() < deadline:
        try:
            with urlopen(f"{base_url}/health", timeout=3) as response:
                if response.status == 200:
                    return True
        except URLError:
            time.sleep(2)
    return False


def _provision_service_account(base_url: str) -> tuple[str, str, str | None]:
    """Make sure the default MediFast service account exists, return creds + token."""
    sys.path.insert(0, str(ROOT / "backend"))
    from integrations.client_sdk import MediAtlasClient  # noqa: WPS433

    email = os.getenv("MEDIATLAS_SERVICE_EMAIL", "medifast-service@mediatlas.local")
    password = os.getenv("MEDIATLAS_SERVICE_PASSWORD", "MediFastServicePassword!2026")

    with MediAtlasClient(base_url) as client:
        # Try login first; register only if needed.
        login = client.login(email, password)
        token = login.get("access_token") if isinstance(login, dict) else None
        if not token:
            try:
                client.register(email, password, role="Consumer")
            except Exception:  # noqa: BLE001
                pass
            login = client.login(email, password)
            token = login.get("access_token") if isinstance(login, dict) else None
    return email, password, token


def _print_connection_block(base_url: str, email: str, password: str) -> None:
    print()
    print("─" * 72)
    print("MediAtlas is up. Connect any AI app (e.g. MediFast) with these env vars:")
    print("─" * 72)
    print(f"  MEDIATLAS_BASE_URL={base_url}")
    print(f"  MEDIATLAS_SERVICE_EMAIL={email}")
    print(f"  MEDIATLAS_SERVICE_PASSWORD={password}")
    print()
    print("In the consuming app:")
    print("  from integrations.client_sdk import MediAtlasEngine")
    print("  engine = MediAtlasEngine.from_env()")
    print("  packet = engine.context('Dolo', latitude=19.076, longitude=72.8777, city='Mumbai')")
    print("─" * 72)


def cmd_up(args: argparse.Namespace) -> int:
    bootstrap = _import_bootstrap()
    bootstrap.ensure_env()
    bootstrap.install_dependencies(args.skip_install)
    bootstrap.start_infrastructure(args.skip_docker)
    bootstrap.seed_data(args.pharmacies, args.inventory, args.skip_seed)
    bootstrap.validate_intelligence()
    bootstrap.start_services(args.skip_docker)
    bootstrap.verify_health(args.skip_health or args.skip_docker)

    base_url = os.getenv("MEDIATLAS_BASE_URL", "http://localhost:8000")
    if not _wait_for_gateway(base_url):
        print(f"[mediatlas] gateway not reachable at {base_url}; skipping service-account provisioning")
        return 0
    try:
        email, password, _ = _provision_service_account(base_url)
        _print_connection_block(base_url, email, password)
    except Exception as exc:  # noqa: BLE001
        print(f"[mediatlas] service-account provisioning skipped: {exc!r}")
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    base_url = args.base_url or os.getenv("MEDIATLAS_BASE_URL", "http://localhost:8000")
    if not _wait_for_gateway(base_url, deadline_seconds=10):
        print(f"[mediatlas] gateway not reachable at {base_url}")
        return 1
    email, password, token = _provision_service_account(base_url)
    if not token:
        print("[mediatlas] failed to obtain access token")
        return 2
    _print_connection_block(base_url, email, password)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    base_url = args.base_url or os.getenv("MEDIATLAS_BASE_URL", "http://localhost:8000")
    targets = {
        "gateway": f"{base_url}/health",
        "readiness": f"{base_url}/readiness",
    }
    ok = True
    for name, url in targets.items():
        try:
            with urlopen(url, timeout=3) as response:
                status = "ok" if response.status == 200 else f"http {response.status}"
        except URLError as exc:
            status = f"unreachable ({exc.__class__.__name__})"
            ok = False
        print(f"  {name:10s} {url}  ->  {status}")
    return 0 if ok else 1


def cmd_mcp(args: argparse.Namespace) -> int:
    """Run the MediAtlas MCP server on stdio.

    Designed to be launched by an MCP-aware client (Claude Desktop, Cursor,
    any future MCP agent). The server reads JSON-RPC messages on stdin and
    writes responses on stdout, so we keep all human output on stderr.
    """
    sys.path.insert(0, str(ROOT / "backend"))
    from integrations.mcp_server.server import MediAtlasMCPServer  # noqa: WPS433

    if args.base_url:
        os.environ["MEDIATLAS_BASE_URL"] = args.base_url
    if args.service_email:
        os.environ["MEDIATLAS_SERVICE_EMAIL"] = args.service_email
    if args.service_password:
        os.environ["MEDIATLAS_SERVICE_PASSWORD"] = args.service_password

    print("[mediatlas-mcp] starting; reading JSON-RPC from stdin", file=sys.stderr)
    MediAtlasMCPServer().serve_forever()
    return 0
    targets = {
        "gateway": f"{base_url}/health",
        "readiness": f"{base_url}/readiness",
    }
    ok = True
    for name, url in targets.items():
        try:
            with urlopen(url, timeout=3) as response:
                status = "ok" if response.status == 200 else f"http {response.status}"
        except URLError as exc:
            status = f"unreachable ({exc.__class__.__name__})"
            ok = False
        print(f"  {name:10s} {url}  ->  {status}")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="mediatlas", description="MediAtlas one-command CLI.")
    sub = parser.add_subparsers(dest="command")

    p_up = sub.add_parser("up", help="Full bootstrap + provision client service account.")
    p_up.add_argument("--skip-install", action="store_true")
    p_up.add_argument("--skip-docker", action="store_true")
    p_up.add_argument("--skip-seed", action="store_true")
    p_up.add_argument("--skip-health", action="store_true")
    p_up.add_argument("--pharmacies", type=int, default=10_000)
    p_up.add_argument("--inventory", type=int, default=100_000)
    p_up.set_defaults(func=cmd_up)

    p_connect = sub.add_parser("connect", help="Provision/refresh a service account and print env vars.")
    p_connect.add_argument("--base-url", default=None)
    p_connect.set_defaults(func=cmd_connect)

    p_status = sub.add_parser("status", help="Health-check the running platform.")
    p_status.add_argument("--base-url", default=None)
    p_status.set_defaults(func=cmd_status)

    p_mcp = sub.add_parser(
        "mcp",
        help="Run the MediAtlas MCP server on stdio (for Claude Desktop, Cursor, etc.).",
    )
    p_mcp.add_argument("--base-url", default=None, help="Override MEDIATLAS_BASE_URL.")
    p_mcp.add_argument("--service-email", default=None, help="Override service account email.")
    p_mcp.add_argument("--service-password", default=None, help="Override service account password.")
    p_mcp.set_defaults(func=cmd_mcp)

    args = parser.parse_args()
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
