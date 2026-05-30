from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()


class ApplicationItem(BaseModel):
    id: str
    job_id: str
    job_title: str
    company: str
    status: str
    applied_at: datetime | None = None
    last_event: str | None = None


class ApplicationListResponse(BaseModel):
    applications: list[ApplicationItem]


class CreateApplicationRequest(BaseModel):
    job_id: str = Field(min_length=1)
    resume_version_id: str | None = None
    status: str = "draft"


class CreateApplicationResponse(BaseModel):
    application_id: str
    status: str
    created_at: datetime


class ApplicationEventRequest(BaseModel):
    event_type: str = Field(min_length=1)
    from_status: str | None = None
    to_status: str | None = None
    notes: str | None = None


class ApplicationEventResponse(BaseModel):
    application_id: str
    event_id: str
    event_type: str
    created_at: datetime


APPLICATIONS: list[ApplicationItem] = [
    ApplicationItem(
        id="app_001",
        job_id="job_software_engineer",
        job_title="Software Engineer",
        company="Northstar Labs",
        status="interviewing",
        applied_at=datetime(2026, 5, 20, 15, 30, tzinfo=timezone.utc),
        last_event="status_changed",
    ),
    ApplicationItem(
        id="app_002",
        job_id="job_data_engineer",
        job_title="Data Engineer",
        company="Atlas Analytics",
        status="applied",
        applied_at=datetime(2026, 5, 24, 10, 0, tzinfo=timezone.utc),
        last_event="application_created",
    ),
]


@router.get("", response_model=ApplicationListResponse)
def list_applications() -> ApplicationListResponse:
    return ApplicationListResponse(applications=APPLICATIONS)


@router.post("", response_model=CreateApplicationResponse)
def create_application(payload: CreateApplicationRequest) -> CreateApplicationResponse:
    created_at = datetime.now(timezone.utc)
    application_id = f"app_{len(APPLICATIONS) + 1:03d}"
    APPLICATIONS.append(
        ApplicationItem(
            id=application_id,
            job_id=payload.job_id,
            job_title="New application",
            company="Unknown company",
            status=payload.status,
            applied_at=created_at if payload.status != "draft" else None,
            last_event="application_created",
        )
    )
    return CreateApplicationResponse(
        application_id=application_id,
        status=payload.status,
        created_at=created_at,
    )


@router.post("/{application_id}/events", response_model=ApplicationEventResponse)
def add_application_event(application_id: str, payload: ApplicationEventRequest) -> ApplicationEventResponse:
    application = next((item for item in APPLICATIONS if item.id == application_id), None)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")

    if payload.to_status:
        application.status = payload.to_status
        application.last_event = payload.event_type
        if payload.event_type == "status_changed":
            application.applied_at = application.applied_at or datetime.now(timezone.utc)

    created_at = datetime.now(timezone.utc)
    return ApplicationEventResponse(
        application_id=application_id,
        event_id=f"evt_{created_at.timestamp():.0f}",
        event_type=payload.event_type,
        created_at=created_at,
    )
