from __future__ import annotations

from datetime import datetime, timezone
import os
from typing import Annotated
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from pathlib import Path
import pymupdf  # PyMuPDF for PDF processing
from docx import Document  # python-docx for DOCX processing


router = APIRouter()


class ResumeUploadResponse(BaseModel):
    resume_id: str
    filename: str
    content_type: str | None = None
    uploaded_at: datetime
    file_size: int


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


def extract_text_from_file(file_path: str) -> str:
    """Extract text from PDF or DOCX files"""
    if file_path.lower().endswith('.pdf'):
        # Process PDF with PyMuPDF
        doc = pymupdf.open(file_path)
        text = ""
        for page_num in range(doc.page_count):
            page = doc[page_num]
            text += page.get_text()
        doc.close()
        return text
    elif file_path.lower().endswith('.docx'):
        # Process DOCX with python-docx
        doc = Document(file_path)
        text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
        return text
    else:
        raise HTTPException(status_code=400, detail="Unsupported file format. Please upload PDF or DOCX.")


def analyze_resume_content(content: str) -> ResumeAnalysisResponse:
    """Analyze resume content and return analysis"""
    # Simple keyword matching for demonstration
    content_lower = content.lower()
    
    # Define common ATS keywords
    ats_keywords = [
        "python", "javascript", "react", "node.js", "sql", "machine learning",
        "project management", "leadership", "communication", "teamwork",
        "agile", "scrum", "aws", "docker", "kubernetes", "ci/cd"
    ]
    
    found_keywords = [keyword for keyword in ats_keywords if keyword.lower() in content_lower]
    missing_keywords = [keyword for keyword in ats_keywords if keyword.lower() not in content_lower][:10]  # Limit to 10
    
    # Calculate ATS score based on keyword presence and content completeness
    keyword_score = min(int((len(found_keywords) / len(ats_keywords)) * 50), 50)  # Max 50 points for keywords
    content_score = min(len(content) // 100, 50)  # Max 50 points for content length
    
    ats_score = max(10, min(keyword_score + content_score, 100))  # Ensure score is between 10-100
    
    # Determine strengths and weaknesses
    strengths = []
    weaknesses = []
    
    if "experience" in content_lower or "work history" in content_lower:
        strengths.append("Clear work history")
    else:
        weaknesses.append("Lacks work experience section")
        
    if "skills" in content_lower:
        strengths.append("Skills section present")
    else:
        weaknesses.append("Missing skills section")
        
    if "education" in content_lower:
        strengths.append("Education section present")
    else:
        weaknesses.append("Missing education section")
    
    # Check section completeness
    section_completeness = {
        "summary": "summary" in content_lower or "objective" in content_lower,
        "experience": "experience" in content_lower or "work" in content_lower or "employment" in content_lower,
        "skills": "skills" in content_lower,
        "education": "education" in content_lower or "degree" in content_lower,
        "projects": "project" in content_lower,
        "certifications": "certification" in content_lower or "certificate" in content_lower or "certified" in content_lower,
    }
    
    # Add default strengths if not detected otherwise
    if not strengths:
        strengths = ["Resume content is present", "Basic document structure"]
    
    if not weaknesses:
        weaknesses = ["Consider adding more specific achievements"]
    
    return ResumeAnalysisResponse(
        resume_id="",  # Will be set by the calling function
        ats_score=ats_score,
        strengths=strengths,
        weaknesses=weaknesses,
        missing_keywords=missing_keywords,
        section_completeness=section_completeness
    )


@router.post("/upload", response_model=ResumeUploadResponse)
async def upload_resume(file: UploadFile = File(...)) -> ResumeUploadResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="A resume filename is required")

    # Validate file type
    allowed_extensions = ['.pdf', '.docx']
    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in allowed_extensions:
        raise HTTPException(
            status_code=400, 
            detail="Invalid file type. Please upload a PDF or DOCX file."
        )
    
    # Validate content type
    allowed_types = ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/msword"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400, 
            detail="Invalid file type. Please upload a PDF or DOCX file."
        )
    
    # Create uploads directory if it doesn't exist
    upload_dir = Path("/tmp/career_copilot_uploads")  # Using temp directory for demo
    upload_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate unique filename
    unique_filename = f"{uuid.uuid4()}{file_extension}"
    file_path = upload_dir / unique_filename
    
    # Save uploaded file
    try:
        content = await file.read()
        file_size = len(content)
        with open(file_path, "wb") as buffer:
            buffer.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")
    
    uploaded_at = datetime.now(timezone.utc)
    resume_id = f"resume_{uploaded_at.timestamp():.0f}_{unique_filename[:8]}"
    
    return ResumeUploadResponse(
        resume_id=resume_id,
        filename=file.filename,
        content_type=file.content_type,
        uploaded_at=uploaded_at,
        file_size=file_size
    )


