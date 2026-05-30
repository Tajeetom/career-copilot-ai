from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class NotificationItem(BaseModel):
    id: str
    notification_type: str
    channel: str
    subject: str | None = None
    body_text: str | None = None
    status: str
    created_at: datetime
    sent_at: datetime | None = None


class NotificationListResponse(BaseModel):
    notifications: list[NotificationItem]


NOTIFICATIONS = [
    NotificationItem(
        id="notif_001",
        notification_type="status_change",
        channel="email",
        subject="Application moved to interviewing",
        body_text="Your Software Engineer application moved to interviewing.",
        status="sent",
        created_at=datetime(2026, 5, 25, 13, 45, tzinfo=timezone.utc),
        sent_at=datetime(2026, 5, 25, 13, 46, tzinfo=timezone.utc),
    ),
    NotificationItem(
        id="notif_002",
        notification_type="job_match",
        channel="email",
        subject="New high-fit job match",
        body_text="A new role matched your profile with a 92 fit score.",
        status="queued",
        created_at=datetime(2026, 5, 29, 9, 0, tzinfo=timezone.utc),
    ),
]


@router.get("", response_model=NotificationListResponse)
def list_notifications() -> NotificationListResponse:
    return NotificationListResponse(notifications=NOTIFICATIONS)
