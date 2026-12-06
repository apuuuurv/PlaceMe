"""Phase 01 (C): multiple roles per tenant, explicit active role, tenant switching."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.identity import repository as identity_repo
from tests.conftest import World, csrf_headers, live_db, login

pytestmark = live_db


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c,
    ):
        yield c


async def _switch(client: AsyncClient, tenant_id, role: str | None = None):
    body: dict[str, object] = {"tenant_id": str(tenant_id)}
    if role is not None:
        body["role"] = role
    return await client.post("/api/v1/auth/switch-tenant", json=body, headers=csrf_headers(client))


async def _set_membership_status(
    owner_sessions: async_sessionmaker[AsyncSession],
    world: World,
    user: str,
    role: str,
    status: str,
) -> None:
    async with owner_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        result = await session.execute(
            text(
                "UPDATE tenant_memberships SET status = :s "
                "WHERE tenant_id = :t AND user_id = :u AND role = :r"
            ),
            {"s": status, "t": world.tenant_a, "u": world.users[user], "r": role},
        )
        assert result.rowcount == 1
        await session.commit()


async def test_single_role_is_selected_automatically(world: World, client: AsyncClient) -> None:
    res = await login(client, world.emails["tnp_a"])
    assert res.status_code == 200
    body = res.json()
    assert body["active_role"] == "tnp_admin"
    assert body["available_roles"] == ["tnp_admin"]
    assert body["role_selection_required"] is False
    assert (await client.get("/api/v1/students")).status_code == 200


async def test_multiple_roles_require_explicit_selection(world: World, client: AsyncClient) -> None:
    res = await login(client, world.emails["multi_a"])
    assert res.status_code == 200
    body = res.json()
    assert body["active_role"] is None
    assert body["role_selection_required"] is True
    assert body["available_roles"] == ["assessor", "tnp_admin"]
    assert len(body["memberships"]) == 2

    blocked = await client.get("/api/v1/students")
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "AUTH_ROLE_SELECTION_REQUIRED"
    assert blocked.json()["available_roles"] == ["assessor", "tnp_admin"]

    me = await client.get("/api/v1/auth/me")
    assert me.json()["role_selection_required"] is True


async def test_active_role_selection_and_require_roles(world: World, client: AsyncClient) -> None:
    await login(client, world.emails["multi_a"])

    as_tnp = await _switch(client, world.tenant_a, "tnp_admin")
    assert as_tnp.status_code == 200
    assert as_tnp.json()["active_role"] == "tnp_admin"
    assert (await client.get("/api/v1/auth/me")).json()["active_role"] == "tnp_admin"
    create = await client.post(
        "/api/v1/students",
        headers=csrf_headers(client),
        json={
            "user_id": str(world.users["student_a2"]),
            "roll_number": f"MR-{world.suffix}",
            "department": "CSE",
            "graduation_year": 2027,
        },
    )
    assert create.status_code == 201

    as_assessor = await _switch(client, world.tenant_a, "assessor")
    assert as_assessor.status_code == 200
    assert as_assessor.json()["active_role"] == "assessor"
    assert (await client.get("/api/v1/students")).status_code == 200
    forbidden = await client.post(
        "/api/v1/students",
        headers=csrf_headers(client),
        json={
            "user_id": str(world.users["student_a3"]),
            "roll_number": f"MR2-{world.suffix}",
            "department": "CSE",
            "graduation_year": 2027,
        },
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error_code"] == "AUTH_FORBIDDEN"


async def test_login_with_explicit_role(world: World, client: AsyncClient) -> None:
    ok = await login(client, world.emails["multi_a"], role="assessor")
    assert ok.status_code == 200 and ok.json()["active_role"] == "assessor"

    bad = await login(client, world.emails["multi_a"], role="student")
    assert bad.status_code == 403
    assert bad.json()["error_code"] == "AUTH_ROLE_FORBIDDEN"


async def test_invalid_role_selection_is_rejected(world: World, client: AsyncClient) -> None:
    await login(client, world.emails["multi_a"])
    res = await _switch(client, world.tenant_a, "student")
    assert res.status_code == 403
    assert res.json()["error_code"] == "AUTH_ROLE_FORBIDDEN"

    await _switch(client, world.tenant_a, "assessor")
    header_res = await client.get("/api/v1/students", headers={"X-Active-Role": "recruiter"})
    assert header_res.status_code == 403
    assert header_res.json()["error_code"] == "AUTH_ROLE_FORBIDDEN"
    bad_header = await client.get("/api/v1/students", headers={"X-Active-Role": "superuser"})
    assert bad_header.status_code == 400


async def test_revoked_role_loses_access_immediately(
    world: World, client: AsyncClient, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    await login(client, world.emails["multi_a"], role="tnp_admin")
    assert (await client.get("/api/v1/students")).status_code == 200

    await _set_membership_status(owner_sessions, world, "multi_a", "tnp_admin", "revoked")

    denied = await client.get("/api/v1/students")
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "AUTH_ROLE_FORBIDDEN"
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["active_role"] is None
    assert me["available_roles"] == ["assessor"]

    # Refresh re-resolves to the only remaining role.
    refreshed = await client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["active_role"] == "assessor"


async def test_fully_revoked_membership_denies_tenant(
    world: World, client: AsyncClient, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    await login(client, world.emails["tnp_a"])
    await _set_membership_status(owner_sessions, world, "tnp_a", "tnp_admin", "revoked")
    denied = await client.get("/api/v1/students")
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "AUTH_TENANT_FORBIDDEN"


async def test_switching_tenants_changes_role_and_data_scope(
    world: World, client: AsyncClient
) -> None:
    first = await login(client, world.emails["cross"])
    assert first.json()["active_tenant_id"] == str(world.tenant_a)
    assert first.json()["active_role"] == "student"
    assert (await client.get("/api/v1/students")).status_code == 403  # student cannot list

    to_b = await _switch(client, world.tenant_b)
    assert to_b.status_code == 200
    assert to_b.json()["active_tenant_id"] == str(world.tenant_b)
    assert to_b.json()["active_role"] == "recruiter"
    listed = await client.get("/api/v1/students")
    assert listed.status_code == 200
    assert {p["tenant_id"] for p in listed.json()} == {str(world.tenant_b)}

    back = await _switch(client, world.tenant_a)
    assert back.json()["active_role"] == "student"


async def test_switch_to_foreign_tenant_is_denied(world: World, client: AsyncClient) -> None:
    await login(client, world.emails["tnp_a"])
    res = await _switch(client, world.tenant_b)
    assert res.status_code == 403
    assert res.json()["error_code"] == "AUTH_TENANT_FORBIDDEN"


async def test_me_reports_database_state(
    world: World, client: AsyncClient, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    await login(client, world.emails["student_a"])
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["user"]["is_active"] is True
    assert me["active_role"] == "student"

    async with owner_sessions() as session:
        await session.execute(
            text("UPDATE users SET is_active = false WHERE id = :id"),
            {"id": world.users["student_a"]},
        )
        await session.commit()
    # Deactivated accounts lose access on the next request.
    assert (await client.get("/api/v1/auth/me")).status_code == 401
