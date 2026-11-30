import json
import logging
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from firebase_admin import exceptions as firebase_exceptions
from firebase_admin import messaging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.config import settings
from db.database import Base
from models.fcm_token import FCMToken
from models.user import RoleEnum, User
from services import fcm_service

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def reset_fcm_cache():
    fcm_service._cached_app = None
    yield
    fcm_service._cached_app = None


@pytest.fixture()
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        user = User(
            email="push_user@test.com",
            password_hash="hashed_pw",
            full_name="Push User",
            role=RoleEnum.student,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        yield db, user
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def _create_tokens(db, user_id: int, count: int, prefix: str = "tok"):
    records = []
    for i in range(count):
        rec = FCMToken(
            user_id=user_id,
            fcm_token=f"fcm_delivery_{prefix}_{i}_12345678901234567890",
            is_active=True,
        )
        db.add(rec)
        records.append(rec)
    db.commit()
    for rec in records:
        db.refresh(rec)
    return records


def test_fcm_disabled_returns_noop(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 1, "disabled")
    monkeypatch.setattr(settings, "FCM_ENABLED", False)

    with patch.object(fcm_service.messaging, "send_each_for_multicast") as mock_send:
        result = fcm_service.send_data_only_multicast(
            db, token_records=records, data={"complaint_id": 1}
        )
        mock_send.assert_not_called()

    assert result == {
        "enabled": False,
        "initialized": False,
        "attempted": 0,
        "sent": 0,
        "failed": 0,
        "deactivated": 0,
    }


def test_missing_credentials_fails_safely(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 1, "missing_creds")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", None)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", None)

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=ValueError("no app")):
        result = fcm_service.send_data_only_multicast(
            db, token_records=records, data={"complaint_id": 1}
        )

    assert result["enabled"] is True
    assert result["initialized"] is False
    assert result["sent"] == 0
    assert result["failed"] == 1


def test_malformed_json_credentials_fails_safely(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", "{not-valid-json")
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", None)

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=ValueError("no app")):
        app = fcm_service.get_firebase_app()

    assert app is None


def test_missing_credential_file_fails_safely(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", None)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", "/nonexistent/path/sa.json")

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=ValueError("no app")):
        app = fcm_service.get_firebase_app()

    assert app is None


def test_ambiguous_both_credentials_rejected_safely(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", '{"type":"service_account"}')
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", "/some/path.json")

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=ValueError("no app")):
        app = fcm_service.get_firebase_app()

    assert app is None


def test_firebase_initialization_succeeds(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    fake_sa = json.dumps(
        {
            "type": "service_account",
            "project_id": "campus-fix-test",
            "private_key": "FAKE_KEY_FOR_UNIT_TEST",
            "client_email": "test@campus-fix-test.iam.gserviceaccount.com",
        }
    )
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", fake_sa)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", None)

    fake_cert = MagicMock()
    fake_app = MagicMock()

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=ValueError("no app")):
        with patch.object(fcm_service.credentials, "Certificate", return_value=fake_cert) as mock_cert:
            with patch.object(
                fcm_service.firebase_admin, "initialize_app", return_value=fake_app
            ) as mock_init:
                app1 = fcm_service.get_firebase_app()
                app2 = fcm_service.get_firebase_app()

    assert app1 is fake_app
    assert app2 is fake_app
    mock_cert.assert_called_once()
    mock_init.assert_called_once_with(fake_cert)


def test_concurrent_initialization_creates_single_app(monkeypatch):
    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    fake_sa = json.dumps({"type": "service_account", "project_id": "test"})
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", fake_sa)
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", None)

    fake_app = MagicMock()
    init_calls = {"count": 0}

    def fake_get_app():
        if init_calls["count"] == 0:
            raise ValueError("not initialized")
        return fake_app

    def fake_init_app(_cred):
        init_calls["count"] += 1
        return fake_app

    with patch.object(fcm_service.firebase_admin, "get_app", side_effect=fake_get_app):
        with patch.object(fcm_service.credentials, "Certificate", return_value=MagicMock()):
            with patch.object(
                fcm_service.firebase_admin, "initialize_app", side_effect=fake_init_app
            ):
                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(lambda _: fcm_service.get_firebase_app(), range(8)))

    assert all(r is fake_app for r in results)
    assert init_calls["count"] == 1


def test_empty_token_list_makes_no_firebase_call(db_session, monkeypatch):
    db, _ = db_session
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    with patch.object(fcm_service, "get_firebase_app") as mock_app:
        with patch.object(fcm_service.messaging, "send_each_for_multicast") as mock_send:
            result = fcm_service.send_data_only_multicast(
                db, token_records=[], data={"complaint_id": 1}
            )
            mock_app.assert_not_called()
            mock_send.assert_not_called()

    assert result["attempted"] == 0
    assert result["sent"] == 0


def test_single_and_multiple_token_delivery_and_data_only_payload(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 3, "multi")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    captured_messages = []

    def fake_send(message, app=None):
        captured_messages.append(message)
        return SimpleNamespace(
            responses=[SimpleNamespace(success=True, exception=None) for _ in message.tokens]
        )

    with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
        with patch.object(
            fcm_service.messaging, "send_each_for_multicast", side_effect=fake_send
        ):
            res_single = fcm_service.send_data_only_multicast(
                db,
                token_records=[records[0]],
                data={"complaint_id": 42, "role": "student", "extra": None},
            )
            res_multi = fcm_service.send_data_only_multicast(
                db,
                token_records=records,
                data={"complaint_id": 43, "role": "student"},
            )

    assert res_single == {
        "enabled": True,
        "initialized": True,
        "attempted": 1,
        "sent": 1,
        "failed": 0,
        "deactivated": 0,
    }
    assert res_multi == {
        "enabled": True,
        "initialized": True,
        "attempted": 3,
        "sent": 3,
        "failed": 0,
        "deactivated": 0,
    }

    # Verify data-only payload and all values are strings
    msg = captured_messages[0]
    assert msg.notification is None
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in msg.data.items())
    assert msg.data == {"complaint_id": "42", "role": "student", "extra": ""}


