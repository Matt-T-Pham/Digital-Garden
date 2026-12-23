"""Unit tests for Django core settings, SQLite PRAGMAs/IMMEDIATE, WhiteNoise, and Ninja API."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, connection
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import Client, override_settings

from core.settings import (
    _env_bool,
    _env_list,
    _resolve_secret_key,
    _resolve_sqlite_db_name,
)
from core.wsgi import application


def test_sqlite_database_isolated_in_data_directory() -> None:
    """Default SQLite path must reside inside backend/data/ and test DB must use :memory:."""
    default_db_path = Path(_resolve_sqlite_db_name(str(settings.DATA_DIR / "db.sqlite3"))).resolve()
    assert default_db_path.parent == (settings.BASE_DIR / "data").resolve()
    assert default_db_path.name == "db.sqlite3"
    assert default_db_path.parent != settings.BASE_DIR.resolve()

    if settings.SQLITE_DB_PATH != ":memory:" and "mode=memory" not in str(settings.SQLITE_DB_PATH):
        configured_path = Path(settings.SQLITE_DB_PATH).resolve()
        assert configured_path.parent == (settings.BASE_DIR / "data").resolve()

    assert settings.DATABASES["default"]["TEST"]["NAME"] == ":memory:"
    assert settings.DATABASES["default"]["OPTIONS"]["transaction_mode"] == "IMMEDIATE"


def test_resolve_sqlite_db_name_rejects_backend_root() -> None:
    """Placing db.sqlite3 directly in backend/ must fail fast with ImproperlyConfigured."""
    with pytest.raises(ImproperlyConfigured, match="must not reside directly in backend/"):
        _resolve_sqlite_db_name(str(settings.BASE_DIR / "db.sqlite3"))


def test_resolve_sqlite_db_name_allows_in_memory() -> None:
    """In-memory SQLite specifications are accepted without touching the filesystem."""
    assert _resolve_sqlite_db_name(":memory:") == ":memory:"
    uri = "file:testdb?mode=memory&cache=shared"
    assert _resolve_sqlite_db_name(uri) == uri


def test_resolve_secret_key_enforces_production_strength() -> None:
    """Production mode rejects empty, short, low-entropy, or django-insecure- secret keys."""
    with pytest.raises(ImproperlyConfigured, match="must be set"):
        _resolve_secret_key("", debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match="at least 50 characters"):
        _resolve_secret_key("too-short-secret", debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match=">=5 unique characters"):
        _resolve_secret_key("a" * 60, debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match="django-insecure-"):
        _resolve_secret_key(
            "django-insecure-0123456789abcdefghijklmnopqrstuvwxyz0123456789",
            debug=False,
            is_testing=False,
        )

    strong_key = "prod-key-0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    assert _resolve_secret_key(strong_key, debug=False, is_testing=False) == strong_key
    assert len(_resolve_secret_key("", debug=True, is_testing=False)) >= 50
    assert len(_resolve_secret_key("", debug=False, is_testing=True)) >= 50


def test_env_helpers_parse_booleans_and_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment parsing helpers handle whitespace, case, and fallbacks accurately."""
    monkeypatch.delenv("DG_TEST_BOOL", raising=False)
    assert _env_bool("DG_TEST_BOOL", default=True) is True
    assert _env_bool("DG_TEST_BOOL", default=False) is False

    for truthy in ("1", "true", "TRUE", " yes ", "On"):
        monkeypatch.setenv("DG_TEST_BOOL", truthy)
        assert _env_bool("DG_TEST_BOOL") is True

    for falsy in ("0", "false", "no", "off", ""):
        monkeypatch.setenv("DG_TEST_BOOL", falsy)
        assert _env_bool("DG_TEST_BOOL", default=True) is False

    monkeypatch.delenv("DG_TEST_LIST", raising=False)
    assert _env_list("DG_TEST_LIST", default=["a"]) == ["a"]

    monkeypatch.setenv("DG_TEST_LIST", " localhost , 127.0.0.1 , , backend ")
    assert _env_list("DG_TEST_LIST", default=[]) == ["localhost", "127.0.0.1", "backend"]


