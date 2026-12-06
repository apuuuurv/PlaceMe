"""Phase 01 remediation regressions: audit flooding, login throttling, request IDs, T9."""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.rate_limit import FixedWindowCounter, LoginRateLimiter
from app.main import create_app
from tests.conftest import TEST_PASSWORD, World, live_db, make_settings

WRONG_PASSWORD = "Wrong-Pass-999"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


@asynccontextmanager
async def api_client(
    settings: Settings, *, clock: FakeClock | None = None, caplog=None
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    if clock is not None:
        app.state.login_rate_limiter = LoginRateLimiter(
            window_seconds=settings.login_rate_limit_window_seconds,
            max_per_ip=settings.login_rate_limit_max_per_ip,
            max_per_email=settings.login_rate_limit_max_per_email,
            max_keys=settings.login_rate_limit_max_tracked_keys,
            clock=clock,
        )
    if caplog is not None:
        # create_app() reconfigures the root logger; re-attach pytest's capture handler.
        logging.getLogger().addHandler(caplog.handler)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        yield client


async def _audit_count(owner_sessions: async_sessionmaker[AsyncSession]) -> int:
    async with owner_sessions() as session:
        return (await session.execute(text("SELECT count(*) FROM audit_logs"))).scalar_one()


# --- Unit: bounded fixed-window counter ---------------------------------------------


def test_counter_limits_and_expires() -> None:
    clock = FakeClock()
    counter = FixedWindowCounter(limit=2, window_seconds=60, max_keys=10, clock=clock)
    assert counter.retry_after("k") is None
    counter.hit("k")
    assert counter.retry_after("k") is None
    counter.hit("k")
    assert counter.retry_after("k") == 60
    clock.now += 45
    assert counter.retry_after("k") == 15
    clock.now += 15
    assert counter.retry_after("k") is None  # window over: entry expired
    assert len(counter) == 0


def test_counter_memory_is_bounded() -> None:
    clock = FakeClock()
    counter = FixedWindowCounter(limit=1, window_seconds=60, max_keys=100, clock=clock)
    for i in range(10_000):
        counter.hit(f"key-{i}")
        clock.now += 0.001
    assert len(counter) <= 100
    # Expired entries are dropped first when space is needed.
    clock.now += 120
    counter.hit("fresh")
    assert counter.retry_after("fresh") == 60


def test_limiter_does_not_keep_plaintext_emails() -> None:
    limiter = LoginRateLimiter(window_seconds=60, max_per_ip=5, max_per_email=5, max_keys=10)
    limiter.record_failure(ip="10.0.0.1", email="Someone@Example.org")
    assert "someone@example.org" not in repr(limiter._by_email._entries).lower()


# --- R-08: rejected registration is logged, never audited ---------------------------


@live_db
async def test_rejected_registrations_do_not_grow_audit_log(
    world: World,
    test_settings: Settings,
    owner_sessions: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = await _audit_count(owner_sessions)
    caplog.set_level(logging.WARNING)
    attempts = 40
    async with api_client(test_settings, caplog=caplog) as client:
        for i in range(attempts):
            res = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"flood-{i}-{world.suffix}@test.demo",
                    "password": "Flood-Secret-123",
                    "full_name": "Flood",
                    "tenant_slug": world.slug_a if i % 2 else "Not A Slug!",
                    "graduation_year": 2027,
                },
            )
            assert res.status_code == 403
            assert res.json()["error_code"] == "AUTH_REGISTRATION_DISABLED"
    assert await _audit_count(owner_sessions) == before

    events = [
        r for r in caplog.records if getattr(r, "event", None) == "auth.registration.rejected"
    ]
    assert len(events) == attempts
    assert {e.event_data["tenant_slug"] for e in events} == {world.slug_a, "invalid"}
    logged = caplog.text + repr([e.event_data for e in events])
    assert "Flood-Secret-123" not in logged
    assert f"flood-0-{world.suffix}" not in logged


# --- R-09B: login throttling ----------------------------------------------------------


def _limited_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "login_rate_limit_window_seconds": 300,
        "login_rate_limit_max_per_ip": 100,
        "login_rate_limit_max_per_email": 3,
    }
    values.update(overrides)
    return make_settings(**values)


def _problem_shape(res) -> tuple[int, dict[str, object]]:
    body = {k: v for k, v in res.json().items() if k != "request_id"}
    return res.status_code, body


@live_db
async def test_email_rate_limit_blocks_then_expires(
    world: World, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    clock = FakeClock()
    email = world.emails["tnp_a"]
    async with api_client(_limited_settings(), clock=clock) as client:
        for _ in range(3):
            res = await client.post(
                "/api/v1/auth/login", json={"email": email, "password": WRONG_PASSWORD}
            )
            assert res.status_code == 401

        before = await _audit_count(owner_sessions)
        # Even the correct password is refused while the email is throttled.
        blocked = await client.post(
            "/api/v1/auth/login", json={"email": email.upper(), "password": TEST_PASSWORD}
        )
        assert blocked.status_code == 429
        assert blocked.json()["error_code"] == "AUTH_RATE_LIMITED"
        assert 1 <= int(blocked.headers["Retry-After"]) <= 300
        assert "set-cookie" not in blocked.headers
        assert await _audit_count(owner_sessions) == before  # throttled: no audit row

        # Another account is unaffected by this email's counter.
        other = await client.post(
            "/api/v1/auth/login",
            json={"email": world.emails["recruiter_a"], "password": TEST_PASSWORD},
        )
        assert other.status_code == 200

        clock.now += 301
        ok = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD}
        )
        assert ok.status_code == 200


