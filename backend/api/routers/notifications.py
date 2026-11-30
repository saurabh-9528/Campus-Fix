from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from db.database import get_db
from models.user import User
from schemas.notification import NotificationResponse
from schemas.fcm_token import (
    FCMTokenRegisterRequest,
    FCMTokenStatusResponse,
    FCMTokenUnregisterRequest,
)
from services.notification_service import mark_as_read, mark_all_as_read, get_unread_count
from services.fcm_token_service import register_fcm_token, unregister_fcm_token
from api.deps import require_password_changed
from models.notification import Notification

router = APIRouter()

@router.get("/", response_model=List[NotificationResponse])
def get_notifications(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed)
):
    notifications = db.query(Notification).filter(
        Notification.user_id == current_user.id
    ).order_by(Notification.created_at.desc()).offset(skip).limit(limit).all()
    
    return notifications

@router.get("/unread-count")
def get_unread_notifications_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed)
):
    count = get_unread_count(db, current_user.id)
    return {"count": count}

@router.patch("/{notification_id}/read", response_model=NotificationResponse)
def read_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed)
):
    notification = mark_as_read(db, current_user.id, notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found"
        )
    return notification

@router.patch("/read-all")
def read_all_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed)
):
    mark_all_as_read(db, current_user.id)
    return {"success": True}


@router.post("/fcm-tokens", response_model=FCMTokenStatusResponse)
def register_push_token(
    payload: FCMTokenRegisterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed),
):
    register_fcm_token(
        db,
        user_id=current_user.id,
        token=payload.token,
        device_info=payload.device_info,
    )
    return FCMTokenStatusResponse(
        success=True,
        is_active=True,
        message="Push notification token registered.",
    )


@router.post("/fcm-tokens/unregister", response_model=FCMTokenStatusResponse)
def unregister_push_token(
    payload: FCMTokenUnregisterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_password_changed),
):
    unregister_fcm_token(
        db,
        user_id=current_user.id,
        token=payload.token,
    )
    return FCMTokenStatusResponse(
        success=True,
        is_active=False,
        message="Push notification token unregistered.",
    )
