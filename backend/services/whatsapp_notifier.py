import logging
from typing import Any, Optional, Sequence

import httpx

from core.config import settings

logger = logging.getLogger(__name__)


def build_complaint_url(complaint_id: int, role: str = "admin") -> str:
    """Build the frontend URL for viewing a complaint."""
    base_url = (settings.FRONTEND_APP_URL or "").strip().rstrip("/")
    prefix = "/staff/complaints" if role == "staff" else "/admin/complaints"
    path = f"{prefix}/{complaint_id}"
    return f"{base_url}{path}" if base_url else path


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def send_whatsapp_webhook(payload: dict[str, Any]) -> bool:
    """POST a single WhatsApp webhook payload; safely no-op with warning if unconfigured."""
    webhook_url = (settings.WHATSAPP_WEBHOOK_URL or "").strip()
    if not webhook_url:
        logger.warning("WHATSAPP_WEBHOOK_URL is not configured; skipping WhatsApp notification.")
        return False

    headers = {"Content-Type": "application/json"}
    secret = (settings.WHATSAPP_WEBHOOK_SECRET or "").strip()
    if secret:
        headers["X-Webhook-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"

    timeout = float(settings.WHATSAPP_WEBHOOK_TIMEOUT_SECONDS or 5.0)
    try:
        response = httpx.post(
            webhook_url,
            json=payload,
            headers=headers,
            timeout=timeout,
        )
        response.raise_for_status()
        return True
    except Exception as exc:
        logger.warning(
            "Failed to send WhatsApp webhook for event=%s complaint_id=%s: %s",
            payload.get("event"),
            payload.get("complaint_id"),
            exc,
        )
        return False


def notify_complaint_recipients_whatsapp(
    *,
    event: str,
    complaint_id: int,
    title: str,
    category: Any,
    priority: Any,
    location: str,
    recipients: Sequence[dict[str, Optional[str]]],
) -> int:
    """Deliver WhatsApp webhook notifications for a list of deduplicated recipients."""
    if not recipients:
        return 0

    webhook_url = (settings.WHATSAPP_WEBHOOK_URL or "").strip()
    if not webhook_url:
        logger.warning("WHATSAPP_WEBHOOK_URL is not configured; skipping WhatsApp notification.")
        return 0

    sent_count = 0
    category_str = _enum_value(category)
    priority_str = _enum_value(priority)

    for recipient in recipients:
        role = recipient.get("role") or "admin"
        payload = {
            "event": event,
            "complaint_id": complaint_id,
            "title": title,
            "category": category_str,
            "priority": priority_str,
            "location": location,
            "recipient_role": role,
            "recipient_name": recipient.get("name") or "",
            "recipient_phone": recipient.get("phone"),
            "complaint_url": build_complaint_url(complaint_id, role=role),
        }
        if send_whatsapp_webhook(payload):
            sent_count += 1

    return sent_count
