"""Cloudflare Zero Trust (Access) origin JWT verification middleware."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import lru_cache
from typing import Any

import jwt
from django.conf import settings
from django.http import HttpRequest, HttpResponseBase, JsonResponse
from jwt.exceptions import InvalidTokenError, PyJWKClientConnectionError, PyJWKClientError

logger = logging.getLogger(__name__)

CF_ACCESS_JWT_HEADER = "Cf-Access-Jwt-Assertion"
SAFE_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
JWKS_CACHE_LIFESPAN_SECONDS = 3600
JWKS_FETCH_TIMEOUT_SECONDS = 5


def normalize_team_issuer(raw_domain: str) -> str:
    """Normalize a Cloudflare Access team domain into its canonical HTTPS issuer URL."""
    domain = raw_domain.strip().rstrip("/")
    if not domain:
        return ""
    if not domain.startswith(("https://", "http://")):
        domain = f"https://{domain}"
    return domain


def requires_cf_access(path: str, method: str) -> bool:
    """Return True if the request targets /admin/*, /api/studio/*, or a mutating /api/* route."""
    if path == "/admin" or path.startswith("/admin/"):
        return True
    if path == "/api/studio" or path.startswith("/api/studio/"):
        return True
    if path == "/api" or path.startswith("/api/"):
        return method.upper() not in SAFE_HTTP_METHODS
    return False


@lru_cache(maxsize=4)
def get_jwk_client(certs_url: str) -> jwt.PyJWKClient:
    """Return a cached PyJWKClient for a Cloudflare Access JWKS endpoint."""
    return jwt.PyJWKClient(
        certs_url,
        cache_jwk_set=True,
        lifespan=JWKS_CACHE_LIFESPAN_SECONDS,
        timeout=JWKS_FETCH_TIMEOUT_SECONDS,
    )


def verify_cf_access_jwt(token: str, *, team_domain: str, audience: str) -> dict[str, Any]:
    """Cryptographically verify a Cloudflare Access RS256 JWT against team JWKS."""
    issuer = normalize_team_issuer(team_domain)
    certs_url = f"{issuer}/cdn-cgi/access/certs"
    jwk_client = get_jwk_client(certs_url)
    signing_key = jwk_client.get_signing_key_from_jwt(token)

    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=audience,
        issuer=issuer,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


class CloudflareAccessMiddleware:
    """Enforce Cloudflare Zero Trust JWT checks on /admin/*, /api/studio/*, and mutating /api/*."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if not requires_cf_access(request.path, request.method or "GET"):
            return self.get_response(request)

        if settings.DEBUG and settings.CF_ACCESS_BYPASS_LOCAL:
            request.cf_access_claims = {"bypass": True}  # type: ignore[attr-defined]
            request.cf_access_email = "local-dev@localhost"  # type: ignore[attr-defined]
            return self.get_response(request)

        team_domain = normalize_team_issuer(settings.CF_ACCESS_TEAM_DOMAIN)
        audience = settings.CF_ACCESS_AUD.strip()
        if not team_domain or not audience:
            logger.error(
                "Cloudflare Access misconfigured: CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD "
                "must be set for protected route %s %s.",
                request.method,
                request.path,
            )
            return JsonResponse(
                {"detail": "Cloudflare Access origin verification is not configured."},
                status=503,
            )

        token = request.headers.get(CF_ACCESS_JWT_HEADER, "").strip()
        if not token:
            return JsonResponse(
                {"detail": "Cloudflare Access authentication required."},
                status=403,
            )

        try:
            claims = verify_cf_access_jwt(token, team_domain=team_domain, audience=audience)
        except PyJWKClientConnectionError:
            logger.exception("Failed to fetch Cloudflare Access JWKS from %s", team_domain)
            return JsonResponse(
                {"detail": "Unable to verify Cloudflare Access signing keys."},
                status=503,
            )
        except (InvalidTokenError, PyJWKClientError):
            logger.warning(
                "Rejected invalid Cloudflare Access JWT on %s %s",
                request.method,
                request.path,
            )
            return JsonResponse(
                {"detail": "Invalid Cloudflare Access token."},
                status=403,
            )

        email = str(claims.get("email", "")).strip()
        allowed_emails = getattr(settings, "CF_ACCESS_ALLOWED_EMAILS", ())
        if allowed_emails and email.lower() not in allowed_emails:
            logger.warning(
                "Rejected Cloudflare Access principal %r not in CF_ACCESS_ALLOWED_EMAILS on %s %s",
                email,
                request.method,
                request.path,
            )
            return JsonResponse(
                {"detail": "Cloudflare Access identity is not authorized for this garden."},
                status=403,
            )

        request.cf_access_claims = claims  # type: ignore[attr-defined]
        request.cf_access_email = email  # type: ignore[attr-defined]
        return self.get_response(request)
