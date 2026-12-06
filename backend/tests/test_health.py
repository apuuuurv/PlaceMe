"""Tests for configuration, health endpoints, and structured error handling."""

import os
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app, resolve_request_id


async def test_liveness_returns_ok_and_request_id(async_client: AsyncClient) -> None:
    response = await async_client.get("/health/live")

    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    assert response.json() == {
        "status": "ok",
        "service": "PlaceME-Test",
        "environment": "test",
    }


async def test_readiness_returns_200_when_database_healthy(async_client: AsyncClient) -> None:
    with patch(
        "app.api.health.check_database_health",
        new=AsyncMock(return_value=(True, None)),
    ):
        response = await async_client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "PlaceME-Test",
        "environment": "test",
        "checks": {"database": "ok"},
    }


async def test_readiness_returns_503_when_database_unavailable(
    async_client: AsyncClient,
) -> None:
    with patch(
        "app.api.health.check_database_health",
        new=AsyncMock(return_value=(False, "Database connection failed")),
    ):
        response = await async_client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "service": "PlaceME-Test",
        "environment": "test",
        "checks": {"database": "unavailable"},
    }


async def test_404_returns_rfc7807_problem_details(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-123"})

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["X-Request-ID"] == "req-123"
    body = response.json()
    assert body["status"] == 404
    assert body["error_code"] == "HTTP_404"
    assert body["request_id"] == "req-123"
    assert body["instance"] == "/api/v1/does-not-exist"


def test_settings_assembles_database_url_from_postgres_parts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(
        _env_file=None,
        postgres_host="db",
        postgres_port=5432,
        postgres_db="placeme",
        postgres_user="user1",
        postgres_password="p@ss:word",
        jwt_secret="unit_test_secret_at_least_32_characters",
    )
    assert settings.database_url == "postgresql+asyncpg://user1:p%40ss%3Aword@db:5432/placeme"


def test_settings_requires_database_config(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DATABASE_URL",
        "POSTGRES_HOST",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)
    # Tooling (the migrate service) may load Settings without a runtime URL ...
    settings = Settings(_env_file=None, jwt_secret="unit_test_secret_at_least_32_characters")
    assert settings.database_url is None
    # ... but the API refuses to start without one.
    with pytest.raises(ValueError, match="DATABASE_URL must be set for the API"):
        settings.validate_for_api()
    with pytest.raises(ValueError, match="DATABASE_URL must be set for the API"):
        create_app(settings)
    # A partial set of POSTGRES_* parts is still a configuration error.
    with pytest.raises(ValidationError, match="DATABASE_URL must be set"):
        Settings(_env_file=None, postgres_host="db", jwt_secret="x" * 40)


def test_tooling_settings_need_no_jwt_secret_but_api_does(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    settings = Settings(_env_file=None, migration_database_url="postgresql+asyncpg://m@h/db")
    assert settings.jwt_secret is None
    with pytest.raises(ValueError, match="JWT_SECRET must be set for the API"):
        create_app(settings.model_copy(update={"database_url": "postgresql+asyncpg://a@h/db"}))


@pytest.mark.parametrize(
    "placeholder",
    [
        "replace_with_a_64_char_random_hex_secret_for_local_dev_only",
        "CHANGE_ME_generate_with_python_secrets_token_hex_32",
        "change_me_but_long_enough_to_pass_the_length_check",
    ],
)
def test_published_jwt_placeholders_are_refused(placeholder: str) -> None:
    with pytest.raises(ValidationError, match="published placeholder"):
        Settings(_env_file=None, database_url="postgresql+asyncpg://a@h/db", jwt_secret=placeholder)


@pytest.mark.parametrize(
    "value",
    ["abc", "A.b_c-9", "x" * 64, "0f8b6a2e-4c1d-4b7e-9d0a-1c2b3d4e5f60"],
)
async def test_valid_request_id_is_echoed(async_client: AsyncClient, value: str) -> None:
    response = await async_client.get("/health/live", headers={"X-Request-ID": value})
    assert response.headers["X-Request-ID"] == value


@pytest.mark.parametrize(
    "value",
    [
        None,  # missing
        b"",  # empty
        b"x" * 65,  # oversized
        b"a" * 5000,  # grossly oversized
        b"bad id",  # space
        b"id;drop",  # punctuation
        b"id/../x",  # slash
        b"<script>",  # markup
        "id\u00e9".encode("latin-1"),  # non-ASCII byte
    ],
)
async def test_invalid_or_missing_request_id_is_replaced(
    async_client: AsyncClient, value: bytes | None
) -> None:
    headers = {} if value is None else {"X-Request-ID": value}
    response = await async_client.get("/api/v1/does-not-exist", headers=headers)
    returned = response.headers["X-Request-ID"]
    assert value is None or returned.encode("latin-1") != value
    assert str(uuid.UUID(returned)) == returned  # server-generated UUID
    assert response.json()["request_id"] == returned


def test_request_id_resolution_rules() -> None:
    assert resolve_request_id("req-1.ok_2") == "req-1.ok_2"
    assert resolve_request_id("é") != "é"
    assert resolve_request_id("ok\n") != "ok\n"
    assert len(resolve_request_id(None)) == 36


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_DB_TESTS") != "1",
    reason="Set RUN_LIVE_DB_TESTS=1 to verify live PostgreSQL readiness",
)
async def test_readiness_against_live_postgresql(async_client: AsyncClient) -> None:
    response = await async_client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"
