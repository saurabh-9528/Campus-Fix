from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.deps import require_admin, require_staff, require_student
from db.database import Base, get_db
from main import app
from models.complaint import Complaint, ComplaintCategory, ComplaintPriority, ComplaintStatus
from models.notification import Notification
from models.user import RoleEnum, User

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def setup_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        student = User(
            email="student@test.com",
            password_hash="hashed_pw",
            full_name="Student",
            role=RoleEnum.student,
            is_active=True,
            account_status="active",
        )
        admin = User(
            email="admin@test.com",
            password_hash="hashed_pw",
            full_name="Admin",
            role=RoleEnum.admin,
            is_active=True,
            account_status="active",
        )
        inactive_admin = User(
            email="inactive_admin@test.com",
            password_hash="hashed_pw",
            full_name="Inactive Admin",
            role=RoleEnum.admin,
            is_active=False,
            account_status="active",
        )
        staff = User(
            email="staff@test.com",
            password_hash="hashed_pw",
            full_name="Staff",
            role=RoleEnum.staff,
            is_active=True,
            account_status="active",
            whatsapp_number="+15550001111",
        )
        db.add_all([student, admin, inactive_admin, staff])
        db.commit()
        for u in (student, admin, inactive_admin, staff):
            db.refresh(u)

        app.dependency_overrides[require_student] = lambda: student
        app.dependency_overrides[require_admin] = lambda: admin
        app.dependency_overrides[require_staff] = lambda: staff
        yield db, {"student": student, "admin": admin, "inactive_admin": inactive_admin, "staff": staff}
    finally:
        db.close()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)


def _assert_primitive_kwargs(kwargs):
    assert isinstance(kwargs["user_ids"], list)
    assert all(isinstance(uid, int) and not isinstance(uid, bool) for uid in kwargs["user_ids"])
    assert isinstance(kwargs["complaint_id"], int) and not isinstance(kwargs["complaint_id"], bool)
    assert isinstance(kwargs["event_type"], str)
    if "status" in kwargs and kwargs["status"] is not None:
        assert isinstance(kwargs["status"], str)


def test_create_complaint_schedules_fcm_to_active_admins_only(setup_db):
    db, ctx = setup_db

    with patch("api.routers.complaints.dispatch_push_notification") as mock_push:
        with patch("api.routers.complaints.notify_complaint_recipients_whatsapp") as mock_wa:
            resp = client.post(
                "/api/v1/complaints/student/",
                json={
                    "title": "Broken fan",
                    "description": "Sensitive description",
                    "category": "electrical",
                    "location": "Room 101",
                    "priority": "high",
                },
            )

    assert resp.status_code == 201
    cid = resp.json()["id"]
    mock_push.assert_called_once()
    kwargs = mock_push.call_args.kwargs
    _assert_primitive_kwargs(kwargs)
    assert kwargs == {
        "user_ids": [ctx["admin"].id],
        "complaint_id": cid,
        "event_type": "complaint_submitted",
    }
    # In-app notifications still created for both admin and student
    assert db.query(Notification).filter(Notification.complaint_id == cid).count() == 2
    # WhatsApp task still unaffected
    assert mock_wa.call_count == 0  # no admin whatsapp_number in fixture