@pytest.mark.django_db
def test_django_test_connection_uses_in_memory_sqlite_with_pragmas() -> None:
    """Django's test runner uses an in-memory SQLite DB with PRAGMAs, FK checks, and FTS5."""
    db_name = str(connection.settings_dict["NAME"])
    assert db_name == ":memory:" or "mode=memory" in db_name

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA synchronous;")
        assert cursor.fetchone()[0] == 1  # NORMAL

        cursor.execute("PRAGMA foreign_keys;")
        assert cursor.fetchone()[0] == 1  # ON

        cursor.execute("PRAGMA busy_timeout;")
        assert cursor.fetchone()[0] == 5000

        cursor.execute("CREATE TEMP TABLE fk_parent (id INTEGER PRIMARY KEY);")
        cursor.execute(
            "CREATE TEMP TABLE fk_child ("
            "id INTEGER PRIMARY KEY, "
            "parent_id INTEGER NOT NULL REFERENCES fk_parent(id)"
            ");"
        )
        with pytest.raises(IntegrityError):
            cursor.execute("INSERT INTO fk_child (parent_id) VALUES (9999);")

        cursor.execute(
            "CREATE VIRTUAL TABLE temp_fts_check USING fts5(body, tokenize='porter unicode61');"
        )
        cursor.execute("INSERT INTO temp_fts_check(body) VALUES ('diving reefs in Monterey');")
        cursor.execute("SELECT body FROM temp_fts_check WHERE temp_fts_check MATCH 'dive';")
        assert cursor.fetchone()[0] == "diving reefs in Monterey"
        cursor.execute("DROP TABLE temp_fts_check;")


def test_in_memory_sqlite_fixture_supports_fts5_and_foreign_keys(
    in_memory_sqlite: sqlite3.Connection,
) -> None:
    """The shared in_memory_sqlite fixture provides an isolated DB with FTS5 and FK enforcement."""
    assert in_memory_sqlite.execute("PRAGMA foreign_keys;").fetchone()[0] == 1
    assert in_memory_sqlite.execute("PRAGMA busy_timeout;").fetchone()[0] == 5000

    in_memory_sqlite.execute("CREATE TABLE p (id INTEGER PRIMARY KEY);")
    in_memory_sqlite.execute("CREATE TABLE c (id INTEGER PRIMARY KEY, p_id INT REFERENCES p(id));")
    with pytest.raises(sqlite3.IntegrityError):
        in_memory_sqlite.execute("INSERT INTO c (p_id) VALUES (42);")


@pytest.mark.django_db
def test_file_backed_sqlite_connection_enforces_wal_and_pragmas(tmp_path: Path) -> None:
    """File-backed SQLite connections enforce WAL, synchronous=NORMAL, FK=ON, busy_timeout=5s."""
    test_db = tmp_path / "pragma_check.sqlite3"
    wrapper = DatabaseWrapper(
        {
            **settings.DATABASES["default"],
            "NAME": str(test_db),
        },
        alias="sqlite_pragma_test",
    )
    try:
        with wrapper.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode;")
            journal_mode = cursor.fetchone()[0]

            cursor.execute("PRAGMA synchronous;")
            synchronous = cursor.fetchone()[0]

            cursor.execute("PRAGMA foreign_keys;")
            foreign_keys = cursor.fetchone()[0]

            cursor.execute("PRAGMA busy_timeout;")
            busy_timeout = cursor.fetchone()[0]

        assert journal_mode.lower() == "wal"
        assert synchronous == 1  # NORMAL
        assert foreign_keys == 1  # ON
        assert busy_timeout == 5000
    finally:
        wrapper.close()


