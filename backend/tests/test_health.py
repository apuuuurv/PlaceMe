"""Tests for configuration, health endpoints, and structured error handling."""

import os
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings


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
    with pytest.raises(ValidationError, match="DATABASE_URL must be set"):
        Settings(_env_file=None, jwt_secret="unit_test_secret_at_least_32_characters")


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_DB_TESTS") != "1",
    reason="Set RUN_LIVE_DB_TESTS=1 to verify live PostgreSQL readiness",
)
async def test_readiness_against_live_postgresql(async_client: AsyncClient) -> None:
    response = await async_client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"
