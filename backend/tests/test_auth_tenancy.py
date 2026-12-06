"""Unit and PostgreSQL RLS integration tests for authentication, RBAC, and multi-tenancy."""

import uuid

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.main import create_app
from app.modules.identity.dependencies import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
)
from app.modules.identity.models import Role
from app.modules.identity.repository import set_rls_tenant_context
from app.modules.students.models import StudentProfile
from tests.conftest import TEST_PASSWORD, World, live_db, make_settings


def test_argon2_password_hashing_and_verification() -> None:
    hashed = hash_password("SecurePass123")
    assert hashed.startswith("$argon2")
    assert verify_password("SecurePass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False


@pytest.mark.parametrize(
    "weak_password",
    [
        "short1A",
        "alllowercase123",
        "ALLUPPERCASE123",
        "NoDigitsHere",
    ],
)
def test_password_strength_rejects_weak_passwords(weak_password: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(weak_password)


def test_access_token_roundtrip_and_expiry() -> None:
    uid = uuid.uuid4()
    sid = uuid.uuid4()
    tid = uuid.uuid4()
    secret = "unit_test_secret_at_least_32_characters_long"

    valid_token = create_access_token(
        user_id=uid,
        session_id=sid,
        tenant_id=tid,
        role=Role.STUDENT.value,
        secret=secret,
        algorithm="HS256",
        expires_minutes=15,
    )
    decoded = decode_access_token(valid_token, secret=secret, algorithm="HS256")
    assert decoded["sub"] == str(uid)
    assert decoded["tid"] == str(tid)
    assert decoded["role"] == "student"

    expired_token = create_access_token(
        user_id=uid,
        session_id=sid,
        tenant_id=tid,
        role=Role.STUDENT.value,
        secret=secret,
        algorithm="HS256",
        expires_minutes=-1,
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token, secret=secret, algorithm="HS256")


async def test_unauthenticated_access_rejected(async_client: AsyncClient) -> None:
    me_res = await async_client.get("/api/v1/auth/me")
    assert me_res.status_code == 401
    assert me_res.json()["error_code"] == "AUTH_UNAUTHENTICATED"

    student_res = await async_client.get("/api/v1/students/me")
    assert student_res.status_code == 401
    assert student_res.json()["error_code"] == "AUTH_UNAUTHENTICATED"


@live_db
async def test_full_auth_rbac_and_cross_tenant_rls_isolation(world: World, app_sessions) -> None:
    """Regression: registration, login, RBAC, CSRF, tenant isolation, expiry, and logout."""
    # Registration is disabled by default (Phase 01); this scenario enables it on an
    # isolated test database to keep covering the enabled code path.
    settings: Settings = make_settings(allow_public_registration=True)
    suffix = world.suffix
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)

        # 1. Student registration in College A
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg_res = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"stu-new-{suffix}@test.demo",
                    "password": TEST_PASSWORD,
                    "full_name": "Student New",
                    "tenant_slug": world.slug_a,
                    "roll_number": f"NEW-{suffix}",
                    "department": "CSE",
                    "graduation_year": 2027,
                },
            )
            assert reg_res.status_code == 201
            assert reg_res.json()["active_role"] == "student"
            assert ACCESS_COOKIE_NAME in client.cookies

            # Student can view own profile, but cannot list all students (RBAC)
            own_res = await client.get("/api/v1/students/me")
            assert own_res.status_code == 200
            assert own_res.json()["roll_number"] == f"NEW-{suffix}"

            list_denied = await client.get("/api/v1/students")
            assert list_denied.status_code == 403
            assert list_denied.json()["error_code"] == "AUTH_FORBIDDEN"

        # 2. Invalid login
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            bad_login = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails["tnp_a"], "password": "WrongPassword123"},
            )
            assert bad_login.status_code == 401
            assert bad_login.json()["error_code"] == "AUTH_INVALID_CREDENTIALS"

            # 3. Valid TNP Admin login + Cross-tenant isolation checks
            ok_login = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails["tnp_a"], "password": TEST_PASSWORD},
            )
            assert ok_login.status_code == 200
            assert ok_login.json()["active_role"] == "tnp_admin"

            list_a = await client.get("/api/v1/students")
            assert list_a.status_code == 200
            ids_a = {item["id"] for item in list_a.json()}
            assert str(world.profiles["student_b"]) not in ids_a
            assert str(world.profiles["student_a"]) in ids_a

            cross_get = await client.get(f"/api/v1/students/{world.profiles['student_b']}")
            assert cross_get.status_code == 404

            spoof_res = await client.get(
                "/api/v1/students",
                headers={"X-Tenant-ID": str(world.tenant_b)},
            )
            assert spoof_res.status_code == 403
            assert spoof_res.json()["error_code"] == "AUTH_TENANT_FORBIDDEN"

            # 4. CSRF check on logout without X-CSRF-Token
            no_csrf_logout = await client.post("/api/v1/auth/logout")
            assert no_csrf_logout.status_code == 403
            assert no_csrf_logout.json()["error_code"] == "AUTH_CSRF_INVALID"

            csrf_token = client.cookies[CSRF_COOKIE_NAME]
            old_access_cookie = client.cookies[ACCESS_COOKIE_NAME]
            logout_res = await client.post(
                "/api/v1/auth/logout",
                headers={CSRF_HEADER_NAME: csrf_token},
            )
            assert logout_res.status_code == 204

            # Replaying old access cookie after logout fails
            client.cookies.set(ACCESS_COOKIE_NAME, old_access_cookie)
            replay_res = await client.get("/api/v1/auth/me")
            assert replay_res.status_code == 401

            # Expired JWT returns AUTH_SESSION_EXPIRED
            expired_jwt = create_access_token(
                user_id=uuid.uuid4(),
                session_id=uuid.uuid4(),
                tenant_id=world.tenant_a,
                role=Role.TNP_ADMIN.value,
                secret=settings.jwt_secret,
                algorithm=settings.jwt_algorithm,
                expires_minutes=-5,
            )
            client.cookies.set(ACCESS_COOKIE_NAME, expired_jwt)
            exp_res = await client.get("/api/v1/auth/me")
            assert exp_res.status_code == 401
            assert exp_res.json()["error_code"] == "AUTH_SESSION_EXPIRED"

        # 5. Recruiter role restriction check (cannot create student profiles)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            rec_login = await client.post(
                "/api/v1/auth/login",
                json={"email": world.emails["recruiter_a"], "password": TEST_PASSWORD},
            )
            assert rec_login.status_code == 200
            forbidden_create = await client.post(
                "/api/v1/students",
                headers={CSRF_HEADER_NAME: client.cookies[CSRF_COOKIE_NAME]},
                json={
                    "user_id": str(world.users["student_a2"]),
                    "roll_number": "X-1",
                    "department": "CSE",
                    "graduation_year": 2027,
                },
            )
            assert forbidden_create.status_code == 403
            assert forbidden_create.json()["error_code"] == "AUTH_FORBIDDEN"

    # 6. PostgreSQL RLS on the real runtime connection (placeme_app), no SET ROLE.
    async with app_sessions() as session:
        await set_rls_tenant_context(session, world.tenant_a)
        raw_res = await session.execute(
            select(StudentProfile).where(StudentProfile.id == world.profiles["student_b"])
        )
        assert raw_res.scalar_one_or_none() is None
        await session.rollback()

        await set_rls_tenant_context(session, world.tenant_b)
        own_res = await session.execute(
            select(StudentProfile).where(StudentProfile.id == world.profiles["student_b"])
        )
        assert own_res.scalar_one_or_none() is not None
