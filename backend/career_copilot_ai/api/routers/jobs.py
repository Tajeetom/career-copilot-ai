from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from career_copilot_ai.services.job_search_service import JobSearchService

router = APIRouter()


class JobSearchResult(BaseModel):
    id: str
    title: str
    company: str
    location: str | None = None
    employment_type: str | None = None
    source_name: str = "live"
    source_url: str | None = None
    fit_score: int | None = None
    keywords: list[str] = Field(default_factory=list)
    remote: bool = False
    description_snippet: str = ""
    relevance_score: float = 0.0  # Added relevance score
    similarity_group: str = ""    # Added similarity group identifier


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


@router.get("/search", response_model=JobSearchResponse)
async def search_jobs(
    query: str = "",
    location: str | None = None,
    remote: bool = False,
    limit: int = 20,
) -> JobSearchResponse:
    """Search real job boards (Arbeitnow + Remotive) for matching positions."""
    searcher = JobSearchService()
    jobs = await searcher.search(
        query=query or "software engineer",
        location=location or "",
        remote_ok=remote,
        limit=limit,
    )

    results = [
        JobSearchResult(
            id=job.id,
            title=job.title,
            company=job.company,
            location=job.location,
            employment_type=job.employment_type,
            source_name=job.source,
            source_url=job.apply_url,
            fit_score=None,
            keywords=job.tags,
            remote=job.remote,
            description_snippet=job.description[:200],
            relevance_score=job.relevance_score,  # Added relevance score
            similarity_group=job.similarity_group,  # Added similarity group
        )
        for job in jobs
    ]

    return JobSearchResponse(
        query=query,
        location=location,
        limit=limit,
        source="live",
        jobs=results,
    )


@router.post("/match", response_model=JobMatchResponse)
async def match_jobs(payload: JobMatchRequest) -> JobMatchResponse:
    """Return job matches for a given query/resume context."""
    query = payload.query or payload.resume_id or payload.resume_version_id or "software engineer"
    searcher = JobSearchService()
    jobs = await searcher.search(query=str(query), limit=payload.limit)

    matches = [
        JobMatchResult(
            job_id=job.id,
            title=job.title,
            company=job.company,
            fit_score=70,
            ats_score=70,
            reasons=[
                f"Matches search query '{query}'.",
                f"Role includes keywords: {', '.join(job.tags[:3]) if job.tags else 'N/A'}.",
            ],
        )
        for job in jobs
    ]

    return JobMatchResponse(matches=matches[: payload.limit])