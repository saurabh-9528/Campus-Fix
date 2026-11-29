import logging
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.config import settings
from core.security import get_password_hash
from db.database import Base, get_db
from main import app
from models.user import RoleEnum, User
from services import whatsapp_notifier

engine = create_engine(
    "sqlite:///./test_whatsapp_notifications.db",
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
    student = User(
        email="student_wa@test.com",
        full_name="Student User",
        password_hash=get_password_hash("password"),
        role=RoleEnum.student,
        is_active=True,
    )
    admin = User(
        email="admin_wa@test.com",
        full_name="Admin User",
        password_hash=get_password_hash("password"),
        role=RoleEnum.admin,
        is_active=True,
        whatsapp_number="+15550001111",
    )
    staff = User(
        email="staff_wa@test.com",
        full_name="Staff User",
        password_hash=get_password_hash("password"),
        role=RoleEnum.staff,
        is_active=True,
        account_status="active",
        employee_id="EMPWA1",
        department="Electrical",
        whatsapp_number="+15550002222",
    )
    db.add_all([student, admin, staff])
    db.commit()
    db.close()

    yield

    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


def _get_token(email: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "password"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_whatsapp_notifier_noop_when_unconfigured(monkeypatch, caplog):
    monkeypatch.setattr(settings, "WHATSAPP_WEBHOOK_URL", None)

    with caplog.at_level(logging.WARNING):
        sent = whatsapp_notifier.notify_complaint_recipients_whatsapp(
            event="complaint.created",
            complaint_id=42,
            title="Leaking sink",
            category="water",
            priority="high",
            location="Hostel B",
            recipients=[{"role": "admin", "name": "Admin User", "phone": "+15550001111"}],
        )

    assert sent == 0
    assert "not configured" in caplog.text.lower()


def test_whatsapp_webhook_payload_secret_and_error_handling(monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_WEBHOOK_URL", "https://example.com/wa-hook")
    monkeypatch.setattr(settings, "WHATSAPP_WEBHOOK_SECRET", "super-secret")
    monkeypatch.setattr(settings, "WHATSAPP_WEBHOOK_TIMEOUT_SECONDS", 3.5)

    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_post = MagicMock(return_value=mock_response)
    monkeypatch.setattr(whatsapp_notifier.httpx, "post", mock_post)

    sent = whatsapp_notifier.notify_complaint_recipients_whatsapp(
        event="complaint.created",
        complaint_id=7,
        title="WiFi down",
        category="internet",
        priority="medium",
        location="Library",
        recipients=[{"role": "admin", "name": "Admin User", "phone": "+15550001111"}],
    )
    assert sent == 1
    mock_post.assert_called_once()
    call_kwargs = mock_post.call_args.kwargs
    assert call_kwargs["timeout"] == 3.5
    assert call_kwargs["headers"]["X-Webhook-Secret"] == "super-secret"
    assert call_kwargs["headers"]["Authorization"] == "Bearer super-secret"
    assert call_kwargs["json"] == {
        "event": "complaint.created",
        "complaint_id": 7,
        "title": "WiFi down",
        "category": "internet",
        "priority": "medium",
        "location": "Library",
        "recipient_role": "admin",
        "recipient_name": "Admin User",
        "recipient_phone": "+15550001111",
        "complaint_url": f"{settings.FRONTEND_APP_URL.rstrip('/')}/admin/complaints/7",
    }

    # Network failure must be swallowed cleanly without raising
    monkeypatch.setattr(
        whatsapp_notifier.httpx,
        "post",
        MagicMock(side_effect=RuntimeError("network down")),
    )
    assert whatsapp_notifier.send_whatsapp_webhook(call_kwargs["json"]) is False


def test_create_complaint_triggers_whatsapp_background_task(monkeypatch):
    captured = []

    def fake_notify(**kwargs):
        captured.append(kwargs)
        return len(kwargs.get("recipients", []))

    monkeypatch.setattr(
        "api.routers.complaints.notify_complaint_recipients_whatsapp",
        fake_notify,
    )

    token = _get_token("student_wa@test.com")
    response = client.post(
        "/api/v1/complaints/student/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Power outage",
            "description": "No power in block C",
            "category": "electrical",
            "location": "Block C",
            "priority": "high",
        },
    )
    assert response.status_code == 201
    complaint_id = response.json()["id"]

    assert len(captured) == 1
    assert captured[0]["event"] == "complaint.created"
    assert captured[0]["complaint_id"] == complaint_id
    assert captured[0]["title"] == "Power outage"
    assert captured[0]["location"] == "Block C"
    assert captured[0]["recipients"] == [
        {"role": "admin", "name": "Admin User", "phone": "+15550001111"}
    ]


def test_assign_complaint_triggers_whatsapp_background_task(monkeypatch):
    captured = []

    def fake_notify(**kwargs):
        captured.append(kwargs)
        return len(kwargs.get("recipients", []))

    monkeypatch.setattr(
        "api.routers.admin.notify_complaint_recipients_whatsapp",
        fake_notify,
    )

    student_token = _get_token("student_wa@test.com")
    create_resp = client.post(
        "/api/v1/complaints/student/",
        headers={"Authorization": f"Bearer {student_token}"},
        json={
            "title": "AC broken",
            "description": "Warm air only",
            "category": "electrical",
            "location": "Room 101",
            "priority": "medium",
        },
    )
    assert create_resp.status_code == 201
    complaint_id = create_resp.json()["id"]

    db = TestingSessionLocal()
    staff = db.query(User).filter(User.email == "staff_wa@test.com").first()
    db.close()

    admin_token = _get_token("admin_wa@test.com")
    assign_resp = client.patch(
        f"/api/v1/admin/complaints/{complaint_id}/assign",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"staff_id": staff.id},
    )
    assert assign_resp.status_code == 200

    assert len(captured) == 1
    assert captured[0]["event"] == "complaint.assigned"
    assert captured[0]["complaint_id"] == complaint_id
    assert captured[0]["recipients"] == [
        {"role": "staff", "name": "Staff User", "phone": "+15550002222"}
    ]