@pytest.mark.django_db
def test_sqlite_immediate_transaction_waits_on_busy_timeout_across_threads(tmp_path: Path) -> None:
    """Overlapping BEGIN IMMEDIATE transactions serialize via busy_timeout without lock errors."""
    test_db = tmp_path / "immediate_lock.sqlite3"
    db_config = {**settings.DATABASES["default"], "NAME": str(test_db)}
    setup_wrapper = DatabaseWrapper(db_config, alias="immediate_setup")
    try:
        with setup_wrapper.cursor() as cursor:
            cursor.execute("CREATE TABLE counter (id INTEGER PRIMARY KEY, val INTEGER NOT NULL);")
            cursor.execute("INSERT INTO counter (id, val) VALUES (1, 0);")
    finally:
        setup_wrapper.close()

    writer1_acquired = threading.Event()
    errors: list[Exception] = []

    def writer_one() -> None:
        wrapper = DatabaseWrapper(db_config, alias="immediate_w1")
        try:
            wrapper.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)
            with wrapper.cursor() as cursor:
                cursor.execute("SELECT val FROM counter WHERE id = 1;")
                val = cursor.fetchone()[0]
                writer1_acquired.set()
                time.sleep(0.15)
                cursor.execute("UPDATE counter SET val = %s WHERE id = 1;", [val + 1])
            wrapper.commit()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            wrapper.close()

    def writer_two() -> None:
        assert writer1_acquired.wait(timeout=2.0)
        wrapper = DatabaseWrapper(db_config, alias="immediate_w2")
        try:
            wrapper.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)
            with wrapper.cursor() as cursor:
                cursor.execute("SELECT val FROM counter WHERE id = 1;")
                val = cursor.fetchone()[0]
                cursor.execute("UPDATE counter SET val = %s WHERE id = 1;", [val + 1])
            wrapper.commit()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            wrapper.close()

    t1 = threading.Thread(target=writer_one)
    t2 = threading.Thread(target=writer_two)
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    assert not errors
    verify_wrapper = DatabaseWrapper(db_config, alias="immediate_verify")
    try:
        with verify_wrapper.cursor() as cursor:
            cursor.execute("SELECT val FROM counter WHERE id = 1;")
            assert cursor.fetchone()[0] == 2
    finally:
        verify_wrapper.close()


@pytest.mark.django_db
def test_whitenoise_serves_admin_static_assets_when_debug_false() -> None:
    """WhiteNoise serves Django Admin CSS with HTTP 200 even when DEBUG is False."""
    assert "whitenoise.middleware.WhiteNoiseMiddleware" in settings.MIDDLEWARE
    client = Client()
    with override_settings(DEBUG=False):
        response = client.get("/static/admin/css/base.css")
    try:
        assert response.status_code == 200
        assert "text/css" in response.headers["Content-Type"]
    finally:
        response.close()


@pytest.mark.django_db
def test_ninja_health_openapi_docs_and_admin_routes() -> None:
    """Health is public/exempt; OpenAPI/docs are 404 in prod; anonymous /admin/ is 403."""
    assert callable(application)

    with override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=True,
        CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
        CF_ACCESS_AUD="test-aud-tag",
        CF_ACCESS_BYPASS_LOCAL=False,
    ):
        prod_client = Client()
        health_response = prod_client.get("/api/health")
        assert health_response.status_code == 200
        assert health_response.json() == {"status": "ok"}

        assert prod_client.get("/api/openapi.json", secure=True).status_code == 404
        assert prod_client.get("/api/docs", secure=True).status_code == 404
        assert prod_client.get("/admin/login/", secure=True).status_code == 403
        assert prod_client.get("/api/does-not-exist", secure=True).status_code == 404

    with override_settings(
        DEBUG=True,
        SECURE_SSL_REDIRECT=False,
        CF_ACCESS_BYPASS_LOCAL=True,
    ):
        dev_client = Client()
        openapi_response = dev_client.get("/api/openapi.json")
        assert openapi_response.status_code == 200
        schema = openapi_response.json()
        assert schema["openapi"].startswith("3.1")
        assert "/api/health" in schema["paths"]

        docs_response = dev_client.get("/api/docs")
        assert docs_response.status_code == 200
        assert dev_client.get("/admin/login/").status_code == 200


def _generate_rsa_jwk_pair(kid: str = "cf-key-1") -> tuple[object, dict[str, object]]:
    from cryptography.hazmat.primitives.asymmetric import rsa
    from jwt.algorithms import RSAAlgorithm

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_dict = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "RS256"
    return private_key, jwk_dict


