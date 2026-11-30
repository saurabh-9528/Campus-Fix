from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.fcm_token import FCMToken
from models.user import User

MAX_ACTIVE_TOKENS_PER_USER = 10
MAX_UPSERT_RETRIES = 3


def register_fcm_token(
    db: Session,
    *,
    user_id: int,
    token: str,
    device_info: Optional[str] = None,
) -> FCMToken:
    """
    Register or refresh an FCM device token for a user.
    Reassigns ownership if the token previously belonged to another user,
    reactivates inactive tokens, and enforces MAX_ACTIVE_TOKENS_PER_USER.
    """
    for attempt in range(MAX_UPSERT_RETRIES):
        now = datetime.now(timezone.utc)
        try:
            # Serialize per-user token-limit enforcement on PostgreSQL via row lock on User
            db.query(User).filter(User.id == user_id).with_for_update().first()

            existing = db.query(FCMToken).filter(FCMToken.fcm_token == token).first()

            if existing is not None:
                is_account_switch = existing.user_id != user_id
                existing.user_id = user_id
                existing.is_active = True
                existing.last_seen_at = now
                if is_account_switch or device_info is not None:
                    existing.device_info = device_info
                record = existing
            else:
                record = FCMToken(
                    user_id=user_id,
                    fcm_token=token,
                    device_info=device_info,
                    is_active=True,
                    last_seen_at=now,
                )
                db.add(record)

            db.flush()

            active_tokens = (
                db.query(FCMToken)
                .filter(
                    FCMToken.user_id == user_id,
                    FCMToken.is_active == True,
                )
                .order_by(FCMToken.last_seen_at.desc().nullslast(), FCMToken.id.desc())
                .all()
            )
            for stale in active_tokens[MAX_ACTIVE_TOKENS_PER_USER:]:
                stale.is_active = False

            db.commit()
            db.refresh(record)
            return record
        except IntegrityError:
            db.rollback()
            if attempt == MAX_UPSERT_RETRIES - 1:
                raise


def unregister_fcm_token(
    db: Session,
    *,
    user_id: int,
    token: str,
) -> bool:
    """
    Deactivate an FCM token only if it belongs to user_id.
    Idempotent: returns True if an active token was deactivated, False otherwise.
    """
    record = (
        db.query(FCMToken)
        .filter(
            FCMToken.fcm_token == token,
            FCMToken.user_id == user_id,
        )
        .first()
    )
    if record is None or not record.is_active:
        return False

    record.is_active = False
    db.commit()
    return True
