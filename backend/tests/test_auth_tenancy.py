"""Unit and PostgreSQL RLS integration tests for authentication, RBAC, and multi-tenancy."""

import os
import uuid

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.config import Settings
from app.core.database import build_async_engine, build_session_factory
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
from app.modules.identity.models import Role, Tenant, TenantMembership, User
from app.modules.identity.repository import set_rls_tenant_context, set_rls_user_context
from app.modules.students.models import StudentProfile

LIVE_DB_SKIP = pytest.mark.skipif(
    os.getenv("RUN_LIVE_DB_TESTS") != "1",
    reason="Set RUN_LIVE_DB_TESTS=1 to run PostgreSQL + RLS integration tests",
)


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


@LIVE_DB_SKIP
async def test_full_auth_rbac_and_cross_tenant_rls_isolation(
    test_settings: Settings,
) -> None:
    """Verify registration, login, RBAC, CSRF, RLS tenant isolation, expiry, and logout."""
    engine = build_async_engine(test_settings)
    session_factory = build_session_factory(engine)
    suffix = str(uuid.uuid4())[:8]

    slug_a = f"college-a-{suffix}"
    slug_b = f"college-b-{suffix}"
    tnp_a_email = f"tnp-a-{suffix}@test.demo"
    recruiter_a_email = f"recruiter-a-{suffix}@test.demo"
    student_b_email = f"student-b-{suffix}@test.demo"
    demo_pw = "ValidPass123!"

    try:
        async with session_factory() as session:
            tenant_a = Tenant(slug=slug_a, name="College A", status="active")
            tenant_b = Tenant(slug=slug_b, name="College B", status="active")
            session.add_all([tenant_a, tenant_b])
            await session.flush()

            tnp_a = User(
                email=tnp_a_email,
                password_hash=hash_password(demo_pw),
                full_name="TNP Officer A",
                is_active=True,
            )
            recruiter_a = User(
                email=recruiter_a_email,
                password_hash=hash_password(demo_pw),
                full_name="Recruiter A",
                is_active=True,
            )
            student_b = User(
                email=student_b_email,
                password_hash=hash_password(demo_pw),
                full_name="Student B",
                is_active=True,
            )
            session.add_all([tnp_a, recruiter_a, student_b])
            await session.flush()

            await set_rls_user_context(session, tnp_a.id)
            await set_rls_tenant_context(session, tenant_a.id)
            session.add(
                TenantMembership(
                    tenant_id=tenant_a.id,
                    user_id=tnp_a.id,
                    role=Role.TNP_ADMIN.value,
                    status="active",
                )
            )

            await set_rls_user_context(session, recruiter_a.id)
            session.add(
                TenantMembership(
                    tenant_id=tenant_a.id,
                    user_id=recruiter_a.id,
                    role=Role.RECRUITER.value,
                    status="active",
                )
            )

            await set_rls_user_context(session, student_b.id)
            await set_rls_tenant_context(session, tenant_b.id)
            session.add(
                TenantMembership(
                    tenant_id=tenant_b.id,
                    user_id=student_b.id,
                    role=Role.STUDENT.value,
                    status="active",
                )
            )
            profile_b = StudentProfile(
                tenant_id=tenant_b.id,
                user_id=student_b.id,
                roll_number=f"B-{suffix}",
                department="ECE",
                graduation_year=2027,
            )
            session.add(profile_b)
            await session.commit()
            tenant_a_id = tenant_a.id
            tenant_b_id = tenant_b.id
            profile_b_id = profile_b.id

        app = create_app(test_settings)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)

            # 1. Student registration in College A
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                reg_res = await client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": f"stu-a-{suffix}@test.demo",
                        "password": demo_pw,
                        "full_name": "Student A",
                        "tenant_slug": slug_a,
                        "roll_number": f"A-{suffix}",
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
                assert own_res.json()["roll_number"] == f"A-{suffix}"

                list_denied = await client.get("/api/v1/students")
                assert list_denied.status_code == 403
                assert list_denied.json()["error_code"] == "AUTH_FORBIDDEN"

            # 2. Invalid login
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                bad_login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": tnp_a_email, "password": "WrongPassword123"},
                )
                assert bad_login.status_code == 401
                assert bad_login.json()["error_code"] == "AUTH_INVALID_CREDENTIALS"

                # 3. Valid TNP Admin login + Cross-tenant isolation checks
                ok_login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": tnp_a_email, "password": demo_pw},
                )
                assert ok_login.status_code == 200
                assert ok_login.json()["active_role"] == "tnp_admin"

                # Listing students in College A only returns College A's student
                list_a = await client.get("/api/v1/students")
                assert list_a.status_code == 200
                ids_a = {item["id"] for item in list_a.json()}
                assert str(profile_b_id) not in ids_a

                # Attempting to fetch College B's student by UUID returns 404
                cross_get = await client.get(f"/api/v1/students/{profile_b_id}")
                assert cross_get.status_code == 404

                # Attempting to spoof X-Tenant-ID to College B returns 403
                spoof_res = await client.get(
                    "/api/v1/students",
                    headers={"X-Tenant-ID": str(tenant_b_id)},
                )
                assert spoof_res.status_code == 403
                assert spoof_res.json()["error_code"] == "AUTH_TENANT_FORBIDDEN"

                # 4. CSRF check on logout without X-CSRF-Token
                no_csrf_logout = await client.post("/api/v1/auth/logout")
                assert no_csrf_logout.status_code == 403
                assert no_csrf_logout.json()["error_code"] == "AUTH_CSRF_INVALID"

                # Valid logout with CSRF header revokes session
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
                    tenant_id=tenant_a_id,
                    role=Role.TNP_ADMIN.value,
                    secret=test_settings.jwt_secret,
                    algorithm=test_settings.jwt_algorithm,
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
                    json={"email": recruiter_a_email, "password": demo_pw},
                )
                assert rec_login.status_code == 200
                csrf_rec = client.cookies[CSRF_COOKIE_NAME]
                forbidden_create = await client.post(
                    "/api/v1/students",
                    headers={CSRF_HEADER_NAME: csrf_rec},
                    json={
                        "user_id": str(uuid.uuid4()),
                        "roll_number": "X-1",
                        "department": "CSE",
                        "graduation_year": 2027,
                    },
                )
                assert forbidden_create.status_code == 403
                assert forbidden_create.json()["error_code"] == "AUTH_FORBIDDEN"

        # 6. Direct PostgreSQL RLS verification at DB layer (under non-superuser placeme_app role)
        async with session_factory() as session:
            await session.execute(text("SET LOCAL ROLE placeme_app"))
            await set_rls_tenant_context(session, tenant_a_id)
            raw_res = await session.execute(
                select(StudentProfile).where(StudentProfile.id == profile_b_id)
            )
            assert raw_res.scalar_one_or_none() is None

            await set_rls_tenant_context(session, tenant_b_id)
            own_res = await session.execute(
                select(StudentProfile).where(StudentProfile.id == profile_b_id)
            )
            assert own_res.scalar_one_or_none() is not None
    finally:
        await engine.dispose()
