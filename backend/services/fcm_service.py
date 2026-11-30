import json
import logging
import os
import threading
from typing import Any, Optional, Sequence, Union

import firebase_admin
from firebase_admin import credentials, exceptions, messaging
from sqlalchemy.orm import Session

from core.config import settings
from db.database import SessionLocal
from models.complaint import ComplaintStatus
from models.fcm_token import FCMToken
from models.user import User

logger = logging.getLogger(__name__)

MAX_MULTICAST_TOKENS = 500
_init_lock = threading.Lock()
_cached_app: Optional[firebase_admin.App] = None


def _load_firebase_credentials() -> Optional[credentials.Base]:
    raw_json = (settings.FIREBASE_CREDENTIALS_JSON or "").strip()
    cred_path = (settings.FIREBASE_CREDENTIALS_PATH or "").strip()

    if raw_json and cred_path:
        logger.error(
            "Ambiguous Firebase configuration: both FIREBASE_CREDENTIALS_JSON and "
            "FIREBASE_CREDENTIALS_PATH are set. Provide only one."
        )
        return None

    if raw_json:
        try:
            parsed = json.loads(raw_json)
        except (json.JSONDecodeError, TypeError, ValueError):
            logger.error("Malformed FIREBASE_CREDENTIALS_JSON; unable to parse JSON.")
            return None

        if not isinstance(parsed, dict) or parsed.get("type") != "service_account":
            logger.error("Invalid FIREBASE_CREDENTIALS_JSON structure.")
            return None

        try:
            return credentials.Certificate(parsed)
        except Exception as exc:
            logger.error("Failed to load Firebase certificate from JSON: %s", type(exc).__name__)
            return None

    if cred_path:
        if not os.path.isfile(cred_path):
            logger.error("FIREBASE_CREDENTIALS_PATH does not point to an existing file.")
            return None

        try:
            return credentials.Certificate(cred_path)
        except Exception as exc:
            logger.error("Failed to load Firebase certificate from path: %s", type(exc).__name__)
            return None

    logger.warning("FCM_ENABLED is true but no Firebase credentials are configured.")
    return None


def get_firebase_app() -> Optional[firebase_admin.App]:
    """
    Lazily initialize and return the default Firebase Admin app in a thread-safe manner.
    Returns None when FCM is disabled, unconfigured, or initialization fails.
    """
    global _cached_app

    if not settings.FCM_ENABLED:
        return None

    if _cached_app is not None:
        return _cached_app

    with _init_lock:
        if _cached_app is not None:
            return _cached_app

        try:
            existing_app = firebase_admin.get_app()
            _cached_app = existing_app
            return _cached_app
        except ValueError:
            pass

        cred = _load_firebase_credentials()
        if cred is None:
            return None

        try:
            _cached_app = firebase_admin.initialize_app(cred)
            return _cached_app
        except ValueError:
            # Another caller may have initialized the default app concurrently
            try:
                _cached_app = firebase_admin.get_app()
                return _cached_app
            except Exception as exc:
                logger.error("Failed to retrieve Firebase app: %s", type(exc).__name__)
                return None
        except Exception as exc:
            logger.error("Failed to initialize Firebase Admin SDK: %s", type(exc).__name__)
            return None


def _deactivate_token_record(db: Optional[Session], record: FCMToken) -> bool:
    if db is None:
        return False
    try:
        if not record.is_active:
            return False
        record.is_active = False
        db.commit()
        return True
    except Exception as exc:
        db.rollback()
        logger.warning(
            "Failed to deactivate unregistered FCM token id=%s user_id=%s: %s",
            getattr(record, "id", None),
            getattr(record, "user_id", None),
            type(exc).__name__,
        )
        return False


