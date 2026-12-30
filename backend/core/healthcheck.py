"""Container HEALTHCHECK helper that honors dynamic PORT and DJANGO_ALLOWED_HOSTS."""

from __future__ import annotations

import os
import urllib.error
import urllib.request


def resolve_healthcheck_host(raw_allowed_hosts: str) -> str:
    """Return the first concrete hostname from DJANGO_ALLOWED_HOSTS, else 127.0.0.1."""
    for entry in raw_allowed_hosts.split(","):
        candidate = entry.strip()
        if not candidate or candidate == "*":
            continue
        if candidate.startswith("."):
            candidate = candidate.lstrip(".")
        if candidate:
            return candidate
    return "127.0.0.1"


def run_healthcheck(
    port: str | None = None,
    allowed_hosts: str | None = None,
    timeout: float = 3.0,
) -> int:
    """Probe the local Gunicorn /api/health endpoint with a valid Host header."""
    raw_port = (port if port is not None else os.environ.get("PORT", "8000")).strip()
    try:
        resolved_port = int(raw_port)
    except ValueError:
        resolved_port = 8000

    raw_hosts = (
        allowed_hosts if allowed_hosts is not None else os.environ.get("DJANGO_ALLOWED_HOSTS", "")
    )
    host = resolve_healthcheck_host(raw_hosts)
    url = f"http://127.0.0.1:{resolved_port}/api/health"
    request = urllib.request.Request(url, headers={"Host": host})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 0 if response.status == 200 else 1
    except (urllib.error.URLError, OSError, TimeoutError):
        return 1


if __name__ == "__main__":
    raise SystemExit(run_healthcheck())
