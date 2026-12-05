"""Shared pytest fixtures for backend foundation tests."""

import os

# Ensure Settings can initialize during test collection even outside Docker.
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://placeme:test_only_placeholder@localhost:5432/placeme_test",
)
os.environ.setdefault("JWT_SECRET", "test_only_jwt_secret_minimum_32_characters_long")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test Settings without mutating process cache."""
    return Settings(
        app_name="PlaceME-Test",
        app_env="test",
        log_level="WARNING",
        database_url=os.environ["DATABASE_URL"],
        jwt_secret=os.environ["JWT_SECRET"],
    )


@pytest.fixture
async def async_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Provide an AsyncClient wired to a fresh FastAPI app with lifespan."""
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