def test_requires_cf_access_route_matrix() -> None:
    """Only /admin/* and mutating /api/* methods require Cloudflare Access verification."""
    from core.middleware import normalize_team_issuer, requires_cf_access

    assert normalize_team_issuer("myteam.cloudflareaccess.com/") == (
        "https://myteam.cloudflareaccess.com"
    )
    assert normalize_team_issuer("https://myteam.cloudflareaccess.com/") == (
        "https://myteam.cloudflareaccess.com"
    )

    assert requires_cf_access("/admin", "GET") is True
    assert requires_cf_access("/admin/login/", "GET") is True
    assert requires_cf_access("/admin/content/post/add/", "POST") is True
    assert requires_cf_access("/api/studio", "GET") is True
    assert requires_cf_access("/api/studio/posts/", "GET") is True
    assert requires_cf_access("/api/studio/posts/", "POST") is True
    assert requires_cf_access("/api/posts/", "POST") is True
    assert requires_cf_access("/api/posts/1", "PUT") is True
    assert requires_cf_access("/api/posts/1", "PATCH") is True
    assert requires_cf_access("/api/posts/1", "DELETE") is True

    assert requires_cf_access("/api/health", "GET") is False
    assert requires_cf_access("/api/posts/", "HEAD") is False
    assert requires_cf_access("/api/posts/", "OPTIONS") is False
    assert requires_cf_access("/static/admin/css/base.css", "GET") is False
    assert requires_cf_access("/", "GET") is False


@pytest.mark.django_db
def test_cf_access_middleware_verifies_valid_rs256_jwt_and_attaches_claims() -> None:
    """Valid RS256 Cf-Access-Jwt-Assertion grants access and attaches claims to request."""
    from unittest.mock import patch

    import jwt
    from django.http import HttpResponse
    from django.test import RequestFactory

    from core.middleware import CloudflareAccessMiddleware, get_jwk_client

    get_jwk_client.cache_clear()
    private_key, jwk_dict = _generate_rsa_jwk_pair(kid="cf-key-valid")
    now = int(time.time())
    token = jwt.encode(
        {
            "aud": ["garden-aud-123"],
            "iss": "https://garden.cloudflareaccess.com",
            "sub": "creator-uuid-1",
            "email": "creator@example.com",
            "iat": now - 10,
            "exp": now + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "cf-key-valid"},
    )

    with (
        override_settings(
            DEBUG=False,
            SECURE_SSL_REDIRECT=False,
            CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
            CF_ACCESS_AUD="garden-aud-123",
            CF_ACCESS_BYPASS_LOCAL=False,
        ),
        patch("jwt.PyJWKClient.fetch_data", return_value={"keys": [jwk_dict]}),
    ):
        client = Client()
        response = client.get(
            "/admin/login/",
            headers={"Cf-Access-Jwt-Assertion": token},
        )
        assert response.status_code == 200

        captured: dict[str, object] = {}

        def downstream(req: object) -> HttpResponse:
            captured["claims"] = getattr(req, "cf_access_claims", None)
            captured["email"] = getattr(req, "cf_access_email", None)
            return HttpResponse("ok")

        rf = RequestFactory()
        request = rf.post("/api/media/presign", headers={"Cf-Access-Jwt-Assertion": token})
        mw_response = CloudflareAccessMiddleware(downstream)(request)
        assert mw_response.status_code == 200
        assert captured["email"] == "creator@example.com"
        assert isinstance(captured["claims"], dict)
        assert captured["claims"]["sub"] == "creator-uuid-1"
    get_jwk_client.cache_clear()