def test_more_than_500_tokens_splits_into_batches(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 505, "batch")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    batch_sizes = []

    def fake_send(message, app=None):
        batch_sizes.append(len(message.tokens))
        return SimpleNamespace(
            responses=[SimpleNamespace(success=True, exception=None) for _ in message.tokens]
        )

    with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
        with patch.object(
            fcm_service.messaging, "send_each_for_multicast", side_effect=fake_send
        ):
            result = fcm_service.send_data_only_multicast(
                db, token_records=records, data={"complaint_id": 99}
            )

    assert batch_sizes == [500, 5]
    assert result["attempted"] == 505
    assert result["sent"] == 505
    assert result["failed"] == 0


def test_error_classification_and_partial_failures(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 4, "errors")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    responses = [
        SimpleNamespace(success=True, exception=None),
        SimpleNamespace(success=False, exception=messaging.UnregisteredError("unregistered")),
        SimpleNamespace(
            success=False, exception=messaging.SenderIdMismatchError("sender mismatch")
        ),
        SimpleNamespace(
            success=False, exception=firebase_exceptions.InvalidArgumentError("bad payload")
        ),
    ]

    with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
        with patch.object(
            fcm_service.messaging,
            "send_each_for_multicast",
            return_value=SimpleNamespace(responses=responses),
        ):
            result = fcm_service.send_data_only_multicast(
                db, token_records=records, data={"complaint_id": 7}
            )

    assert result == {
        "enabled": True,
        "initialized": True,
        "attempted": 4,
        "sent": 1,
        "failed": 3,
        "deactivated": 1,
    }

    for rec in records:
        db.refresh(rec)

    assert records[0].is_active is True
    assert records[1].is_active is False  # UnregisteredError deactivated
    assert records[2].is_active is True   # SenderIdMismatchError NOT deactivated
    assert records[3].is_active is True   # InvalidArgumentError NOT deactivated


def test_firebase_network_outage_is_isolated(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 2, "outage")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
        with patch.object(
            fcm_service.messaging,
            "send_each_for_multicast",
            side_effect=RuntimeError("network timeout"),
        ):
            result = fcm_service.send_data_only_multicast(
                db, token_records=records, data={"complaint_id": 10}
            )

    assert result == {
        "enabled": True,
        "initialized": True,
        "attempted": 2,
        "sent": 0,
        "failed": 2,
        "deactivated": 0,
    }


def test_db_cleanup_failure_does_not_crash_delivery(db_session, monkeypatch):
    db, user = db_session
    records = _create_tokens(db, user.id, 3, "cleanup_err")
    monkeypatch.setattr(settings, "FCM_ENABLED", True)

    responses = [
        SimpleNamespace(success=False, exception=messaging.UnregisteredError("unreg1")),
        SimpleNamespace(success=True, exception=None),
        SimpleNamespace(success=False, exception=messaging.UnregisteredError("unreg2")),
    ]

    with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
        with patch.object(
            fcm_service.messaging,
            "send_each_for_multicast",
            return_value=SimpleNamespace(responses=responses),
        ):
            with patch.object(db, "commit", side_effect=RuntimeError("db error")):
                with patch.object(db, "rollback", wraps=db.rollback) as mock_rollback:
                    result = fcm_service.send_data_only_multicast(
                        db, token_records=records, data={"complaint_id": 11}
                    )
                    assert mock_rollback.call_count == 2

    assert result["attempted"] == 3
    assert result["sent"] == 1
    assert result["failed"] == 2
    assert result["deactivated"] == 0


def test_no_raw_token_or_credentials_in_logs_or_results(db_session, monkeypatch, caplog):
    db, user = db_session
    records = _create_tokens(db, user.id, 2, "secret_check")
    raw_token_0 = records[0].fcm_token
    raw_token_1 = records[1].fcm_token
    fake_private_key = "SUPER_SECRET_PRIVATE_KEY_DO_NOT_LOG"

    monkeypatch.setattr(settings, "FCM_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "FIREBASE_CREDENTIALS_JSON",
        json.dumps({"type": "service_account", "private_key": fake_private_key}),
    )
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", None)

    responses = [
        SimpleNamespace(success=False, exception=messaging.UnregisteredError("unreg")),
        SimpleNamespace(success=False, exception=messaging.SenderIdMismatchError("mismatch")),
    ]

    with caplog.at_level(logging.DEBUG):
        with patch.object(fcm_service, "get_firebase_app", return_value=MagicMock()):
            with patch.object(
                fcm_service.messaging,
                "send_each_for_multicast",
                return_value=SimpleNamespace(responses=responses),
            ):
                result = fcm_service.send_data_only_multicast(
                    db, token_records=records, data={"complaint_id": 12}
                )

    result_str = json.dumps(result)
    assert raw_token_0 not in result_str
    assert raw_token_1 not in result_str
    assert fake_private_key not in result_str
    assert raw_token_0 not in caplog.text
    assert raw_token_1 not in caplog.text
    assert fake_private_key not in caplog.text