@router.post("/analyze", response_model=ResumeAnalysisResponse)
async def analyze_resume(resume_id: Annotated[str, Form(...)], file: UploadFile = File(...)) -> ResumeAnalysisResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="A resume file is required for analysis")
    
    # Validate file type
    allowed_extensions = ['.pdf', '.docx']
    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in allowed_extensions:
        raise HTTPException(
            status_code=400, 
            detail="Invalid file type. Please upload a PDF or DOCX file."
        )
    
    # Create uploads directory if it doesn't exist
    upload_dir = Path("/tmp/career_copilot_uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate unique filename for temporary analysis
    unique_filename = f"temp_{uuid.uuid4()}{file_extension}"
    file_path = upload_dir / unique_filename
    
    # Save uploaded file temporarily for analysis
    try:
        content = await file.read()
        with open(file_path, "wb") as buffer:
            buffer.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process file: {str(e)}")
    
    try:
        # Extract text from the uploaded file
        content = extract_text_from_file(str(file_path))
        
        # Perform analysis
        analysis_result = analyze_resume_content(content)
        analysis_result.resume_id = resume_id
        
        return analysis_result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to analyze resume: {str(e)}")
    finally:
        # Clean up temporary file
        if file_path.exists():
            os.remove(file_path)


@router.post("/optimize", response_model=ResumeOptimizationResponse)
def optimize_resume(resume_id: Annotated[str, Form(...)]) -> ResumeOptimizationResponse:
    # In a real implementation, this would perform actual optimization
    # For now, we'll simulate an improvement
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


class JobATSRequest(BaseModel):
    job_description: str


class JobATSResponse(BaseModel):
    resume_id: str
    ats_score: int
    keyword_matches: list[str]
    missing_keywords: list[str]
    section_scores: dict[str, int]
    suggestions: list[str]
    summary: str


class JobOptimizeResponse(BaseModel):
    resume_id: str
    optimized_resume_id: str
    original_ats_score: int
    optimized_ats_score: int
    changes_made: list[str]
    keywords_added: list[str]
    optimized_text: str


@router.post("/analyze-for-job", response_model=JobATSResponse)
async def analyze_for_job(
    resume_id: Annotated[str, Form(...)],
    job_description: Annotated[str, Form(...)],
    file: UploadFile = File(...),
) -> JobATSResponse:
    """Score a resume against a specific job description using the local LLM."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Resume file required.")

    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Upload a PDF or DOCX file.")

    upload_dir = Path("/tmp/career_copilot_uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = upload_dir / f"tmp_{uuid.uuid4()}{file_extension}"
    try:
        tmp_path.write_bytes(await file.read())
        resume_text = extract_text_from_file(str(tmp_path))
    finally:
        if tmp_path.exists():
            os.remove(tmp_path)

    from career_copilot_ai.ai.ats_service import ATSService
    svc = ATSService()
    result = svc.analyze(resume_text, job_description)

    return JobATSResponse(
        resume_id=resume_id,
        ats_score=result.score,
        keyword_matches=result.keyword_matches,
        missing_keywords=result.missing_keywords,
        section_scores=result.section_scores,
        suggestions=result.suggestions,
        summary=result.summary,
    )


@router.post("/optimize-for-job", response_model=JobOptimizeResponse)
async def optimize_for_job(
    resume_id: Annotated[str, Form(...)],
    job_description: Annotated[str, Form(...)],
    target_score: Annotated[int, Form()] = 95,
    file: UploadFile = File(...),
) -> JobOptimizeResponse:
    """Rewrite a resume to hit target_score% ATS match for a specific job."""
    from pathlib import Path

    if not file.filename:
        raise HTTPException(status_code=400, detail="Resume file required.")

    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Upload a PDF or DOCX file.")

    upload_dir = Path("/tmp/career_copilot_uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = upload_dir / f"tmp_{uuid.uuid4()}{file_extension}"
    try:
        tmp_path.write_bytes(await file.read())
        resume_text = extract_text_from_file(str(tmp_path))
    finally:
        if tmp_path.exists():
            import os as _os
            _os.remove(tmp_path)

    from career_copilot_ai.ai.ats_service import ATSService
    svc = ATSService()
    original = svc.analyze(resume_text, job_description)
    optimized = svc.optimize(resume_text, job_description, target_score=target_score)

    optimized_id = f"{resume_id}_opt_{uuid.uuid4().hex[:8]}"

    return JobOptimizeResponse(
        resume_id=resume_id,
        optimized_resume_id=optimized_id,
        original_ats_score=original.score,
        optimized_ats_score=optimized.estimated_score,
        changes_made=optimized.changes_made,
        keywords_added=optimized.keywords_added,
        optimized_text=optimized.text,
    )