@pytest.mark.django_db
def test_cf_access_middleware_rejects_invalid_expired_and_forged_jwts() -> None:
    """Missing, expired, wrong aud/iss, forged key, unknown kid, and HS256 tokens return 403."""
    from unittest.mock import patch

    import jwt

    from core.middleware import get_jwk_client

    get_jwk_client.cache_clear()
    private_key, jwk_dict = _generate_rsa_jwk_pair(kid="cf-key-real")
    attacker_key, _ = _generate_rsa_jwk_pair(kid="cf-key-real")
    now = int(time.time())
    base_claims = {
        "aud": ["garden-aud-123"],
        "iss": "https://garden.cloudflareaccess.com",
        "sub": "creator-uuid-1",
        "email": "creator@example.com",
        "iat": now - 60,
        "exp": now + 300,
    }

    bad_tokens = [
        # Expired
        jwt.encode(
            {**base_claims, "exp": now - 10},
            private_key,
            algorithm="RS256",
            headers={"kid": "cf-key-real"},
        ),
        # Wrong audience
        jwt.encode(
            {**base_claims, "aud": ["wrong-aud"]},
            private_key,
            algorithm="RS256",
            headers={"kid": "cf-key-real"},
        ),
        # Wrong issuer
        jwt.encode(
            {**base_claims, "iss": "https://evil.cloudflareaccess.com"},
            private_key,
            algorithm="RS256",
            headers={"kid": "cf-key-real"},
        ),
        # Forged signature with attacker RSA key claiming valid kid
        jwt.encode(
            base_claims,
            attacker_key,
            algorithm="RS256",
            headers={"kid": "cf-key-real"},
        ),
        # Unknown kid
        jwt.encode(
            base_claims,
            private_key,
            algorithm="RS256",
            headers={"kid": "unknown-kid"},
        ),
        # Algorithm confusion (HS256)
        jwt.encode(
            base_claims,
            "shared-secret-attempt-for-hs256-confusion-test",
            algorithm="HS256",
            headers={"kid": "cf-key-real"},
        ),
    ]

    with (
        override_settings(
            DEBUG=False,
            SECURE_SSL_REDIRECT=False,
            CF_ACCESS_TEAM_DOMAIN="https://garden.cloudflareaccess.com",
            CF_ACCESS_AUD="garden-aud-123",
            CF_ACCESS_BYPASS_LOCAL=False,
        ),
        patch("jwt.PyJWKClient.fetch_data", return_value={"keys": [jwk_dict]}),
    ):
        client = Client()
        # Missing header on admin and mutating API routes
        assert client.get("/admin/login/").status_code == 403
        assert client.post("/api/health").status_code == 403

        for token in bad_tokens:
            res = client.get("/admin/login/", headers={"Cf-Access-Jwt-Assertion": token})
            assert res.status_code == 403
            mut_res = client.post("/api/health", headers={"Cf-Access-Jwt-Assertion": token})
            assert mut_res.status_code == 403
    get_jwk_client.cache_clear()


@pytest.mark.django_db
def test_cf_access_middleware_fails_closed_on_misconfig_network_error_and_prod_bypass() -> None:
    """Middleware fails closed (503/403) when misconfigured, JWKS fails, or DEBUG=False."""
    from unittest.mock import patch

    import jwt
    from jwt.exceptions import PyJWKClientConnectionError

    from core.middleware import get_jwk_client

    get_jwk_client.cache_clear()
    client = Client()

    # 1. Missing CF_ACCESS_TEAM_DOMAIN / CF_ACCESS_AUD fails closed with 503
    with override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=False,
        CF_ACCESS_TEAM_DOMAIN="",
        CF_ACCESS_AUD="",
        CF_ACCESS_BYPASS_LOCAL=True,  # Must be ignored when DEBUG=False
    ):
        assert client.get("/admin/login/").status_code == 503
        assert client.post("/api/health").status_code == 503

    # 2. DEBUG=False + CF_ACCESS_BYPASS_LOCAL=True NEVER bypasses verification
    with override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=False,
        CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
        CF_ACCESS_AUD="garden-aud-123",
        CF_ACCESS_BYPASS_LOCAL=True,
    ):
        assert client.get("/admin/login/").status_code == 403

    # 3. Upstream JWKS connection failure returns 503 (fail closed)
    private_key, _ = _generate_rsa_jwk_pair(kid="cf-key-net")
    now = int(time.time())
    token = jwt.encode(
        {
            "aud": ["garden-aud-123"],
            "iss": "https://garden.cloudflareaccess.com",
            "sub": "creator-uuid-1",
            "iat": now - 10,
            "exp": now + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "cf-key-net"},
    )
    with (
        override_settings(
            DEBUG=False,
            SECURE_SSL_REDIRECT=False,
            CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
            CF_ACCESS_AUD="garden-aud-123",
            CF_ACCESS_BYPASS_LOCAL=False,
        ),
        patch(
            "jwt.PyJWKClient.fetch_data",
            side_effect=PyJWKClientConnectionError("certs endpoint unreachable"),
        ),
    ):
        assert (
            client.get("/admin/login/", headers={"Cf-Access-Jwt-Assertion": token}).status_code
            == 503
        )
    get_jwk_client.cache_clear()


