"""Phase 01 (E): student-profile creation validation, ownership and transaction handling."""

import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import AppError
from app.main import create_app
from app.modules.identity import repository as identity_repo
from app.modules.identity.dependencies import TenantContext
from app.modules.identity.models import Role
from app.modules.students import repository as student_repo
from app.modules.students import service as student_service
from app.modules.students.schemas import StudentProfileCreate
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


async def _create(client: AsyncClient, user_id, roll: str):
    return await client.post(
        "/api/v1/students",
        headers=csrf_headers(client),
        json={
            "user_id": str(user_id),
            "roll_number": roll,
            "department": "CSE",
            "graduation_year": 2027,
        },
    )


async def test_valid_profile_creation_is_audited(
    world: World, client: AsyncClient, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    await login(client, world.emails["tnp_a"])
    res = await _create(client, world.users["student_a2"], f"OK-{world.suffix}")
    assert res.status_code == 201
    body = res.json()
    assert body["tenant_id"] == str(world.tenant_a)
    assert body["user_id"] == str(world.users["student_a2"])

    async with owner_sessions() as session:
        row = (
            await session.execute(
                text(
                    "SELECT tenant_id, actor_user_id, entity_id, metadata FROM audit_logs "
                    "WHERE event_type = 'student_profile.created' AND entity_id = :id"
                ),
                {"id": body["id"]},
            )
        ).one()
    assert row.tenant_id == world.tenant_a
    assert row.actor_user_id == world.users["tnp_a"]
    assert row.metadata["student_user_id"] == str(world.users["student_a2"])


async def test_unknown_user_is_not_found(world: World, client: AsyncClient) -> None:
    await login(client, world.emails["tnp_a"])
    res = await _create(client, uuid.uuid4(), f"U-{world.suffix}")
    assert res.status_code == 404
    assert res.json()["error_code"] == "STUDENT_USER_NOT_FOUND"


async def test_user_from_another_tenant_is_not_found(world: World, client: AsyncClient) -> None:
    await login(client, world.emails["tnp_a"])
    res = await _create(client, world.users["student_b"], f"XT-{world.suffix}")
    assert res.status_code == 404
    assert res.json()["error_code"] == "STUDENT_USER_NOT_FOUND"


async def test_user_without_student_membership_is_rejected(
    world: World, client: AsyncClient
) -> None:
    await login(client, world.emails["tnp_a"])
    res = await _create(client, world.users["recruiter_a"], f"R-{world.suffix}")
    assert res.status_code == 400
    assert res.json()["error_code"] == "STUDENT_MEMBERSHIP_REQUIRED"


async def test_duplicate_profile_and_roll_number_conflicts(
    world: World, client: AsyncClient
) -> None:
    await login(client, world.emails["tnp_a"])
    dup_profile = await _create(client, world.users["student_a"], f"D-{world.suffix}")
    assert dup_profile.status_code == 409
    assert dup_profile.json()["error_code"] == "STUDENT_PROFILE_EXISTS"

    dup_roll = await _create(client, world.users["student_a3"], f"A-001-{world.suffix}")
    assert dup_roll.status_code == 409
    assert dup_roll.json()["error_code"] == "STUDENT_ROLL_NUMBER_EXISTS"


async def test_student_cannot_read_another_students_profile(
    world: World, client: AsyncClient, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    await login(client, world.emails["student_a"])
    own = await client.get(f"/api/v1/students/{world.profiles['student_a']}")
    assert own.status_code == 200

    await login(client, world.emails["tnp_a"])
    created = await _create(client, world.users["student_a2"], f"P-{world.suffix}")
    assert created.status_code == 201

    await login(client, world.emails["student_a"])
    other = await client.get(f"/api/v1/students/{created.json()['id']}")
    assert other.status_code == 403
    assert other.json()["error_code"] == "AUTH_FORBIDDEN"


async def test_recruiter_and_student_cannot_create_profiles(
    world: World, client: AsyncClient
) -> None:
    for name in ("recruiter_a", "student_a"):
        await login(client, world.emails[name])
        res = await _create(client, world.users["student_a2"], f"F-{name}-{world.suffix}")
        assert res.status_code == 403, name
        assert res.json()["error_code"] == "AUTH_FORBIDDEN"


async def test_integrity_error_rolls_back_whole_unit_of_work(
    world: World,
    app_sessions: async_sessionmaker[AsyncSession],
    owner_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simulate a lost race: the pre-check passes but the unique constraint fires."""

    async def _no_conflict(*_args: object, **_kwargs: object) -> bool:
        return False

    monkeypatch.setattr(student_repo, "roll_number_exists", _no_conflict)
    taken_roll = f"A-001-{world.suffix}"
    ctx = TenantContext(
        user_id=world.users["tnp_a"],
        tenant_id=world.tenant_a,
        role=Role.TNP_ADMIN,
        membership_id=uuid.uuid4(),
        available_roles=(Role.TNP_ADMIN,),
    )
    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, world.users["tnp_a"])
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        with pytest.raises(AppError) as excinfo:
            await student_service.create_profile(
                session,
                tenant_ctx=ctx,
                payload=StudentProfileCreate(
                    user_id=world.users["student_a3"],
                    roll_number=taken_roll,
                    department="CSE",
                    graduation_year=2027,
                ),
            )
    assert excinfo.value.status_code == 409
    assert excinfo.value.error_code == "STUDENT_ROLL_NUMBER_EXISTS"

    async with owner_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        profiles = (
            await session.execute(
                text("SELECT count(*) FROM student_profiles WHERE user_id = :u"),
                {"u": world.users["student_a3"]},
            )
        ).scalar_one()
        audits = (
            await session.execute(
                text(
                    "SELECT count(*) FROM audit_logs WHERE event_type = "
                    "'student_profile.created' AND metadata->>'student_user_id' = :u"
                ),
                {"u": str(world.users["student_a3"])},
            )
        ).scalar_one()
    assert profiles == 0
    assert audits == 0