@live_db
async def test_rate_limit_does_not_reveal_whether_email_exists(world: World) -> None:
    clock = FakeClock()
    known = world.emails["student_a"]
    unknown = f"nobody-{world.suffix}@test.demo"
    shapes = {}
    async with api_client(_limited_settings(), clock=clock) as client:
        for email in (known, unknown):
            statuses = []
            for _ in range(4):
                res = await client.post(
                    "/api/v1/auth/login", json={"email": email, "password": WRONG_PASSWORD}
                )
                statuses.append(res.status_code)
            assert statuses == [401, 401, 401, 429]
            shapes[email] = (_problem_shape(res), res.headers["Retry-After"])
    assert shapes[known] == shapes[unknown]


@live_db
async def test_ip_rate_limit_blocks_across_emails_then_expires(world: World) -> None:
    clock = FakeClock()
    settings = _limited_settings(login_rate_limit_max_per_ip=3, login_rate_limit_max_per_email=50)
    async with api_client(settings, clock=clock) as client:
        for name in ("student_a", "student_b", "recruiter_a"):
            res = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails[name], "password": WRONG_PASSWORD},
            )
            assert res.status_code == 401
        blocked = await client.post(
            "/api/v1/auth/login", json={"email": world.emails["tnp_b"], "password": TEST_PASSWORD}
        )
        assert blocked.status_code == 429

        clock.now += 301
        ok = await client.post(
            "/api/v1/auth/login", json={"email": world.emails["tnp_b"], "password": TEST_PASSWORD}
        )
        assert ok.status_code == 200


@live_db
async def test_successful_logins_are_not_throttled(world: World) -> None:
    settings = _limited_settings(login_rate_limit_max_per_ip=2, login_rate_limit_max_per_email=2)
    async with api_client(settings, clock=FakeClock()) as client:
        for _ in range(5):
            res = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails["student_a"], "password": TEST_PASSWORD},
            )
            assert res.status_code == 200


# --- Request IDs stored in audit rows are validated -----------------------------------


@live_db
@pytest.mark.parametrize("bad", ["x" * 65, "has space", "semi;colon", "<tag>"])
async def test_invalid_request_id_is_not_stored_in_audit(
    world: World,
    test_settings: Settings,
    owner_sessions: async_sessionmaker[AsyncSession],
    bad: str,
) -> None:
    smuggled_sql = text("SELECT count(*) FROM audit_logs WHERE request_id = :r")
    async with owner_sessions() as session:
        smuggled_before = (await session.execute(smuggled_sql, {"r": bad[:64]})).scalar_one()
    async with api_client(test_settings) as client:
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": world.emails["tnp_b"], "password": WRONG_PASSWORD},
            headers={"X-Request-ID": bad},
        )
    assert res.status_code == 401
    generated = res.headers["X-Request-ID"]
    assert generated != bad and str(uuid.UUID(generated)) == generated
    async with owner_sessions() as session:
        stored = (
            (
                await session.execute(
                    text("SELECT request_id FROM audit_logs WHERE request_id = :r"),
                    {"r": generated},
                )
            )
            .scalars()
            .all()
        )
        smuggled_after = (await session.execute(smuggled_sql, {"r": bad[:64]})).scalar_one()
    assert stored == [generated]
    assert smuggled_after == smuggled_before  # the caller's value was never stored


# --- T9: password hashes never leave the database through the API or logs -------------


@live_db
async def test_password_hash_never_appears_in_responses_or_logs(
    world: World,
    owner_sessions: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = world.emails["multi_a"]
    async with owner_sessions() as session:
        stored_hash = (
            await session.execute(
                text("SELECT password_hash FROM users WHERE email = :e"), {"e": email}
            )
        ).scalar_one()
    assert stored_hash.startswith("$argon2")

    caplog.set_level(logging.DEBUG)
    settings = make_settings(log_level="DEBUG", allow_public_registration=True)
    bodies: list[str] = []
    async with api_client(settings, caplog=caplog) as client:
        for payload in (
            {"email": email, "password": WRONG_PASSWORD},
            {"email": f"none-{world.suffix}@test.demo", "password": WRONG_PASSWORD},
            {"email": email, "password": TEST_PASSWORD},
        ):
            res = await client.post("/api/v1/auth/login", json=payload)
            bodies.append(res.text)
        bodies.append((await client.get("/api/v1/auth/me")).text)
        dup = await client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": TEST_PASSWORD,
                "full_name": "Dup",
                "tenant_slug": world.slug_a,
                "graduation_year": 2027,
            },
        )
        assert dup.status_code == 409
        bodies.append(dup.text)

    everything = "\n".join(bodies) + caplog.text
    assert stored_hash not in everything
    assert "$argon2" not in everything
    assert "password_hash" not in everything
