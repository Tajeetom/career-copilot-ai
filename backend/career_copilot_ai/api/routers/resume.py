from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

router = APIRouter()


class ResumeUploadResponse(BaseModel):
    resume_id: str
    filename: str
    content_type: str | None = None
    uploaded_at: datetime


class ResumeAnalysisResponse(BaseModel):
    resume_id: str
    ats_score: int
    strengths: list[str]
    weaknesses: list[str]
    missing_keywords: list[str]
    section_completeness: dict[str, bool]


class ResumeOptimizationResponse(BaseModel):
    resume_id: str
    optimized_version_id: str
    ats_score_before: int
    ats_score_after: int
    highlights: list[str]


@router.post("/upload", response_model=ResumeUploadResponse)
async def upload_resume(file: UploadFile = File(...)) -> ResumeUploadResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="A resume filename is required")

    uploaded_at = datetime.now(timezone.utc)
    return ResumeUploadResponse(
        resume_id=f"resume_{uploaded_at.timestamp():.0f}",
        filename=file.filename,
        content_type=file.content_type,
        uploaded_at=uploaded_at,
    )


@router.post("/analyze", response_model=ResumeAnalysisResponse)
def analyze_resume(resume_id: Annotated[str, Form(...)]) -> ResumeAnalysisResponse:
    missing_keywords = ["fastapi", "postgresql", "ats optimization"]
    return ResumeAnalysisResponse(
        resume_id=resume_id,
        ats_score=68,
        strengths=["Clear work history", "Strong technical terminology"],
        weaknesses=["Lacks quantified achievements", "Could better align keywords to target job"],
        missing_keywords=missing_keywords,
        section_completeness={
            "summary": True,
            "experience": True,
            "skills": True,
            "education": True,
            "projects": False,
            "certifications": False,
        },
    )


@router.post("/optimize", response_model=ResumeOptimizationResponse)
def optimize_resume(resume_id: Annotated[str, Form(...)]) -> ResumeOptimizationResponse:
    return ResumeOptimizationResponse(
        resume_id=resume_id,
        optimized_version_id=f"{resume_id}_optimized",
        ats_score_before=68,
        ats_score_after=82,
        highlights=[
            "Added quantified achievements",
            "Expanded ATS keywords",
            "Strengthened summary for role fit",
        ],
    )
