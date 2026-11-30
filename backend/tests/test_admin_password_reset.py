import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from core.security import create_access_token, get_password_hash, verify_password
from db.database import Base, get_db
from main import app
from models.password_reset_audit import PasswordResetAudit
from models.user import RoleEnum, User

engine = create_engine(
    "sqlite:///./test_admin_password_reset.db",
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    admin_1 = User(
        email="p3_admin1@test.com",
        full_name="Primary Admin",
        password_hash=get_password_hash("AdminPass123!"),
        role=RoleEnum.admin,
        is_active=True,
        account_status="active",
    )
    admin_2 = User(
        email="p3_admin2@test.com",
        full_name="Secondary Admin",
        password_hash=get_password_hash("AdminPass456!"),
        role=RoleEnum.admin,
        is_active=True,
        account_status="active",
    )
    staff = User(
        email="p3_staff@test.com",
        full_name="Staff Target",
        password_hash=get_password_hash("OldStaffPass123"),
        role=RoleEnum.staff,
        employee_id="EMP_P3_1",
        department="Plumbing",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    student = User(
        email="p3_student@test.com",
        full_name="Student Target",
        password_hash=get_password_hash("OldStudentPass123"),
        role=RoleEnum.student,
        student_id="STU_P3_1",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    db.add_all([admin_1, admin_2, staff, student])
    db.commit()
    db.close()

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _get_user(email: str) -> User:
    db = TestingSessionLocal()
    try:
        return db.query(User).filter(User.email == email).first()
    finally:
        db.close()


def _auth_headers(email: str) -> dict[str, str]:
    user = _get_user(email)
    token = create_access_token(data={"sub": str(user.id), "role": user.role.value})
    return {"Authorization": f"Bearer {token}"}


def test_manual_reset_for_student_and_staff():
    admin_headers = _auth_headers("p3_admin1@test.com")
    student = _get_user("p3_student@test.com")
    staff = _get_user("p3_staff@test.com")

    # Student manual reset
    res_stu = client.post(
        f"/api/v1/admin/users/{student.id}/reset-password",
        headers=admin_headers,
        json={
            "mode": "manual",
            "new_password": "ManualStudent99!",
            "reason": "Helpdesk\nverification\tpassed",
        },
    )
    assert res_stu.status_code == 200
    body_stu = res_stu.json()
    assert body_stu["user_id"] == student.id
    assert body_stu["mode"] == "manual"
    assert body_stu["must_change_password"] is True
    assert body_stu["temporary_password"] is None
    assert "password_hash" not in body_stu

    # Old password fails, new password succeeds
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "p3_student@test.com", "password": "OldStudentPass123"},
        ).status_code
        == 401
    )
    login_stu = client.post(
        "/api/v1/auth/login",
        json={"email": "p3_student@test.com", "password": "ManualStudent99!"},
    )
    assert login_stu.status_code == 200
    assert login_stu.json()["must_change_password"] is True

    # Staff manual reset
    res_stf = client.post(
        f"/api/v1/admin/users/{staff.id}/reset-password",
        headers=admin_headers,
        json={
            "mode": "manual",
            "new_password": "ManualStaff99!",
            "must_change_password": False,
        },
    )
    assert res_stf.status_code == 200
    assert res_stf.json()["must_change_password"] is False
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "p3_staff@test.com", "password": "ManualStaff99!"},
        ).status_code
        == 200
    )


def test_generate_temporary_password_for_staff():
    admin_headers = _auth_headers("p3_admin1@test.com")
    staff = _get_user("p3_staff@test.com")

    res = client.post(
        f"/api/v1/admin/users/{staff.id}/reset-password",
        headers=admin_headers,
        json={"mode": "generate", "reason": "Locked out"},
    )
    assert res.status_code == 200
    data = res.json()
    temp_pw = data["temporary_password"]
    assert isinstance(temp_pw, str)
    assert len(temp_pw) >= 12
    assert data["mode"] == "generate"
    assert data["must_change_password"] is True

    updated_staff = _get_user("p3_staff@test.com")
    assert verify_password(temp_pw, updated_staff.password_hash)
    assert not verify_password("ManualStaff99!", updated_staff.password_hash)


