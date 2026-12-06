"""Environment-backed application configuration."""

import re
from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROLE_NAME_RE = re.compile(r"[a-z_][a-z0-9_]{0,62}")

# Placeholder values published in .env.example (current and historical). A secret equal
# to one of these is treated as unset: the repository is public.
KNOWN_PLACEHOLDER_SECRETS = frozenset(
    {
        "replace_with_a_64_char_random_hex_secret_for_local_dev_only",
        "CHANGE_ME_generate_with_python_secrets_token_hex_32",
        "PlaceMeDemo!2026",
    }
)


def is_placeholder_secret(value: str) -> bool:
    """True for published example values (exact matches or any CHANGE_ME* value)."""
    stripped = value.strip()
    return stripped in KNOWN_PLACEHOLDER_SECRETS or stripped.upper().startswith("CHANGE_ME")


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "PlaceME"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str | None = None
    postgres_host: str | None = None
    postgres_port: int = 5432
    postgres_db: str | None = None
    postgres_user: str | None = None
    postgres_password: str | None = None

    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_echo: bool = False
    db_application_name: str = "placeme-api"
    # Refuse database connections whose login role is (or can become) a superuser or
    # BYPASSRLS role, so RLS cannot be silently bypassed (ADR-0006).
    db_enforce_unprivileged_role: bool = True

    # Alembic and provisioning tooling only (the one-shot `migrate` Compose service).
    # The API container never receives MIGRATION_DATABASE_URL.
    migration_database_url: str | None = None
    migration_db_role: str | None = "placeme_owner"

    # Required by the API (enforced in validate_for_api); tooling such as Alembic and the
    # seed script does not need it, so the migrate service never receives it.
    jwt_secret: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False

    # Unrestricted student self-registration is disabled by default (Phase 01).
    allow_public_registration: bool = False

    # In-process login throttling (per client IP and per email; failed attempts only).
    # Not a distributed limiter: each worker/instance counts independently.
    login_rate_limit_enabled: bool = True
    login_rate_limit_window_seconds: int = 900
    login_rate_limit_max_per_ip: int = 30
    login_rate_limit_max_per_email: int = 10
    login_rate_limit_max_tracked_keys: int = 10_000

    @model_validator(mode="after")
    def validate_security_and_db(self) -> "Settings":
        """Validate provided secrets and DB settings without hardcoded fallbacks."""
        if self.jwt_secret is not None:
            if len(self.jwt_secret.strip()) < 32:
                raise ValueError("JWT_SECRET must be at least 32 characters long.")
            if is_placeholder_secret(self.jwt_secret):
                raise ValueError(
                    "JWT_SECRET still equals a published placeholder; generate a new one."
                )
        if self.migration_db_role is not None:
            self.migration_db_role = self.migration_db_role.strip() or None
        if self.migration_db_role is not None and not _ROLE_NAME_RE.fullmatch(
            self.migration_db_role
        ):
            raise ValueError("MIGRATION_DB_ROLE must be a plain lowercase role name.")
        if self.database_url:
            return self

        pg_values = (
            self.postgres_host,
            self.postgres_db,
            self.postgres_user,
            self.postgres_password,
        )
        if not any(pg_values):
            # Tooling-only configuration (e.g. the migrate service); the API refuses to
            # start without DATABASE_URL (validate_for_api).
            return self

        missing = [
            name
            for name, val in (
                ("POSTGRES_HOST", self.postgres_host),
                ("POSTGRES_DB", self.postgres_db),
                ("POSTGRES_USER", self.postgres_user),
                ("POSTGRES_PASSWORD", self.postgres_password),
            )
            if not val
        ]
        if missing:
            raise ValueError(
                "DATABASE_URL must be set, or provide all PostgreSQL env vars: "
                + ", ".join(missing)
            )

        user = quote_plus(self.postgres_user or "")
        password = quote_plus(self.postgres_password or "")
        self.database_url = (
            f"postgresql+asyncpg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )
        return self

    def validate_for_api(self) -> None:
        """Fail fast when settings the HTTP API needs are missing."""
        if not self.jwt_secret:
            raise ValueError("JWT_SECRET must be set for the API.")
        if not self.database_url:
            raise ValueError("DATABASE_URL must be set for the API.")

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        """Return True when running in production environment."""
        return self.app_env.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