@pytest.mark.django_db
def test_cf_access_middleware_enforces_allowed_emails_allowlist() -> None:
    """When CF_ACCESS_ALLOWED_EMAILS is configured, only allowlisted emails pass /api/studio/*."""
    from unittest.mock import patch

    import jwt

    from core.middleware import get_jwk_client

    get_jwk_client.cache_clear()
    private_key, jwk_dict = _generate_rsa_jwk_pair(kid="cf-key-email")
    now = int(time.time())

    def make_token(email: str) -> str:
        return jwt.encode(
            {
                "aud": ["garden-aud-123"],
                "iss": "https://garden.cloudflareaccess.com",
                "sub": f"user-{email}",
                "email": email,
                "iat": now - 10,
                "exp": now + 300,
            },
            private_key,
            algorithm="RS256",
            headers={"kid": "cf-key-email"},
        )

    owner_token = make_token("matt@example.com")
    stranger_token = make_token("stranger@example.com")

    with (
        override_settings(
            DEBUG=False,
            SECURE_SSL_REDIRECT=False,
            CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
            CF_ACCESS_AUD="garden-aud-123",
            CF_ACCESS_ALLOWED_EMAILS=("matt@example.com",),
            CF_ACCESS_BYPASS_LOCAL=False,
        ),
        patch("jwt.PyJWKClient.fetch_data", return_value={"keys": [jwk_dict]}),
    ):
        client = Client()
        rejected = client.get(
            "/api/studio/posts/",
            headers={"Cf-Access-Jwt-Assertion": stranger_token},
        )
        assert rejected.status_code == 403

        allowed = client.get(
            "/api/studio/posts/",
            headers={"Cf-Access-Jwt-Assertion": owner_token},
        )
        assert allowed.status_code == 200
        assert allowed.json()["author_email"] == "matt@example.com"
    get_jwk_client.cache_clear()


@pytest.mark.django_db
def test_healthcheck_resolves_host_and_port_for_production_allowed_hosts() -> None:
    """core.healthcheck honors DJANGO_ALLOWED_HOSTS and dynamic PORT in production mode."""
    from unittest.mock import MagicMock, patch

    from core.healthcheck import resolve_healthcheck_host, run_healthcheck

    assert resolve_healthcheck_host("api.garden.example.com,backup.example.com") == (
        "api.garden.example.com"
    )
    assert resolve_healthcheck_host(".garden.example.com") == "garden.example.com"
    assert resolve_healthcheck_host("*, ,") == "127.0.0.1"
    assert resolve_healthcheck_host("") == "127.0.0.1"

    captured_request: dict[str, object] = {}

    def fake_urlopen(req: object, timeout: float = 3.0) -> MagicMock:
        captured_request["url"] = req.full_url  # type: ignore[attr-defined]
        captured_request["host"] = req.get_header("Host")  # type: ignore[attr-defined]
        captured_request["timeout"] = timeout
        resp = MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        return resp

    with patch("core.healthcheck.urllib.request.urlopen", side_effect=fake_urlopen):
        exit_code = run_healthcheck(
            port="10000",
            allowed_hosts="api.garden.example.com",
            timeout=2.5,
        )
    assert exit_code == 0
    assert captured_request["url"] == "http://127.0.0.1:10000/api/health"
    assert captured_request["host"] == "api.garden.example.com"
    assert captured_request["timeout"] == 2.5

    # Domain-scoped ALLOWED_HOSTS accepts the resolved Host and rejects 127.0.0.1:8000.
    with override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=False,
        ALLOWED_HOSTS=["api.garden.example.com"],
    ):
        client = Client()
        assert client.get("/api/health", HTTP_HOST="127.0.0.1:8000").status_code == 400
        resolved_host = resolve_healthcheck_host("api.garden.example.com")
        assert client.get("/api/health", HTTP_HOST=resolved_host).status_code == 200
