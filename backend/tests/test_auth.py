import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from db.database import Base, get_db
from models.user import User, RoleEnum
from core.security import get_password_hash

SQLALCHEMY_DATABASE_URL = "sqlite:///./test.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()


client = TestClient(app)


def setup_module(module):
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    db.add_all([
        User(
            full_name="Test User",
            email="test@example.com",
            password_hash=get_password_hash("password123"),
            role=RoleEnum.student,
            is_active=True,
        ),
        User(
            full_name="Admin User",
            email="admin@example.com",
            password_hash=get_password_hash("adminpass123"),
            role=RoleEnum.admin,
            is_active=True,
        ),
        User(
            full_name="Inactive User",
            email="inactive@example.com",
            password_hash=get_password_hash("password123"),
            role=RoleEnum.student,
            is_active=False,
        ),
    ])
    db.commit()
    db.close()


def teardown_module(module):
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "payload",
    [
        {"full_name": "Test User", "email": "newstudent@example.com", "password": "password123"},
        {"full_name": "Hacker Admin", "email": "hacker_admin@example.com", "password": "password123", "role": "admin"},
        {"full_name": "Hacker Staff", "email": "hacker_staff@example.com", "password": "password123", "role": "staff"},
    ],
)
def test_public_registration_disabled(payload):
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 403

    db = TestingSessionLocal()
    created = db.query(User).filter(User.email == payload["email"]).first()
    db.close()
    assert created is None


def test_login_student_and_admin():
    student_res = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "password123"},
    )
    assert student_res.status_code == 200
    assert "access_token" in student_res.json()
    assert student_res.json()["token_type"] == "bearer"
    assert student_res.json()["role"] == "student"

    admin_res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "adminpass123"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["role"] == "admin"


def test_login_invalid_password():
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "wrongpassword"},
    )
    assert response.status_code == 401


def test_me_endpoint():
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "password123"},
    )
    token = login_response.json()["access_token"]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "test@example.com"
    assert "password_hash" not in data


def test_me_endpoint_missing_token():
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_me_endpoint_invalid_token():
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalidtoken"},
    )
    assert response.status_code == 401


def test_inactive_user_rejected_403():
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": "password123"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Inactive user"


def test_login_email_case_and_whitespace_normalization():
    # Mixed-case and leading/trailing spaces should authenticate
    for email_input in ("Test@Example.COM", "  TEST@example.com  "):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": email_input, "password": "password123"},
        )
        assert res.status_code == 200
        assert res.json()["access_token"]

    # Wrong password still returns 401
    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "Test@Example.COM", "password": "wrongpassword"},
    )
    assert bad_pw.status_code == 401

    # Inactive/pending account restrictions remain unchanged even with mixed-case email
    inactive_res = client.post(
        "/api/v1/auth/login",
        json={"email": "  INACTIVE@Example.com ", "password": "password123"},
    )
    assert inactive_res.status_code == 403
    assert inactive_res.json()["detail"] == "Inactive user"


def test_forced_password_change_without_current_password_and_security_guards():
    # 4. Unauthenticated users cannot change passwords
    unauth_res = client.post(
        "/api/v1/auth/change-password",
        json={"new_password": "SomeNewPassword123"},
    )
    assert unauth_res.status_code == 401

    # 2. Normal user (must_change_password=False) cannot change password with wrong or missing current_password
    normal_login = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "password123"},
    )
    normal_headers = {"Authorization": f"Bearer {normal_login.json()['access_token']}"}
    assert (
        client.post(
            "/api/v1/auth/change-password",
            headers=normal_headers,
            json={"current_password": "wrongpassword", "new_password": "NewPassword123"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/change-password",
            headers=normal_headers,
            json={"new_password": "NewPassword123"},
        ).status_code
        == 400
    )

    # Create a forced-change student user
    db = TestingSessionLocal()
    try:
        forced_user = User(
            full_name="Forced User",
            email="forced.user@example.com",
            password_hash=get_password_hash("TempResetPass123!"),
            role=RoleEnum.student,
            is_active=True,
            account_status="active",
            must_change_password=True,
        )
        db.add(forced_user)
        db.commit()
    finally:
        db.close()

    forced_login = client.post(
        "/api/v1/auth/login",
        json={"email": "forced.user@example.com", "password": "TempResetPass123!"},
    )
    assert forced_login.status_code == 200
    assert forced_login.json()["must_change_password"] is True
    forced_headers = {"Authorization": f"Bearer {forced_login.json()['access_token']}"}

    # Cannot reuse temporary password even without current_password
    reuse_res = client.post(
        "/api/v1/auth/change-password",
        headers=forced_headers,
        json={"new_password": "TempResetPass123!"},
    )
    assert reuse_res.status_code == 400

    # 1. Forced-change user can change password without supplying current_password
    change_res = client.post(
        "/api/v1/auth/change-password",
        headers=forced_headers,
        json={"new_password": "UserChosenPass123!"},
    )
    assert change_res.status_code == 200

    # 3. Successful forced change clears must_change_password
    me_res = client.get("/api/v1/auth/me", headers=forced_headers)
    assert me_res.status_code == 200
    assert me_res.json()["must_change_password"] is False

    relogin_res = client.post(
        "/api/v1/auth/login",
        json={"email": "forced.user@example.com", "password": "UserChosenPass123!"},
    )
    assert relogin_res.status_code == 200
    assert relogin_res.json()["must_change_password"] is False
