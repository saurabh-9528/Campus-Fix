import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from core.security import create_access_token, get_password_hash
from db.database import Base, get_db
from main import app
from models.password_reset_audit import PasswordResetAudit
from models.user import RoleEnum, User

engine = create_engine(
    "sqlite:///./test_password_reset_phase2.db",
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
    admin = User(
        email="p2_admin@test.com",
        full_name="Phase2 Admin",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.admin,
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    staff_forced = User(
        email="p2_staff_forced@test.com",
        full_name="Phase2 Staff Forced",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.staff,
        employee_id="EMP_P2_1",
        department="Electrical",
        is_active=True,
        account_status="active",
        must_change_password=True,
    )
    staff_ok = User(
        email="p2_staff_ok@test.com",
        full_name="Phase2 Staff OK",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.staff,
        employee_id="EMP_P2_2",
        department="Electrical",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    student_forced = User(
        email="p2_student_forced@test.com",
        full_name="Phase2 Student Forced",
        password_hash=get_password_hash("TempPass123"),
        role=RoleEnum.student,
        student_id="STU_P2_1",
        is_active=True,
        account_status="active",
        must_change_password=True,
    )
    student_ok = User(
        email="p2_student_ok@test.com",
        full_name="Phase2 Student OK",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.student,
        student_id="STU_P2_2",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    db.add_all([admin, staff_forced, staff_ok, student_forced, student_ok])
    db.commit()
    db.close()

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _auth_headers(email: str) -> dict[str, str]:
    db = TestingSessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        token = create_access_token(data={"sub": str(user.id), "role": user.role.value})
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def test_student_must_change_password_blocked_until_changed():
    headers = _auth_headers("p2_student_forced@test.com")

    blocked_res = client.get("/api/v1/complaints/student/", headers=headers)
    assert blocked_res.status_code == 403
    assert "Password change required" in blocked_res.json()["detail"]

    # /auth/change-password must remain accessible
    change_res = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={
            "current_password": "TempPass123",
            "new_password": "NewSecurePassword123",
        },
    )
    assert change_res.status_code == 200

    # Once changed, student regains access
    allowed_res = client.get("/api/v1/complaints/student/", headers=headers)
    assert allowed_res.status_code == 200


def test_student_without_must_change_password_retains_access():
    headers = _auth_headers("p2_student_ok@test.com")
    res = client.get("/api/v1/complaints/student/", headers=headers)
    assert res.status_code == 200


def test_staff_and_admin_authorization_preserved():
    staff_forced_headers = _auth_headers("p2_staff_forced@test.com")
    staff_ok_headers = _auth_headers("p2_staff_ok@test.com")
    admin_headers = _auth_headers("p2_admin@test.com")

    assert client.get("/api/v1/staff/complaints", headers=staff_forced_headers).status_code == 403
    assert client.get("/api/v1/staff/complaints", headers=staff_ok_headers).status_code == 200
    assert client.get("/api/v1/admin/complaints", headers=admin_headers).status_code == 200


def test_password_reset_audit_model_schema_and_relationships():
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    assert "password_reset_audits" in tables

    columns = {col["name"]: col for col in inspector.get_columns("password_reset_audits")}
    expected_cols = {
        "id",
        "target_user_id",
        "admin_user_id",
        "mode",
        "must_change_password",
        "reason",
        "created_at",
    }
    assert expected_cols.issubset(set(columns.keys()))

    # Ensure no password or hash columns exist on the audit table
    forbidden_terms = ("password_hash", "plain_password", "temporary_password", "temp_password")
    for col_name in columns:
        assert col_name != "password"
        assert not any(term in col_name for term in forbidden_terms)

    fks = inspector.get_foreign_keys("password_reset_audits")
    fk_by_col = {fk["constrained_columns"][0]: fk for fk in fks}
    assert fk_by_col["target_user_id"]["referred_table"] == "users"
    assert fk_by_col["target_user_id"]["options"].get("ondelete") == "CASCADE"
    assert fk_by_col["admin_user_id"]["referred_table"] == "users"
    assert fk_by_col["admin_user_id"]["options"].get("ondelete") == "SET NULL"

    db = TestingSessionLocal()
    try:
        admin = db.query(User).filter(User.email == "p2_admin@test.com").first()
        student = db.query(User).filter(User.email == "p2_student_ok@test.com").first()

        audit = PasswordResetAudit(
            target_user_id=student.id,
            admin_user_id=admin.id,
            mode="manual",
            must_change_password=True,
            reason="Verified identity at helpdesk",
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)

        assert audit.id is not None
        assert audit.created_at is not None
        assert audit.target_user.id == student.id
        assert audit.admin_user.id == admin.id
    finally:
        db.close()


def test_forced_password_change_blocks_notifications_fcm_and_upload():
    db = TestingSessionLocal()
    try:
        student_temp = User(
            email="p51_student_forced@test.com",
            full_name="P51 Student Forced",
            password_hash=get_password_hash("TempPass123"),
            role=RoleEnum.student,
            student_id="STU_P51_1",
            is_active=True,
            account_status="active",
            must_change_password=True,
        )
        db.add(student_temp)
        db.commit()
    finally:
        db.close()

    student_forced_headers = _auth_headers("p51_student_forced@test.com")
    staff_forced_headers = _auth_headers("p2_staff_forced@test.com")
    student_ok_headers = _auth_headers("p2_student_ok@test.com")
    staff_ok_headers = _auth_headers("p2_staff_ok@test.com")
    admin_headers = _auth_headers("p2_admin@test.com")

    # Both Student and Staff with must_change_password=True are blocked on notifications, FCM, upload
    for headers in (student_forced_headers, staff_forced_headers):
        assert client.get("/api/v1/notifications/", headers=headers).status_code == 403
        assert client.get("/api/v1/notifications/unread-count", headers=headers).status_code == 403
        assert client.patch("/api/v1/notifications/read-all", headers=headers).status_code == 403
        assert (
            client.post(
                "/api/v1/notifications/fcm-tokens",
                headers=headers,
                json={"token": "test-fcm-token-value-12345"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/upload/",
                headers=headers,
                files={"file": ("test.png", b"not-an-image", "image/png")},
            ).status_code
            == 403
        )
        assert (
            client.get("/api/v1/upload/files/nonexistent.png", headers=headers).status_code == 403
        )

    # /auth/change-password remains accessible for forced student
    assert (
        client.post(
            "/api/v1/auth/change-password",
            headers=student_forced_headers,
            json={"current_password": "TempPass123", "new_password": "NewStudentPass123!"},
        ).status_code
        == 200
    )
    # After password change, student regains notification/FCM/upload access
    assert client.get("/api/v1/notifications/", headers=student_forced_headers).status_code == 200

    # Student and Staff with must_change_password=False & Admin retain permitted access
    for headers in (student_ok_headers, staff_ok_headers, admin_headers):
        assert client.get("/api/v1/notifications/", headers=headers).status_code == 200
        assert client.get("/api/v1/notifications/unread-count", headers=headers).status_code == 200
        assert (
            client.get("/api/v1/upload/files/nonexistent.png", headers=headers).status_code == 400
        )