def test_admin_targets_and_non_admin_callers_rejected():
    admin1 = _get_user("p3_admin1@test.com")
    admin2 = _get_user("p3_admin2@test.com")
    student = _get_user("p3_student@test.com")
    admin1_headers = _auth_headers("p3_admin1@test.com")
    student_headers = _auth_headers("p3_student@test.com")
    staff_headers = _auth_headers("p3_staff@test.com")

    # Cannot reset self or another admin
    assert (
        client.post(
            f"/api/v1/admin/users/{admin1.id}/reset-password",
            headers=admin1_headers,
            json={"mode": "generate"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin/users/{admin2.id}/reset-password",
            headers=admin1_headers,
            json={"mode": "generate"},
        ).status_code
        == 403
    )

    # Non-admin callers rejected
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            headers=student_headers,
            json={"mode": "generate"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            headers=staff_headers,
            json={"mode": "generate"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            json={"mode": "generate"},
        ).status_code
        == 401
    )


def test_invalid_inputs_and_nonexistent_user():
    admin_headers = _auth_headers("p3_admin1@test.com")
    student = _get_user("p3_student@test.com")

    assert (
        client.post(
            "/api/v1/admin/users/999999/reset-password",
            headers=admin_headers,
            json={"mode": "generate"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/admin/users/0/reset-password",
            headers=admin_headers,
            json={"mode": "generate"},
        ).status_code
        == 422
    )
    # Invalid passwords in manual mode
    for bad_pw in ["short", "        ", "a" * 101]:
        assert (
            client.post(
                f"/api/v1/admin/users/{student.id}/reset-password",
                headers=admin_headers,
                json={"mode": "manual", "new_password": bad_pw},
            ).status_code
            == 422
        )
    # Missing new_password in manual mode
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            headers=admin_headers,
            json={"mode": "manual"},
        ).status_code
        == 422
    )
    # Providing new_password in generate mode
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            headers=admin_headers,
            json={"mode": "generate", "new_password": "ValidPassword123"},
        ).status_code
        == 422
    )
    # Reason > 255 chars
    assert (
        client.post(
            f"/api/v1/admin/users/{student.id}/reset-password",
            headers=admin_headers,
            json={"mode": "generate", "reason": "x" * 256},
        ).status_code
        == 422
    )


def test_rollback_on_audit_insertion_failure(monkeypatch):
    admin_headers = _auth_headers("p3_admin1@test.com")
    student_before = _get_user("p3_student@test.com")
    original_hash = student_before.password_hash
    original_flag = student_before.must_change_password

    db = TestingSessionLocal()
    audit_count_before = (
        db.query(PasswordResetAudit)
        .filter(PasswordResetAudit.target_user_id == student_before.id)
        .count()
    )
    db.close()

    def failing_commit(self):
        raise SQLAlchemyError("Simulated commit failure")

    monkeypatch.setattr("sqlalchemy.orm.session.Session.commit", failing_commit)

    res = client.post(
        f"/api/v1/admin/users/{student_before.id}/reset-password",
        headers=admin_headers,
        json={"mode": "manual", "new_password": "ShouldRollback123!", "must_change_password": False},
    )
    assert res.status_code == 500
    assert "Simulated commit failure" not in res.json()["detail"]

    monkeypatch.undo()

    student_after = _get_user("p3_student@test.com")
    assert student_after.password_hash == original_hash
    assert student_after.must_change_password == original_flag

    db = TestingSessionLocal()
    audit_count_after = (
        db.query(PasswordResetAudit)
        .filter(PasswordResetAudit.target_user_id == student_before.id)
        .count()
    )
    db.close()
    assert audit_count_after == audit_count_before


def test_password_reset_history_and_deleted_admin_handling():
    admin1_headers = _auth_headers("p3_admin1@test.com")
    student = _get_user("p3_student@test.com")

    # Add an audit row whose admin_user_id is NULL (simulating deleted Admin account)
    db = TestingSessionLocal()
    deleted_admin_audit = PasswordResetAudit(
        target_user_id=student.id,
        admin_user_id=None,
        mode="generate",
        must_change_password=True,
        reason="Historical reset",
    )
    db.add(deleted_admin_audit)
    db.commit()
    db.close()

    res = client.get(
        f"/api/v1/admin/users/{student.id}/password-reset-history",
        headers=admin1_headers,
    )
    assert res.status_code == 200
    history = res.json()
    assert len(history) >= 2

    # Newest first
    assert history[0]["id"] > history[-1]["id"]
    assert history[0]["admin_name"] == "Deleted Admin"
    assert history[0]["admin_email"] is None

    for item in history:
        assert "password" not in item
        assert "password_hash" not in item
        assert "temporary_password" not in item
        assert set(item.keys()) == {
            "id",
            "target_user_id",
            "admin_user_id",
            "admin_name",
            "admin_email",
            "mode",
            "must_change_password",
            "reason",
            "created_at",
        }
