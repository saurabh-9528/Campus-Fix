from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.database import Base
from models.fcm_token import FCMToken
from models.user import RoleEnum, User
from schemas.fcm_token import (
    FCMTokenRegisterRequest,
    FCMTokenStatusResponse,
    FCMTokenUnregisterRequest,
)
from services.fcm_token_service import (
    MAX_ACTIVE_TOKENS_PER_USER,
    register_fcm_token,
    unregister_fcm_token,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        user_a = User(
            email="user_a@test.com",
            password_hash="hashed_pw",
            full_name="User A",
            role=RoleEnum.student,
        )
        user_b = User(
            email="user_b@test.com",
            password_hash="hashed_pw",
            full_name="User B",
            role=RoleEnum.staff,
        )
        db.add_all([user_a, user_b])
        db.commit()
        db.refresh(user_a)
        db.refresh(user_b)
        yield db, user_a, user_b
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def _make_token(suffix: str) -> str:
    return f"fcm_test_token_value_{suffix}_1234567890"


def test_schema_validation_valid_and_invalid():
    valid = FCMTokenRegisterRequest(
        token=f"  {_make_token('valid')}  ",
        device_info="  Chrome on Windows  ",
    )
    assert valid.token == _make_token("valid")
    assert valid.device_info == "Chrome on Windows"

    blank_device = FCMTokenRegisterRequest(token=_make_token("blank"), device_info="   ")
    assert blank_device.device_info is None

    # Exact token length boundaries: 19 rejected, 20 accepted, 512 accepted
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token="t" * 19)
    assert FCMTokenRegisterRequest(token="t" * 20).token == "t" * 20
    assert FCMTokenRegisterRequest(token="t" * 512).token == "t" * 512

    # Too long (>512)
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token="a" * 513)

    # Empty / whitespace
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token="   ")

    # Internal whitespace
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token="abc def ghij klmn opqrs")

    # Control characters in token
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token="abcdefghijklmnopqr\nstu")

    # Device info boundaries: 255 accepted, 256 rejected, control chars rejected
    assert FCMTokenRegisterRequest(token=_make_token("dev255"), device_info="x" * 255).device_info == "x" * 255
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token=_make_token("dev"), device_info="x" * 256)
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token=_make_token("devctrl"), device_info="Chrome\nWindows")
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token=_make_token("devdel"), device_info="Chrome\x7fWindows")

    # Extra forbidden fields (e.g. user_id)
    with pytest.raises(ValidationError):
        FCMTokenRegisterRequest(token=_make_token("extra"), user_id=999)

    with pytest.raises(ValidationError):
        FCMTokenUnregisterRequest(token=_make_token("unreg"), user_id=999)

    resp = FCMTokenStatusResponse(success=True, is_active=True, message="Registered")
    assert resp.success is True


def test_duplicate_registration_is_idempotent(db_session):
    db, user_a, _ = db_session
    tok = _make_token("dup")

    r1 = register_fcm_token(db, user_id=user_a.id, token=tok, device_info="Chrome")
    r2 = register_fcm_token(db, user_id=user_a.id, token=tok, device_info="Firefox")

    rows = db.query(FCMToken).filter(FCMToken.fcm_token == tok).all()
    assert len(rows) == 1
    assert r1.id == r2.id
    assert rows[0].device_info == "Firefox"
    assert rows[0].is_active is True


def test_inactive_token_reactivation(db_session):
    db, user_a, _ = db_session
    tok = _make_token("reactivate")

    register_fcm_token(db, user_id=user_a.id, token=tok)
    assert unregister_fcm_token(db, user_id=user_a.id, token=tok) is True

    row = db.query(FCMToken).filter(FCMToken.fcm_token == tok).one()
    assert row.is_active is False

    reactivated = register_fcm_token(db, user_id=user_a.id, token=tok)
    assert reactivated.id == row.id
    assert reactivated.is_active is True


def test_same_user_refresh_preserves_device_info_when_none(db_session):
    db, user_a, _ = db_session
    tok = _make_token("preserve_dev")

    register_fcm_token(db, user_id=user_a.id, token=tok, device_info="Chrome on macOS")
    refreshed = register_fcm_token(db, user_id=user_a.id, token=tok, device_info=None)

    assert refreshed.device_info == "Chrome on macOS"


def test_account_switching_reassigns_token(db_session):
    db, user_a, user_b = db_session
    tok = _make_token("switch")

    register_fcm_token(db, user_id=user_a.id, token=tok, device_info="User A Laptop")
    reassigned = register_fcm_token(db, user_id=user_b.id, token=tok, device_info=None)

    rows = db.query(FCMToken).filter(FCMToken.fcm_token == tok).all()
    assert len(rows) == 1
    assert reassigned.user_id == user_b.id
    assert reassigned.is_active is True
    assert reassigned.device_info is None

    user_a_active = (
        db.query(FCMToken)
        .filter(FCMToken.user_id == user_a.id, FCMToken.is_active == True)
        .all()
    )
    assert user_a_active == []


