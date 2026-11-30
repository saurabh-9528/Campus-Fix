import json
import logging
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.config import settings
from db.database import Base
from models.complaint import ComplaintStatus
from models.fcm_token import FCMToken
from models.user import RoleEnum, User
from services import fcm_service

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        admin = User(
            email="admin@test.com",
            password_hash="hashed_pw",
            full_name="Admin User",
            role=RoleEnum.admin,
            is_active=True,
            account_status="active",
        )
        staff = User(
            email="staff@test.com",
            password_hash="hashed_pw",
            full_name="Staff User",
            role=RoleEnum.staff,
            is_active=True,
            account_status="active",
        )
        student = User(
            email="student@test.com",
            password_hash="hashed_pw",
            full_name="Student User",
            role=RoleEnum.student,
            is_active=True,
            account_status="active",
        )
        inactive_user = User(
            email="inactive@test.com",
            password_hash="hashed_pw",
            full_name="Inactive User",
            role=RoleEnum.admin,
            is_active=False,
            account_status="active",
        )
        db.add_all([admin, staff, student, inactive_user])
        db.commit()
        for u in (admin, staff, student, inactive_user):
            db.refresh(u)

        t_admin = FCMToken(
            user_id=admin.id,
            fcm_token="fcm_dispatch_admin_active_1234567890",
            is_active=True,
        )
        t_admin_inactive = FCMToken(
            user_id=admin.id,
            fcm_token="fcm_dispatch_admin_inactive_1234567890",
            is_active=False,
        )
        t_staff = FCMToken(
            user_id=staff.id,
            fcm_token="fcm_dispatch_staff_active_1234567890",
            is_active=True,
        )
        t_student = FCMToken(
            user_id=student.id,
            fcm_token="fcm_dispatch_student_active_1234567890",
            is_active=True,
        )
        t_inactive_user = FCMToken(
            user_id=inactive_user.id,
            fcm_token="fcm_dispatch_inactive_user_1234567890",
            is_active=True,
        )
        db.add_all([t_admin, t_admin_inactive, t_staff, t_student, t_inactive_user])
        db.commit()
        yield db, {
            "admin": admin,
            "staff": staff,
            "student": student,
            "inactive_user": inactive_user,
            "t_admin": t_admin,
            "t_admin_inactive": t_admin_inactive,
            "t_staff": t_staff,
            "t_student": t_student,
            "t_inactive_user": t_inactive_user,
        }
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def test_fcm_disabled_makes_no_session_or_firebase_call(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", False)

    with patch.object(fcm_service, "SessionLocal") as mock_session_cls:
        with patch.object(fcm_service, "send_data_only_multicast") as mock_send:
            result = fcm_service.dispatch_push_notification(
                user_ids=[1],
                complaint_id=10,
                event_type="complaint_submitted",
            )
            mock_session_cls.assert_not_called()
            mock_send.assert_not_called()

    assert result == {"dispatched": False, "reason": "fcm_disabled", "groups": 0}


def test_empty_recipients_makes_no_session_or_firebase_call(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    with patch.object(fcm_service, "SessionLocal") as mock_session_cls:
        with patch.object(fcm_service, "send_data_only_multicast") as mock_send:
            result = fcm_service.dispatch_push_notification(
                user_ids=[],
                complaint_id=10,
                event_type="complaint_submitted",
            )
            mock_session_cls.assert_not_called()
            mock_send.assert_not_called()

    assert result == {"dispatched": False, "reason": "empty_recipients", "groups": 0}


def test_dedup_and_exclusions_and_admin_complaint_submitted(setup_db, monkeypatch):
    _, ctx = setup_db
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    calls = []

    def fake_multicast(db, *, token_records, data):
        calls.append(([r.fcm_token for r in token_records], data))
        return {"attempted": len(token_records), "sent": len(token_records), "failed": 0, "deactivated": 0}

    with patch.object(fcm_service, "SessionLocal", TestingSessionLocal):
        with patch.object(fcm_service, "send_data_only_multicast", side_effect=fake_multicast):
            result = fcm_service.dispatch_push_notification(
                user_ids=[
                    ctx["admin"].id,
                    ctx["admin"].id,  # duplicate
                    ctx["inactive_user"].id,  # inactive user
                    ctx["student"].id,  # unsupported role for complaint_submitted
                ],
                complaint_id=42,
                event_type="complaint_submitted",
            )

    assert result["dispatched"] is True
    assert result["groups"] == 1
    assert len(calls) == 1
    tokens_sent, data = calls[0]
    assert tokens_sent == [ctx["t_admin"].fcm_token]  # inactive token & inactive user excluded
    assert data == {
        "title": "New Complaint Submitted",
        "body": "Complaint #42 has been submitted.",
        "complaint_id": "42",
        "role": "admin",
        "type": "complaint_submitted",
        "url": "/admin/complaints/42",
    }
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())
    assert "notification" not in data


def test_complaint_assigned_separate_role_payloads_and_urls(setup_db, monkeypatch):
    _, ctx = setup_db
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    by_role = {}

    def fake_multicast(db, *, token_records, data):
        by_role[data["role"]] = ([r.fcm_token for r in token_records], data)
        return {"attempted": len(token_records), "sent": len(token_records), "failed": 0, "deactivated": 0}

    with patch.object(fcm_service, "SessionLocal", TestingSessionLocal):
        with patch.object(fcm_service, "send_data_only_multicast", side_effect=fake_multicast):
            result = fcm_service.dispatch_push_notification(
                user_ids=[ctx["staff"].id, ctx["student"].id],
                complaint_id=77,
                event_type="complaint_assigned",
            )

    assert result["groups"] == 2
    assert by_role["staff"][0] == [ctx["t_staff"].fcm_token]
    assert by_role["staff"][1] == {
        "title": "New Complaint Assigned",
        "body": "Complaint #77 has been assigned to you.",
        "complaint_id": "77",
        "role": "staff",
        "type": "complaint_assigned",
        "url": "/staff/complaints/77",
    }
    assert by_role["student"][0] == [ctx["t_student"].fcm_token]
    assert by_role["student"][1] == {
        "title": "Complaint Assigned",
        "body": "Your complaint #77 has been assigned to maintenance staff.",
        "complaint_id": "77",
        "role": "student",
        "type": "complaint_assigned",
        "url": "/student/complaints/77",
    }


def test_complaint_status_changed_student_and_admin_payloads(setup_db, monkeypatch):
    _, ctx = setup_db
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    by_role = {}

    def fake_multicast(db, *, token_records, data):
        by_role[data["role"]] = ([r.fcm_token for r in token_records], data)
        return {"attempted": len(token_records), "sent": len(token_records), "failed": 0, "deactivated": 0}

    with patch.object(fcm_service, "SessionLocal", TestingSessionLocal):
        with patch.object(fcm_service, "send_data_only_multicast", side_effect=fake_multicast):
            result = fcm_service.dispatch_push_notification(
                user_ids=[ctx["student"].id, ctx["admin"].id, ctx["staff"].id],
                complaint_id=88,
                event_type="complaint_status_changed",
                status=ComplaintStatus.in_progress,
            )

    # staff is excluded for complaint_status_changed
    assert result["groups"] == 2
    assert set(by_role.keys()) == {"student", "admin"}
    assert by_role["student"][1] == {
        "title": "Complaint In Progress",
        "body": "Your complaint #88 status is now In Progress.",
        "complaint_id": "88",
        "role": "student",
        "type": "complaint_status_changed",
        "url": "/student/complaints/88",
    }
    assert by_role["admin"][1] == {
        "title": "Complaint In Progress",
        "body": "Complaint #88 was marked In Progress.",
        "complaint_id": "88",
        "role": "admin",
        "type": "complaint_status_changed",
        "url": "/admin/complaints/88",
    }


def test_unsupported_event_and_status_rejected_safely(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    with patch.object(fcm_service, "SessionLocal") as mock_session_cls:
        res_ev = fcm_service.dispatch_push_notification(
            user_ids=[1],
            complaint_id=5,
            event_type="arbitrary_client_event",
        )
        res_st = fcm_service.dispatch_push_notification(
            user_ids=[1],
            complaint_id=5,
            event_type="complaint_status_changed",
            status="hacked_status",
        )
        mock_session_cls.assert_not_called()

    assert res_ev == {"dispatched": False, "reason": "unsupported_event", "groups": 0}
    assert res_st == {"dispatched": False, "reason": "unsupported_status", "groups": 0}


def test_invalid_complaint_id_rejected_safely(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    with patch.object(fcm_service, "SessionLocal") as mock_session_cls:
        for bad_id in (0, -5, True, False, "42", None):
            res = fcm_service.dispatch_push_notification(
                user_ids=[1],
                complaint_id=bad_id,
                event_type="complaint_submitted",
            )
            assert res == {"dispatched": False, "reason": "invalid_complaint_id", "groups": 0}
        mock_session_cls.assert_not_called()


def test_multi_role_partial_failure_isolates_and_continues(setup_db, monkeypatch):
    _, ctx = setup_db
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    call_order = []

    def flaky_multicast(db, *, token_records, data):
        role = data["role"]
        call_order.append(role)
        if len(call_order) == 1:
            raise RuntimeError("unexpected failure for first role group")
        return {
            "enabled": True,
            "initialized": True,
            "attempted": len(token_records),
            "sent": len(token_records),
            "failed": 0,
            "deactivated": 0,
        }

    fb_session = TestingSessionLocal()
    with patch.object(fcm_service, "SessionLocal", return_value=fb_session):
        with patch.object(fb_session, "close", wraps=fb_session.close) as mock_close:
            with patch.object(
                fcm_service, "send_data_only_multicast", side_effect=flaky_multicast
            ):
                res = fcm_service.dispatch_push_notification(
                    user_ids=[ctx["staff"].id, ctx["student"].id],
                    complaint_id=91,
                    event_type="complaint_assigned",
                )
                mock_close.assert_called_once()

    assert len(call_order) == 2
    assert res["dispatched"] is True
    assert res["groups"] == 2
    first_role, second_role = call_order[0], call_order[1]
    assert res["results"][first_role]["sent"] == 0
    assert res["results"][first_role]["failed"] == 1
    assert res["results"][second_role]["sent"] == 1
    assert res["results"][second_role]["failed"] == 0


def test_dedicated_session_opened_and_closed_on_success_and_errors(setup_db, monkeypatch):
    _, ctx = setup_db
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    # 1. Normal success closes session
    real_session = TestingSessionLocal()
    with patch.object(fcm_service, "SessionLocal", return_value=real_session):
        with patch.object(real_session, "close", wraps=real_session.close) as mock_close:
            with patch.object(
                fcm_service,
                "send_data_only_multicast",
                return_value={"attempted": 1, "sent": 1, "failed": 0, "deactivated": 0},
            ):
                res = fcm_service.dispatch_push_notification(
                    user_ids=[ctx["admin"].id],
                    complaint_id=12,
                    event_type="complaint_submitted",
                )
                assert res["dispatched"] is True
                mock_close.assert_called_once()

    # 2. DB query failure is isolated and closes session
    err_session = MagicMock()
    err_session.query.side_effect = RuntimeError("db query failed")
    with patch.object(fcm_service, "SessionLocal", return_value=err_session):
        res_db_err = fcm_service.dispatch_push_notification(
            user_ids=[ctx["admin"].id],
            complaint_id=13,
            event_type="complaint_submitted",
        )
        err_session.close.assert_called_once()
    assert res_db_err == {"dispatched": False, "reason": "dispatch_error", "groups": 0}

    # 3. Firebase delivery failure is isolated and closes session
    fb_session = TestingSessionLocal()
    with patch.object(fcm_service, "SessionLocal", return_value=fb_session):
        with patch.object(fb_session, "close", wraps=fb_session.close) as mock_fb_close:
            with patch.object(
                fcm_service,
                "send_data_only_multicast",
                side_effect=RuntimeError("firebase outage"),
            ):
                res_fb_err = fcm_service.dispatch_push_notification(
                    user_ids=[ctx["admin"].id],
                    complaint_id=14,
                    event_type="complaint_submitted",
                )
                mock_fb_close.assert_called_once()
    assert res_fb_err["dispatched"] is False
    assert res_fb_err["groups"] == 1
    assert res_fb_err["results"]["admin"]["failed"] == 1


def test_no_raw_tokens_or_credentials_in_logs_or_results(setup_db, monkeypatch, caplog):
    _, ctx = setup_db
    raw_token = ctx["t_admin"].fcm_token
    fake_secret = "FAKE_PRIVATE_KEY_NEVER_LOG"
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", fake_secret)

    with caplog.at_level(logging.DEBUG):
        with patch.object(fcm_service, "SessionLocal", TestingSessionLocal):
            with patch.object(
                fcm_service,
                "send_data_only_multicast",
                return_value={"attempted": 1, "sent": 1, "failed": 0, "deactivated": 0},
            ):
                res = fcm_service.dispatch_push_notification(
                    user_ids=[ctx["admin"].id],
                    complaint_id=15,
                    event_type="complaint_submitted",
                )

    res_str = json.dumps(res)
    assert raw_token not in res_str
    assert fake_secret not in res_str
    assert raw_token not in caplog.text
    assert fake_secret not in caplog.text