def send_data_only_multicast(
    db: Optional[Session],
    *,
    token_records: Sequence[FCMToken],
    data: dict[str, Any],
) -> dict[str, Any]:
    """
    Send a data-only FCM HTTP v1 multicast message to the given token records.
    Note: FastAPI BackgroundTasks integration will be implemented separately in Phase 3.2
    using a dedicated SessionLocal() per background task.
    """
    valid_records = [
        record
        for record in token_records
        if getattr(record, "fcm_token", None) and getattr(record, "is_active", True)
    ]

    if not settings.FCM_ENABLED:
        return {
            "enabled": False,
            "initialized": False,
            "attempted": 0,
            "sent": 0,
            "failed": 0,
            "deactivated": 0,
        }

    if not valid_records:
        return {
            "enabled": True,
            "initialized": False,
            "attempted": 0,
            "sent": 0,
            "failed": 0,
            "deactivated": 0,
        }

    app = get_firebase_app()
    if app is None:
        return {
            "enabled": True,
            "initialized": False,
            "attempted": len(valid_records),
            "sent": 0,
            "failed": len(valid_records),
            "deactivated": 0,
        }

    string_data = {
        str(key): "" if value is None else str(value)
        for key, value in data.items()
    }

    sent = 0
    failed = 0
    deactivated = 0

    for start in range(0, len(valid_records), MAX_MULTICAST_TOKENS):
        chunk = valid_records[start : start + MAX_MULTICAST_TOKENS]
        message = messaging.MulticastMessage(
            tokens=[record.fcm_token for record in chunk],
            data=string_data,
        )

        try:
            batch_response = messaging.send_each_for_multicast(message, app=app)
        except Exception as exc:
            logger.warning(
                "FCM multicast batch send failed for batch_size=%s: %s",
                len(chunk),
                type(exc).__name__,
            )
            failed += len(chunk)
            continue

        for record, send_resp in zip(chunk, batch_response.responses):
            if send_resp.success:
                sent += 1
                continue

            failed += 1
            err = send_resp.exception
            if isinstance(err, messaging.UnregisteredError):
                if _deactivate_token_record(db, record):
                    deactivated += 1
            elif isinstance(err, messaging.SenderIdMismatchError):
                logger.warning(
                    "FCM token sender mismatch token_id=%s user_id=%s",
                    getattr(record, "id", None),
                    getattr(record, "user_id", None),
                )
            elif isinstance(err, exceptions.InvalidArgumentError):
                logger.warning(
                    "FCM invalid argument token_id=%s user_id=%s",
                    getattr(record, "id", None),
                    getattr(record, "user_id", None),
                )
            else:
                logger.warning(
                    "FCM send failed token_id=%s user_id=%s error=%s",
                    getattr(record, "id", None),
                    getattr(record, "user_id", None),
                    type(err).__name__ if err is not None else "UnknownError",
                )

    return {
        "enabled": True,
        "initialized": True,
        "attempted": len(valid_records),
        "sent": sent,
        "failed": failed,
        "deactivated": deactivated,
    }


ALLOWED_PUSH_EVENTS = frozenset(
    {"complaint_submitted", "complaint_assigned", "complaint_status_changed"}
)

STATUS_LABELS = {
    ComplaintStatus.submitted.value: "Submitted",
    ComplaintStatus.assigned.value: "Assigned",
    ComplaintStatus.in_progress.value: "In Progress",
    ComplaintStatus.resolved.value: "Resolved",
    ComplaintStatus.closed.value: "Closed",
    ComplaintStatus.invalid.value: "Invalid",
}


def _build_role_payload(
    *,
    event_type: str,
    complaint_id: int,
    role: str,
    status_label: Optional[str] = None,
) -> Optional[dict[str, str]]:
    cid = str(complaint_id)

    if event_type == "complaint_submitted":
        if role == "admin":
            return {
                "title": "New Complaint Submitted",
                "body": f"Complaint #{cid} has been submitted.",
                "complaint_id": cid,
                "role": "admin",
                "type": event_type,
                "url": f"/admin/complaints/{cid}",
            }
        return None

    if event_type == "complaint_assigned":
        if role == "staff":
            return {
                "title": "New Complaint Assigned",
                "body": f"Complaint #{cid} has been assigned to you.",
                "complaint_id": cid,
                "role": "staff",
                "type": event_type,
                "url": f"/staff/complaints/{cid}",
            }
        if role == "student":
            return {
                "title": "Complaint Assigned",
                "body": f"Your complaint #{cid} has been assigned to maintenance staff.",
                "complaint_id": cid,
                "role": "student",
                "type": event_type,
                "url": f"/student/complaints/{cid}",
            }
        return None

    if event_type == "complaint_status_changed" and status_label is not None:
        if role == "student":
            return {
                "title": f"Complaint {status_label}",
                "body": f"Your complaint #{cid} status is now {status_label}.",
                "complaint_id": cid,
                "role": "student",
                "type": event_type,
                "url": f"/student/complaints/{cid}",
            }
        if role == "admin":
            return {
                "title": f"Complaint {status_label}",
                "body": f"Complaint #{cid} was marked {status_label}.",
                "complaint_id": cid,
                "role": "admin",
                "type": event_type,
                "url": f"/admin/complaints/{cid}",
            }
        return None

    return None


