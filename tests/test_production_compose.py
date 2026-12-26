from __future__ import annotations

import os
import subprocess
from pathlib import Path

from apps.api.routes.admin import router as admin_router
from apps.api.routes.auth import router as auth_router
from apps.api.routes.workspaces import router as workspaces_router

ROOT = Path(__file__).resolve().parents[1]


def test_production_compose_and_proxy_files_cover_required_services() -> None:
    compose = (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    caddy = (ROOT / "infra" / "Caddyfile").read_text(encoding="utf-8")
    api_dockerfile = (ROOT / "infra" / "Dockerfile.api.prod").read_text(encoding="utf-8")
    web_dockerfile = (ROOT / "infra" / "Dockerfile.web").read_text(encoding="utf-8")
    env_example = (ROOT / ".env.prod.example").read_text(encoding="utf-8")

    for service in ("caddy:", "web:", "api:", "worker:", "db:", "redis:", "backup:"):
        assert f"\n  {service}" in compose
    assert "80:80" in compose
    assert "443:443" in compose
    assert "5432:5432" not in compose
    assert "6379:6379" not in compose
    assert 'SESSION_COOKIE_SECURE: "true"' in compose
    assert "/var/run/docker.sock:/var/run/docker.sock" in compose
    assert "${DOMAIN:?Set DOMAIN in .env.prod}" in compose
    assert "${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env.prod}" in compose
    assert "${OPENCODE_API_KEY:?Set OPENCODE_API_KEY in .env.prod}" in compose
    assert "docker-cli" in api_dockerfile
    assert "--proxy-headers" in api_dockerfile
    assert "--forwarded-allow-ips=172.30.0.10" not in api_dockerfile
    assert "--forwarded-allow-ips=*" not in api_dockerfile
    assert "header_up X-Forwarded-For {remote_host}" in caddy
    assert 'SIGNUP_ENABLED: "false"' in compose
    assert 'TRUSTED_PROXY_IPS: "172.30.0.10"' in compose
    assert "172.30.0.10" in compose
    assert "ARG NEXT_PUBLIC_API_URL" in web_dockerfile

    for route in ("/auth/*", "/workspaces/*", "/admin/*", "/health", "/docs"):
        assert route in caddy
    assert "request_body" in caddy
    assert "max_size 25MB" in caddy
    assert "reverse_proxy api:8000" in caddy
    assert "reverse_proxy web:3000" in caddy

    for key in ("DOMAIN=", "POSTGRES_PASSWORD=", "OPENCODE_API_KEY=", "BACKUP_DIR="):
        assert key in env_example


def test_dev_compose_wires_docker_sandbox_and_shared_data_dir() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    api_dockerfile = (ROOT / "infra" / "Dockerfile.api").read_text(encoding="utf-8")
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")

    assert "docker-cli" in api_dockerfile
    assert "/var/run/docker.sock:/var/run/docker.sock" in compose
    assert "SANDBOX_IMAGE: vda-sandbox:local" in compose
    data_dir = "${DATA_DIR:-/srv/vda/data}"
    assert f"- {data_dir}:{data_dir}" in compose
    assert f"UPLOAD_DIR: {data_dir}/uploads" in compose
    assert f"ARTIFACT_ROOT: {data_dir}/artifacts" in compose
    assert "\n  uploads:\n" not in compose
    assert "DATA_DIR=/srv/vda/data" in env_example
    worker_block = compose.split("\n  worker:", 1)[1].split("\n  web:", 1)[0]
    assert "docker.sock" not in worker_block


def test_caddy_api_matcher_covers_every_api_route() -> None:
    caddy = (ROOT / "infra" / "Caddyfile").read_text(encoding="utf-8")
    matcher_line = next(
        line.strip() for line in caddy.splitlines() if line.strip().startswith("@api path ")
    )
    tokens = matcher_line.split()[2:]

    def matches(path: str) -> bool:
        return any(
            path.startswith(token[:-1]) if token.endswith("*") else path == token
            for token in tokens
        )

    api_paths = [
        "/auth/account",
        "/auth/login",
        "/auth/logout",
        "/auth/me",
        "/auth/signup",
        "/admin/evaluation-runs",
        "/health",
    ]
    for route in (auth_router.routes, admin_router.routes, workspaces_router.routes):
        for item in route:
            path = getattr(item, "path", None)
            if isinstance(path, str):
                api_paths.append(path)

    missing = [path for path in api_paths if not matches(path)]
    assert missing == []
    assert not matches("/workspaces-not-api")


def test_backup_script_once_creates_dump_and_honors_backup_dir(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pg_dump = bin_dir / "pg_dump"
    pg_dump.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    --file=*) file="${arg#--file=}" ;;\n'
        "  esac\n"
        "done\n"
        'printf "fake-dump" > "$file"\n',
        encoding="utf-8",
    )
    pg_dump.chmod(0o755)
    backup_dir = tmp_path / "backups"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "BACKUP_DIR": str(backup_dir),
        "PGDATABASE": "testdb",
    }
    result = subprocess.run(
        ["sh", str(ROOT / "infra" / "backup.sh"), "once"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    dumps = list(backup_dir.glob("testdb_*.dump"))
    assert len(dumps) == 1
    assert dumps[0].read_text(encoding="utf-8") == "fake-dump"
    assert list(backup_dir.glob("*.tmp")) == []
