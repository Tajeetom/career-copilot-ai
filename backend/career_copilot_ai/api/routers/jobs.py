from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter()


class JobSearchResult(BaseModel):
    id: str
    title: str
    company: str
    location: str | None = None
    employment_type: str | None = None
    source_name: str = "demo"
    source_url: str | None = None
    fit_score: int | None = None
    keywords: list[str] = Field(default_factory=list)


class JobSearchResponse(BaseModel):
    query: str
    location: str | None = None
    limit: int
    source: str
    jobs: list[JobSearchResult]


class JobMatchRequest(BaseModel):
    resume_id: str | None = None
    resume_version_id: str | None = None
    query: str | None = None
    limit: int = Field(default=5, ge=1, le=50)


class JobMatchResult(BaseModel):
    job_id: str
    title: str
    company: str
    fit_score: int
    ats_score: int
    reasons: list[str]


class JobMatchResponse(BaseModel):
    matches: list[JobMatchResult]


@dataclass(frozen=True)
class DemoJob:
    id: str
    title: str
    company: str
    location: str
    employment_type: str
    keywords: tuple[str, ...]
    description: str


DEMO_JOBS: tuple[DemoJob, ...] = (
    DemoJob(
        id="job_software_engineer",
        title="Software Engineer",
        company="Northstar Labs",
        location="Remote",
        employment_type="Full-time",
        keywords=("python", "fastapi", "react", "postgresql", "docker"),
        description="Build career automation tools with FastAPI, React, and SQLAlchemy.",
    ),
    DemoJob(
        id="job_data_engineer",
        title="Data Engineer",
        company="Atlas Analytics",
        location="Chicago, IL",
        employment_type="Full-time",
        keywords=("python", "sql", "airflow", "warehouse", "etl"),
        description="Design data pipelines, analytics infrastructure, and warehouse automation.",
    ),
    DemoJob(
        id="job_product_designer",
        title="Product Designer",
        company="Pixel Forge",
        location="Remote",
        employment_type="Contract",
        keywords=("figma", "ux", "prototyping", "research", "accessibility"),
        description="Create polished product experiences and collaborate across engineering teams.",
    ),
)


def _score_job(job: DemoJob, query: str, location: str | None) -> int:
    score = 50
    normalized_query = query.lower().strip()
    if normalized_query and normalized_query in job.title.lower():
        score += 20
    if normalized_query and any(keyword in normalized_query for keyword in job.keywords):
        score += 10
    if location and location.lower() in job.location.lower():
        score += 10
    return min(score, 100)


def _reasons_for_job(job: DemoJob, query: str | None) -> list[str]:
    reasons = [f"Matches the role focus for {job.title.lower()}."]
    if query:
        reasons.append(f"Search query '{query}' overlaps with role keywords.")
    reasons.append(f"Role includes core keywords: {', '.join(job.keywords[:3])}.")
    return reasons


@router.get("/search", response_model=JobSearchResponse)
def search_jobs(query: str = "", location: str | None = None, limit: int = 20) -> JobSearchResponse:
    jobs = sorted(
        (
            JobSearchResult(
                id=job.id,
                title=job.title,
                company=job.company,
                location=job.location,
                employment_type=job.employment_type,
                source_name="demo",
                source_url="https://example.com/jobs",
                fit_score=_score_job(job, query, location),
                keywords=list(job.keywords),
            )
            for job in DEMO_JOBS
        ),
        key=lambda item: item.fit_score or 0,
        reverse=True,
    )
    return JobSearchResponse(query=query, location=location, limit=limit, source="demo", jobs=jobs[:limit])


@router.post("/match", response_model=JobMatchResponse)
def match_jobs(payload: JobMatchRequest) -> JobMatchResponse:
    normalized_query = (payload.query or payload.resume_id or payload.resume_version_id or "").lower()
    matches = [
        JobMatchResult(
            job_id=job.id,
            title=job.title,
            company=job.company,
            fit_score=_score_job(job, normalized_query, None),
            ats_score=min(_score_job(job, normalized_query, None) + 5, 100),
            reasons=_reasons_for_job(job, payload.query),
        )
        for job in DEMO_JOBS
    ]
    matches.sort(key=lambda item: item.fit_score, reverse=True)
    return JobMatchResponse(matches=matches[: payload.limit])