def dispatch_push_notification(
    *,
    user_ids: Sequence[int],
    complaint_id: int,
    event_type: str,
    status: Optional[Union[ComplaintStatus, str]] = None,
) -> dict[str, Any]:
    """
    Isolated background push dispatcher.
    Opens its own SessionLocal(), derives recipient roles from the database,
    builds strict server-side data-only payloads, and closes the session in finally.
    """
    if not settings.FCM_ENABLED:
        return {"dispatched": False, "reason": "fcm_disabled", "groups": 0}

    if isinstance(complaint_id, bool) or not isinstance(complaint_id, int) or complaint_id <= 0:
        logger.warning("Invalid complaint_id for FCM dispatch.")
        return {"dispatched": False, "reason": "invalid_complaint_id", "groups": 0}

    unique_user_ids = list(dict.fromkeys(int(uid) for uid in user_ids if uid is not None))
    if not unique_user_ids:
        return {"dispatched": False, "reason": "empty_recipients", "groups": 0}

    if event_type not in ALLOWED_PUSH_EVENTS:
        logger.warning("Unsupported FCM event_type=%s complaint_id=%s", event_type, complaint_id)
        return {"dispatched": False, "reason": "unsupported_event", "groups": 0}

    status_label: Optional[str] = None
    if event_type == "complaint_status_changed":
        raw_status = status.value if isinstance(status, ComplaintStatus) else (
            str(status).strip() if status is not None else ""
        )
        status_label = STATUS_LABELS.get(raw_status)
        if status_label is None:
            logger.warning(
                "Unsupported FCM status=%s for complaint_id=%s", raw_status, complaint_id
            )
            return {"dispatched": False, "reason": "unsupported_status", "groups": 0}

    db: Optional[Session] = None
    try:
        db = SessionLocal()
        rows = (
            db.query(FCMToken, User.role)
            .join(User, User.id == FCMToken.user_id)
            .filter(
                FCMToken.user_id.in_(unique_user_ids),
                FCMToken.is_active == True,
                User.is_active == True,
                User.account_status == "active",
            )
            .all()
        )

        tokens_by_role: dict[str, list[FCMToken]] = {}
        for token_record, user_role in rows:
            role_str = user_role.value if hasattr(user_role, "value") else str(user_role)
            tokens_by_role.setdefault(role_str, []).append(token_record)

        group_results: dict[str, dict[str, Any]] = {}
        for role_str, role_tokens in tokens_by_role.items():
            payload = _build_role_payload(
                event_type=event_type,
                complaint_id=complaint_id,
                role=role_str,
                status_label=status_label,
            )
            if payload is None:
                continue
            try:
                group_results[role_str] = send_data_only_multicast(
                    db,
                    token_records=role_tokens,
                    data=payload,
                )
            except Exception as exc:
                logger.warning(
                    "FCM role-group dispatch failed complaint_id=%s event_type=%s role=%s: %s",
                    complaint_id,
                    event_type,
                    role_str,
                    type(exc).__name__,
                )
                group_results[role_str] = {
                    "enabled": True,
                    "initialized": False,
                    "attempted": len(role_tokens),
                    "sent": 0,
                    "failed": len(role_tokens),
                    "deactivated": 0,
                }

        return {
            "dispatched": any(res.get("sent", 0) > 0 for res in group_results.values()),
            "groups": len(group_results),
            "results": group_results,
        }
    except Exception as exc:
        logger.warning(
            "Background FCM dispatch failed complaint_id=%s event_type=%s: %s",
            complaint_id,
            event_type,
            type(exc).__name__,
        )
        return {"dispatched": False, "reason": "dispatch_error", "groups": 0}
    finally:
        if db is not None:
            db.close()