def test_unregister_ownership_and_idempotency(db_session):
    db, user_a, user_b = db_session
    tok = _make_token("own")

    register_fcm_token(db, user_id=user_a.id, token=tok)

    # User B cannot unregister User A's token
    assert unregister_fcm_token(db, user_id=user_b.id, token=tok) is False
    row = db.query(FCMToken).filter(FCMToken.fcm_token == tok).one()
    assert row.is_active is True
    assert row.user_id == user_a.id

    # User A unregisters
    assert unregister_fcm_token(db, user_id=user_a.id, token=tok) is True
    db.refresh(row)
    assert row.is_active is False

    # Repeated unregister is idempotent
    assert unregister_fcm_token(db, user_id=user_a.id, token=tok) is False

    # Nonexistent token is safe and returns False
    assert unregister_fcm_token(db, user_id=user_a.id, token=_make_token("missing")) is False


def test_max_10_active_tokens_deactivates_oldest(db_session):
    db, user_a, _ = db_session
    base_time = datetime.now(timezone.utc) - timedelta(minutes=20)

    tokens = []
    for i in range(12):
        tok = _make_token(f"cap_{i}")
        tokens.append(tok)
        rec = register_fcm_token(db, user_id=user_a.id, token=tok)
        rec.last_seen_at = base_time + timedelta(minutes=i)
        db.commit()

    # Re-register newest token so cap enforcement runs against deterministic timestamps
    register_fcm_token(db, user_id=user_a.id, token=tokens[-1])

    all_rows = db.query(FCMToken).filter(FCMToken.user_id == user_a.id).all()
    assert len(all_rows) == 12

    active_tokens = {
        r.fcm_token
        for r in all_rows
        if r.is_active
    }
    inactive_tokens = {
        r.fcm_token
        for r in all_rows
        if not r.is_active
    }
    assert len(active_tokens) == MAX_ACTIVE_TOKENS_PER_USER
    assert inactive_tokens == {tokens[0], tokens[1]}
    assert active_tokens == set(tokens[2:])


def test_max_10_equal_timestamps_tie_breaks_by_id_desc(db_session):
    db, user_a, _ = db_session
    shared_time = datetime.now(timezone.utc)

    tokens = []
    for i in range(11):
        tok = _make_token(f"tie_{i}")
        tokens.append(tok)
        rec = register_fcm_token(db, user_id=user_a.id, token=tok)
        rec.last_seen_at = shared_time
        db.commit()

    # Force all 11 rows to identical last_seen_at and trigger cap enforcement
    db.query(FCMToken).filter(FCMToken.user_id == user_a.id).update(
        {FCMToken.last_seen_at: shared_time}
    )
    db.commit()

    # Re-registering the 11th token updates its last_seen_at, so instead insert 11th with same timestamp
    # by testing tie-breaking on the 10th vs 1st: set all 11 back to shared_time and check id.desc()
    rows = (
        db.query(FCMToken)
        .filter(FCMToken.user_id == user_a.id)
        .order_by(FCMToken.id.asc())
        .all()
    )
    assert len(rows) == 11
    # Deactivate row[0] only when cap runs: verify oldest ID (rows[0]) was deactivated during the 11th insert
    assert rows[0].is_active is False
    assert all(r.is_active is True for r in rows[1:])


def test_integrity_error_rollback_and_retry(db_session):
    db, user_a, _ = db_session
    tok = _make_token("race")

    original_commit = db.commit
    call_count = {"n": 0}

    def flaky_commit():
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))
        return original_commit()

    with patch.object(db, "commit", side_effect=flaky_commit):
        with patch.object(db, "rollback", wraps=db.rollback) as mock_rollback:
            record = register_fcm_token(db, user_id=user_a.id, token=tok)
            assert mock_rollback.call_count == 1
            assert record.fcm_token == tok
            assert record.is_active is True

    # Session remains usable after recovery
    assert db.query(FCMToken).filter(FCMToken.fcm_token == tok).count() == 1


def test_integrity_error_exhausted_retries_rolls_back(db_session):
    db, user_a, _ = db_session
    tok = _make_token("exhaust")

    with patch.object(
        db,
        "commit",
        side_effect=IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed")),
    ):
        with patch.object(db, "rollback", wraps=db.rollback) as mock_rollback:
            with pytest.raises(IntegrityError):
                register_fcm_token(db, user_id=user_a.id, token=tok)
            assert mock_rollback.call_count == 3

    # Session remains rolled back and usable
    assert db.query(FCMToken).filter(FCMToken.fcm_token == tok).count() == 0