def test_feedback_closure_does_not_schedule_self_push(setup_db):
    db, ctx = setup_db
    c = Complaint(
        student_id=ctx["student"].id,
        title="Resolved AC",
        description="Desc",
        category=ComplaintCategory.electrical,
        location="Lab 1",
        priority=ComplaintPriority.medium,
        status=ComplaintStatus.resolved,
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    with patch("api.routers.complaints.dispatch_push_notification") as mock_push:
        resp = client.post(
            f"/api/v1/complaints/student/{c.id}/feedback",
            json={"rating": 5, "comment": "Fixed well"},
        )

    assert resp.status_code == 201
    mock_push.assert_not_called()
    # In-app closure notification still created
    assert (
        db.query(Notification)
        .filter(Notification.complaint_id == c.id, Notification.user_id == ctx["student"].id)
        .count()
        == 1
    )


def test_admin_assign_and_bulk_assign_schedule_fcm_and_preserve_whatsapp(setup_db):
    db, ctx = setup_db
    c1 = Complaint(
        student_id=ctx["student"].id,
        title="C1",
        description="D1",
        category=ComplaintCategory.electrical,
        location="L1",
        priority=ComplaintPriority.low,
        status=ComplaintStatus.submitted,
    )
    c2 = Complaint(
        student_id=ctx["student"].id,
        title="C2",
        description="D2",
        category=ComplaintCategory.water,
        location="L2",
        priority=ComplaintPriority.high,
        status=ComplaintStatus.submitted,
    )
    db.add_all([c1, c2])
    db.commit()
    db.refresh(c1)
    db.refresh(c2)

    # Single assign
    with patch("api.routers.admin.dispatch_push_notification") as mock_push:
        with patch("api.routers.admin.notify_complaint_recipients_whatsapp") as mock_wa:
            resp = client.patch(
                f"/api/v1/admin/complaints/{c1.id}/assign",
                json={"staff_id": ctx["staff"].id},
            )
    assert resp.status_code == 200
    mock_push.assert_called_once()
    kwargs = mock_push.call_args.kwargs
    _assert_primitive_kwargs(kwargs)
    assert kwargs == {
        "user_ids": [ctx["staff"].id, ctx["student"].id],
        "complaint_id": c1.id,
        "event_type": "complaint_assigned",
    }
    mock_wa.assert_called_once()

    # Bulk assign (c1 already assigned to same staff -> skipped; c2 updated -> 1 task)
    with patch("api.routers.admin.dispatch_push_notification") as mock_push:
        with patch("api.routers.admin.notify_complaint_recipients_whatsapp") as mock_wa:
            bulk_resp = client.patch(
                "/api/v1/admin/complaints/bulk/assign",
                json={"complaint_ids": [c1.id, c2.id, c2.id], "staff_id": ctx["staff"].id},
            )
    assert bulk_resp.status_code == 200
    assert bulk_resp.json()["updated_count"] == 1
    mock_push.assert_called_once()
    assert mock_push.call_args.kwargs["complaint_id"] == c2.id
    mock_wa.assert_called_once()


def test_admin_status_and_bulk_status_schedule_fcm(setup_db):
    db, ctx = setup_db
    c1 = Complaint(
        student_id=ctx["student"].id,
        title="C1",
        description="D1",
        category=ComplaintCategory.cleaning,
        location="L1",
        priority=ComplaintPriority.low,
        status=ComplaintStatus.assigned,
    )
    c2 = Complaint(
        student_id=ctx["student"].id,
        title="C2",
        description="D2",
        category=ComplaintCategory.cleaning,
        location="L2",
        priority=ComplaintPriority.low,
        status=ComplaintStatus.assigned,
    )
    db.add_all([c1, c2])
    db.commit()
    db.refresh(c1)
    db.refresh(c2)

    with patch("api.routers.admin.dispatch_push_notification") as mock_push:
        resp = client.patch(
            f"/api/v1/admin/complaints/{c1.id}/status",
            json={"status": "in_progress"},
        )
    assert resp.status_code == 200
    mock_push.assert_called_once()
    kwargs = mock_push.call_args.kwargs
    _assert_primitive_kwargs(kwargs)
    assert kwargs == {
        "user_ids": [ctx["student"].id],
        "complaint_id": c1.id,
        "event_type": "complaint_status_changed",
        "status": "in_progress",
    }

    # Bulk status (c1 already in_progress -> skipped; c2 updated -> 1 task)
    with patch("api.routers.admin.dispatch_push_notification") as mock_push:
        bulk_resp = client.patch(
            "/api/v1/admin/complaints/bulk/status",
            json={"complaint_ids": [c1.id, c2.id], "status": "in_progress"},
        )
    assert bulk_resp.status_code == 200
    assert bulk_resp.json()["updated_count"] == 1
    mock_push.assert_called_once()
    assert mock_push.call_args.kwargs["complaint_id"] == c2.id


def test_staff_status_updates_schedule_student_and_admins(setup_db):
    db, ctx = setup_db
    c = Complaint(
        student_id=ctx["student"].id,
        assigned_staff_id=ctx["staff"].id,
        title="Broken projector",
        description="Desc",
        category=ComplaintCategory.classroom_equipment,
        location="Hall A",
        priority=ComplaintPriority.high,
        status=ComplaintStatus.assigned,
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    # in_progress -> student only
    with patch("api.routers.staff.dispatch_push_notification") as mock_push:
        r1 = client.patch(
            f"/api/v1/staff/complaints/{c.id}/status",
            json={"status": "in_progress"},
        )
    assert r1.status_code == 200
    mock_push.assert_called_once()
    assert mock_push.call_args.kwargs == {
        "user_ids": [ctx["student"].id],
        "complaint_id": c.id,
        "event_type": "complaint_status_changed",
        "status": "in_progress",
    }

    # resolved -> student + active admin
    with patch("api.routers.staff.dispatch_push_notification") as mock_push:
        r2 = client.patch(
            f"/api/v1/staff/complaints/{c.id}/status",
            json={"status": "resolved", "resolution_note": "Private fix note"},
        )
    assert r2.status_code == 200
    mock_push.assert_called_once()
    kwargs2 = mock_push.call_args.kwargs
    _assert_primitive_kwargs(kwargs2)
    assert kwargs2 == {
        "user_ids": [ctx["student"].id, ctx["admin"].id],
        "complaint_id": c.id,
        "event_type": "complaint_status_changed",
        "status": "resolved",
    }


def test_no_task_scheduled_on_failure_and_push_exception_does_not_fail_http(setup_db):
    db, ctx = setup_db
    c = Complaint(
        student_id=ctx["student"].id,
        assigned_staff_id=ctx["staff"].id,
        title="Leak",
        description="Desc",
        category=ComplaintCategory.water,
        location="Block B",
        priority=ComplaintPriority.medium,
        status=ComplaintStatus.assigned,
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    # Validation error (invalid transition: assigned -> resolved directly)
    with patch("api.routers.staff.dispatch_push_notification") as mock_push:
        bad_resp = client.patch(
            f"/api/v1/staff/complaints/{c.id}/status",
            json={"status": "resolved", "resolution_note": "Note"},
        )
    assert bad_resp.status_code == 400
    mock_push.assert_not_called()

    # Unauthenticated request
    app.dependency_overrides.pop(require_student, None)
    with patch("api.routers.complaints.dispatch_push_notification") as mock_push:
        unauth_resp = client.post(
            "/api/v1/complaints/student/",
            json={
                "title": "X",
                "description": "Y",
                "category": "other",
                "location": "Z",
                "priority": "low",
            },
        )
    assert unauth_resp.status_code == 401
    mock_push.assert_not_called()

    # Push dispatch raising exception still returns 200 OK HTTP response
    with patch(
        "api.routers.staff.dispatch_push_notification",
        side_effect=RuntimeError("boom"),
    ):
        ok_resp = client.patch(
            f"/api/v1/staff/complaints/{c.id}/status",
            json={"status": "in_progress"},
        )
    assert ok_resp.status_code == 200
