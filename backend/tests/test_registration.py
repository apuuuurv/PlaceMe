"""Phase 01 (D): public self-registration disabled by default; seed accounts still work."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.scripts.seed_demo import seed_demo_data
from tests.conftest import TEST_PASSWORD, World, live_db, make_settings

pytestmark = live_db


def _payload(email: str, slug: str) -> dict[str, object]:
    return {
        "email": email,
        "password": TEST_PASSWORD,
        "full_name": "Would Be Student",
        "tenant_slug": slug,
        "graduation_year": 2027,
    }


async def _post_register(settings: Settings, payload: dict[str, object]):
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        return await client.post("/api/v1/auth/register", json=payload)


def test_registration_flag_defaults_to_disabled() -> None:
    assert make_settings().allow_public_registration is False


async def test_disabled_registration_creates_nothing_and_is_not_audited(
    world: World, test_settings: Settings, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    """Rejected registrations go to the application log, not audit_logs (R-08)."""
    email = f"intruder-{world.suffix}@test.demo"
    async with owner_sessions() as session:
        audit_before = (await session.execute(text("SELECT count(*) FROM audit_logs"))).scalar_one()
    res = await _post_register(test_settings, _payload(email, world.slug_a))
    assert res.status_code == 403
    assert res.json()["error_code"] == "AUTH_REGISTRATION_DISABLED"
    assert "set-cookie" not in res.headers

    async with owner_sessions() as session:
        users = (
            await session.execute(text("SELECT count(*) FROM users WHERE email = :e"), {"e": email})
        ).scalar_one()
        assert users == 0
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :t, true)"),
            {"t": str(world.tenant_a)},
        )
        memberships = (
            await session.execute(
                text(
                    "SELECT count(*) FROM tenant_memberships m JOIN users u ON u.id = m.user_id "
                    "WHERE u.email = :e"
                ),
                {"e": email},
            )
        ).scalar_one()
        assert memberships == 0
        audit_after = (await session.execute(text("SELECT count(*) FROM audit_logs"))).scalar_one()
    assert audit_after == audit_before


async def test_arbitrary_tenant_slug_cannot_create_membership(
    world: World, test_settings: Settings
) -> None:
    res = await _post_register(
        test_settings, _payload(f"x-{world.suffix}@test.demo", "made-up-college")
    )
    assert res.status_code == 403


async def test_enabled_registration_is_isolated_to_test_settings(
    world: World, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    settings = make_settings(allow_public_registration=True)
    ok = await _post_register(settings, _payload(f"ok-{world.suffix}@test.demo", world.slug_a))
    assert ok.status_code == 201
    assert ok.json()["active_role"] == "student"

    unknown = await _post_register(
        settings, _payload(f"u-{world.suffix}@test.demo", f"nope-{uuid.uuid4().hex[:6]}")
    )
    assert unknown.status_code == 404

    dup = await _post_register(settings, _payload(world.emails["tnp_a"], world.slug_a))
    assert dup.status_code == 409

    async with owner_sessions() as session:
        events = (
            (
                await session.execute(
                    text(
                        "SELECT event_type FROM audit_logs WHERE tenant_id = :t "
                        "AND event_type IN ('auth.registration.succeeded', 'membership.created')"
                    ),
                    {"t": world.tenant_a},
                )
            )
            .scalars()
            .all()
        )
    assert sorted(events) == ["auth.registration.succeeded", "membership.created"]


async def test_seed_is_idempotent_and_demo_accounts_authenticate(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo_password = f"Demo-{uuid.uuid4().hex[:12]}-Aa1"
    monkeypatch.setenv("DEMO_SEED_PASSWORD", demo_password)
    await seed_demo_data()
    await seed_demo_data()
    # Accounts may pre-exist from another run: align their password explicitly.
    await seed_demo_data(reset_passwords=True)

    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        student = await client.post(
            "/api/v1/auth/login",
            json={"email": "student@northbridge.demo", "password": demo_password},
        )
        assert student.status_code == 200
        assert student.json()["active_role"] == "student"
        assert (await client.get("/api/v1/students/me")).status_code == 200

        multi = await client.post(
            "/api/v1/auth/login",
            json={"email": "multirole@northbridge.demo", "password": demo_password},
        )
        assert multi.status_code == 200
        assert multi.json()["role_selection_required"] is True
        assert multi.json()["available_roles"] == ["assessor", "tnp_admin"]


async def test_seed_reset_passwords_replaces_old_demo_password(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = f"Old-{uuid.uuid4().hex[:12]}-Aa1", f"New-{uuid.uuid4().hex[:12]}-Aa1"
    monkeypatch.setenv("DEMO_SEED_PASSWORD", old)
    await seed_demo_data(reset_passwords=True)
    monkeypatch.setenv("DEMO_SEED_PASSWORD", new)
    await seed_demo_data()  # without the flag existing accounts are untouched
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        creds = {"email": "student@southgate.demo"}
        assert (
            await client.post("/api/v1/auth/login", json={**creds, "password": old})
        ).status_code == 200
        await seed_demo_data(reset_passwords=True)
        assert (
            await client.post("/api/v1/auth/login", json={**creds, "password": old})
        ).status_code == 401
        assert (
            await client.post("/api/v1/auth/login", json={**creds, "password": new})
        ).status_code == 200
