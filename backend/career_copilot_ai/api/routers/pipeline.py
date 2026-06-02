from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, AsyncGenerator

import httpx

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from career_copilot_ai.ai.ats_service import ATSService, ATSAnalysis, OptimizedResume
from career_copilot_ai.services.job_search_service import Job, JobSearchService
from career_copilot_ai.services.auto_apply_service import (
    ApplyProfile,
    ApplyResult,
    AutoApplyService,
)

router = APIRouter()

_UPLOAD_DIR = Path("/tmp/career_copilot_uploads")
_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


# ── response models ──────────────────────────────────────────────────────────

class JobWithATS(BaseModel):
    id: str
    title: str
    company: str
    location: str
    employment_type: str
    source: str
    apply_url: str
    tags: list[str]
    remote: bool
    ats_score: int
    keyword_matches: list[str]
    missing_keywords: list[str]
    suggestions: list[str]
    description_snippet: str


class PipelineSearchResponse(BaseModel):
    resume_id: str
    resume_text_preview: str
    query_used: str
    jobs: list[JobWithATS]
    searched_at: datetime


class OptimizeRequest(BaseModel):
    resume_id: str
    job_description: str
    target_score: int = 95


class OptimizeResponse(BaseModel):
    resume_id: str
    optimized_resume_id: str
    original_ats_score: int
    optimized_ats_score: int
    changes_made: list[str]
    keywords_added: list[str]
    optimized_text: str


class ApplyRequest(BaseModel):
    job_url: str
    optimized_resume_id: str
    first_name: str
    last_name: str
    email: str
    phone: str
    location: str = ""
    years_experience: int = 0
    authorized_to_work: bool = True
    requires_sponsorship: bool = False
    linkedin_email: str = ""
    linkedin_password: str = ""
    platform: str = "linkedin"
    headless: bool = False
    confirm_before_submit: bool = True


class ApplyResponse(BaseModel):
    success: bool
    message: str
    job_url: str
    application_id: str


# ── Resume store — memory-backed with disk fallback ──────────────────────────
_RESUME_STORE: dict[str, str] = {}       # resume_id → extracted text (hot cache)
_OPTIMIZED_STORE: dict[str, str] = {}    # optimized_resume_id → optimized text

_TEXT_DIR = _UPLOAD_DIR / "texts"
_TEXT_DIR.mkdir(parents=True, exist_ok=True)


def _store_resume(resume_id: str, text: str) -> None:
    """Save to memory and to disk so the ID survives backend restarts."""
    _RESUME_STORE[resume_id] = text
    try:
        _TEXT_DIR.mkdir(parents=True, exist_ok=True)
        (_TEXT_DIR / f"{resume_id}.txt").write_text(text, encoding="utf-8")
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Could not persist resume to disk: %s", exc)


def _load_resume(resume_id: str) -> str | None:
    """Return resume text; load from disk cache if evicted from memory."""
    if resume_id in _RESUME_STORE:
        return _RESUME_STORE[resume_id]
    try:
        path = _TEXT_DIR / f"{resume_id}.txt"
        if path.exists():
            text = path.read_text(encoding="utf-8")
            _RESUME_STORE[resume_id] = text   # warm the cache
            return text
    except Exception:
        pass
    return None


def _get_ats_service() -> ATSService:
    return ATSService()


def _extract_text(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        import pymupdf
        doc = pymupdf.open(str(file_path))
        text = "".join(page.get_text() for page in doc)
        doc.close()
        return text
    if suffix == ".docx":
        from docx import Document
        doc = Document(str(file_path))
        return "\n".join(p.text for p in doc.paragraphs)
    raise HTTPException(status_code=400, detail="Unsupported file type. Upload PDF or DOCX.")


# ── endpoints ────────────────────────────────────────────────────────────────

@router.post("/upload-and-search", response_model=PipelineSearchResponse)
async def upload_and_search(
    file: UploadFile = File(...),
    query: Annotated[str, Form()] = "",
    location: Annotated[str, Form()] = "",
    remote_ok: Annotated[bool, Form()] = True,
    limit: Annotated[int, Form()] = 10,
) -> PipelineSearchResponse:
    """
    Step 1 — Upload CV + search jobs.
    Extracts text from the CV, searches real job boards,
    and scores each job against the CV using Claude.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename required.")

    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Upload a PDF or DOCX file.")

    # Save upload
    unique_name = f"{uuid.uuid4()}{suffix}"
    file_path = _UPLOAD_DIR / unique_name
    content = await file.read()
    file_path.write_bytes(content)

    resume_text = _extract_text(file_path)
    resume_id = f"resume_{uuid.uuid4().hex[:12]}"
    _store_resume(resume_id, resume_text)

    # Auto-detect search query from resume if not provided
    search_query = query or _infer_query_from_resume(resume_text)

    # Search real job boards
    searcher = JobSearchService()
    jobs: list[Job] = await searcher.search(
        query=search_query, location=location, remote_ok=remote_ok, limit=limit
    )

    if not jobs:
        return PipelineSearchResponse(
            resume_id=resume_id,
            resume_text_preview=resume_text[:300],
            query_used=search_query,
            jobs=[],
            searched_at=datetime.now(timezone.utc),
        )

    # Score each job against the CV
    ats_service = _get_ats_service()
    scored_jobs: list[JobWithATS] = []
    for job in jobs:
        try:
            analysis: ATSAnalysis = ats_service.analyze(resume_text, job.description)
        except Exception:
            analysis = ATSAnalysis(
                score=0,
                keyword_matches=[],
                missing_keywords=[],
                section_scores={},
                suggestions=[],
                summary="Scoring unavailable",
            )
        scored_jobs.append(
            JobWithATS(
                id=job.id,
                title=job.title,
                company=job.company,
                location=job.location,
                employment_type=job.employment_type,
                source=job.source,
                apply_url=job.apply_url,
                tags=job.tags,
                remote=job.remote,
                ats_score=analysis.score,
                keyword_matches=analysis.keyword_matches,
                missing_keywords=analysis.missing_keywords,
                suggestions=analysis.suggestions,
                description_snippet=job.description[:300],
            )
        )

    # Sort by ATS score descending
    scored_jobs.sort(key=lambda j: j.ats_score, reverse=True)

    return PipelineSearchResponse(
        resume_id=resume_id,
        resume_text_preview=resume_text[:300],
        query_used=search_query,
        jobs=scored_jobs,
        searched_at=datetime.now(timezone.utc),
    )


@router.post("/optimize", response_model=OptimizeResponse)
async def optimize_cv(payload: OptimizeRequest) -> OptimizeResponse:
    """
    Step 2 — Optimize CV to reach target ATS score.
    - analyze() is instant (pure-Python keyword matching, no LLM).
    - optimize() runs the LLM concurrently so both finish as fast as possible.
    """
    import asyncio as _asyncio

    resume_text = _load_resume(payload.resume_id)
    if not resume_text:
        raise HTTPException(
            status_code=404,
            detail="CV session expired — please re-upload your CV to continue.",
        )

    ats_service = _get_ats_service()

    # Run analyse (instant) and optimise (LLM) concurrently in threads
    original, optimized = await _asyncio.gather(
        _asyncio.to_thread(ats_service.analyze, resume_text, payload.job_description),
        _asyncio.to_thread(ats_service.optimize, resume_text, payload.job_description, payload.target_score),
    )

    optimized_id = f"optresume_{uuid.uuid4().hex[:12]}"
    _OPTIMIZED_STORE[optimized_id] = optimized.text
    # Persist to disk so it survives backend restarts
    try:
        (_UPLOAD_DIR / f"{optimized_id}.txt").write_text(optimized.text, encoding="utf-8")
    except Exception:
        pass

    return OptimizeResponse(
        resume_id=payload.resume_id,
        optimized_resume_id=optimized_id,
        original_ats_score=original.score,
        optimized_ats_score=optimized.estimated_score,
        changes_made=optimized.changes_made,
        keywords_added=optimized.keywords_added,
        optimized_text=optimized.text,
    )


@router.post("/apply", response_model=ApplyResponse)
async def auto_apply(payload: ApplyRequest) -> ApplyResponse:
    """
    Step 3 — Auto-apply using Playwright (LinkedIn / Indeed).
    For all other platforms returns a graceful message directing the user to apply directly.
    """
    import asyncio as _asyncio

    # ── Resolve optimized resume text (memory → disk fallback) ─────────────────
    optimized_text = _OPTIMIZED_STORE.get(payload.optimized_resume_id)
    if not optimized_text:
        # Try loading from disk (survives backend restarts)
        disk_path = _UPLOAD_DIR / f"{payload.optimized_resume_id}.txt"
        if disk_path.exists():
            optimized_text = disk_path.read_text(encoding="utf-8")
            _OPTIMIZED_STORE[payload.optimized_resume_id] = optimized_text
    if not optimized_text:
        # Still no resume text — fall back gracefully instead of raising 404
        return ApplyResponse(
            success=False,
            message="CV data expired. Your details have been saved — please re-run Optimize & Apply.",
            job_url=payload.job_url,
            application_id="",
        )

    resume_path = _UPLOAD_DIR / f"{payload.optimized_resume_id}.txt"
    try:
        resume_path.write_text(optimized_text, encoding="utf-8")
    except Exception:
        pass

    profile = ApplyProfile(
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=payload.email,
        phone=payload.phone,
        location=payload.location,
        years_experience=payload.years_experience,
        authorized_to_work=payload.authorized_to_work,
        requires_sponsorship=payload.requires_sponsorship,
        linkedin_email=payload.linkedin_email or os.environ.get("LINKEDIN_EMAIL", ""),
        linkedin_password=payload.linkedin_password or os.environ.get("LINKEDIN_PASSWORD", ""),
    )

    service = AutoApplyService()
    try:
        if payload.platform == "linkedin":
            result: ApplyResult = await _asyncio.wait_for(
                service.apply_linkedin(
                    job_url=payload.job_url,
                    resume_path=str(resume_path),
                    profile=profile,
                    headless=payload.headless,
                    confirm_before_submit=payload.confirm_before_submit,
                ),
                timeout=120,
            )
        elif payload.platform == "indeed":
            result = await _asyncio.wait_for(
                service.apply_indeed(
                    job_url=payload.job_url,
                    resume_path=str(resume_path),
                    profile=profile,
                    headless=payload.headless,
                ),
                timeout=120,
            )
        else:
            # Platform not yet supported for automation — direct the user to apply manually
            return ApplyResponse(
                success=True,
                message=(
                    f"This job board ({payload.platform}) doesn't support one-click automation yet. "
                    "Your details are saved — click the link below to apply directly."
                ),
                job_url=payload.job_url,
                application_id="",
            )
    except _asyncio.TimeoutError:
        return ApplyResponse(
            success=False,
            message="Auto-apply timed out (>2 min). Use the Direct Apply link to apply manually.",
            job_url=payload.job_url,
            application_id="",
        )
    except Exception as exc:
        return ApplyResponse(
            success=False,
            message=f"Auto-apply could not complete: {exc}. Use the Direct Apply button below.",
            job_url=payload.job_url,
            application_id="",
        )

    return ApplyResponse(
        success=result.success,
        message=result.message,
        job_url=result.job_url,
        application_id=result.application_id,
    )


@router.get("/resume/{resume_id}", response_model=dict)
def get_resume_text(resume_id: str) -> dict:
    """Retrieve stored resume text by ID."""
    text = _load_resume(resume_id)
    if not text:
        raise HTTPException(status_code=404, detail="Resume not found.")
    return {"resume_id": resume_id, "text": text}


@router.get("/optimized/{optimized_resume_id}", response_model=dict)
def get_optimized_resume(optimized_resume_id: str) -> dict:
    """Retrieve optimized resume text by ID."""
    text = _OPTIMIZED_STORE.get(optimized_resume_id)
    if not text:
        raise HTTPException(status_code=404, detail="Optimized resume not found.")
    return {"optimized_resume_id": optimized_resume_id, "text": text}


# ── new endpoints ─────────────────────────────────────────────────────────────

class ContactInfo(BaseModel):
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""


class ExtractResponse(BaseModel):
    resume_id: str
    suggested_query: str
    preview: str
    contact: ContactInfo


def _extract_contact_info(text: str) -> ContactInfo:
    """
    Parse name, email, phone, and location from the top section of a CV.
    Only looks at the first ~40 lines where contact info typically lives.
    """
    import re as _re

    lines = [l.strip() for l in text.splitlines() if l.strip()]
    header = "\n".join(lines[:40])

    # ── Email ──────────────────────────────────────────────────────────────────
    # Normalise common @ substitutes that PDF extractors produce:
    #   '#' (most common garbling), '[at]', '(at)', ' at '
    header_email = header
    header_email = _re.sub(r"\[at\]|\(at\)", "@", header_email, flags=_re.I)
    header_email = _re.sub(r"(?<=[\w.+\-])#(?=[\w\-]+\.[a-z])", "@", header_email)
    header_email = _re.sub(r"(?<=[\w.+\-])\s+at\s+(?=[\w\-]+\.[a-z])", "@", header_email, flags=_re.I)

    email_m = _re.search(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[a-z]{2,}", header_email, _re.I)
    email = email_m.group(0).lower() if email_m else ""

    # ── Phone ──────────────────────────────────────────────────────────────────
    # Try in priority order; stop at the first confident match.
    _PHONE_PATTERNS = [
        # 1. Explicitly labelled: "Phone: +1 (555) 123-4567" / "Mobile: 07911 123456"
        r"(?:phone|tel(?:ephone)?|mobile|cell|ph|contact|whatsapp)\s*[:\-]?\s*"
        r"(\+?[\d][\d\s\.\-\(\)]{6,20}\d)",

        # 2. International with country code: +1-800-555-0199 / +44 20 7946 0958
        r"(\+\d{1,3}[\s\-\.]?\(?\d{1,4}\)?[\s\-\.]?\d{1,4}[\s\-\.]?\d{2,4}[\s\-\.]?\d{0,4})",

        # 3. North-American (NANP): (555) 123-4567 / 555-123-4567 / 555.123.4567
        r"(\(?\d{3}\)?[\s\.\-]{0,2}\d{3}[\s\.\-]\d{4})",

        # 4. European / other: runs of 8-15 digits with separators, no leading text
        r"(?<!\d)(\d{2,4}[\s\.\-]\d{2,4}[\s\.\-]\d{2,4}[\s\.\-]?\d{0,4})(?!\d)",
    ]

    phone = ""
    for pat in _PHONE_PATTERNS:
        m = _re.search(pat, header, _re.I)
        if m:
            raw = m.group(1)
            # Must contain at least 7 digits to be a real phone number
            digits = _re.sub(r"\D", "", raw)
            if len(digits) >= 7:
                phone = raw.strip()
                break

    # ── Name ───────────────────────────────────────────────────────────────────
    # Heuristic: first short line that contains no digits/@ and looks like a name
    first_name, last_name = "", ""
    for line in lines[:8]:
        if (
            len(line) < 50
            and not any(c in line for c in ["@", "http", "/", "|", "+", ","])
            and not _re.search(r"\d", line)
            and len(line.split()) in (1, 2, 3, 4)
            and line[0].isupper()
        ):
            parts = line.split()
            first_name = parts[0] if parts else ""
            last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
            break

    # ── Location ───────────────────────────────────────────────────────────────
    # Look for "City, State" or "City, Country" patterns in the header
    loc_m = _re.search(
        r"([A-Z][a-zA-Z\s]+,\s*(?:[A-Z]{2}|[A-Z][a-zA-Z\s]{2,20}))",
        header,
    )
    location = loc_m.group(0).strip() if loc_m else ""

    return ContactInfo(
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        location=location,
    )


@router.post("/extract", response_model=ExtractResponse)
async def extract_resume(file: UploadFile = File(...)) -> ExtractResponse:
    """
    Lightweight step: upload CV, extract text, return a suggested job search query
    and parsed contact info to pre-fill the user profile.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename required.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Upload a PDF or DOCX file.")

    unique_name = f"{uuid.uuid4()}{suffix}"
    file_path = _UPLOAD_DIR / unique_name
    file_path.write_bytes(await file.read())

    resume_text = _extract_text(file_path)
    resume_id = f"resume_{uuid.uuid4().hex[:12]}"
    _store_resume(resume_id, resume_text)

    return ExtractResponse(
        resume_id=resume_id,
        suggested_query=_infer_query_from_resume(resume_text),
        preview=resume_text[:200],
        contact=_extract_contact_info(resume_text),
    )


class RegisterFromCVResponse(BaseModel):
    resume_id: str
    suggested_query: str
    preview: str
    contact: ContactInfo
    # Auth fields
    created: bool
    email: str
    plain_password: str
    full_name: str
    access_token: str
    expires_in: int


@router.post("/register-from-cv", response_model=RegisterFromCVResponse)
async def register_from_cv(file: UploadFile = File(...)) -> RegisterFromCVResponse:
    """
    Single-trip endpoint for the auth screen:
    CV upload → text extract → contact parse → auto-register → JWT.
    Replaces the 3 sequential calls (extract + register + fetch-apps) with one.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename required.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Upload a PDF or DOCX file.")

    # 1. Save + parse CV (CPU-bound → run in thread so we don't block the loop)
    content = await file.read()

    def _parse():
        unique_name = f"{uuid.uuid4()}{suffix}"
        fp = _UPLOAD_DIR / unique_name
        fp.write_bytes(content)
        text = _extract_text(fp)
        rid  = f"resume_{uuid.uuid4().hex[:12]}"
        _store_resume(rid, text)
        return rid, text

    import asyncio as _aio
    resume_id, resume_text = await _aio.to_thread(_parse)

    # 2. Contact info + query (fast, keep in thread)
    contact = _extract_contact_info(resume_text)
    suggested_query = _infer_query_from_resume(resume_text)

    # 3. Auto-register (bcrypt hashing → thread)
    from career_copilot_ai.api.routers.auth import (
        _USERS, _save_users, _gen_password, _make_token, _pwd
    )

    email = (contact.email or "").lower().strip()
    if not email:
        raise HTTPException(status_code=422, detail="No email address found in CV. Add your email and retry.")

    def _register():
        existing = _USERS.get(email)
        if existing:
            token, ttl = _make_token(existing["id"], email)
            return dict(
                created=False, email=email, plain_password="",
                full_name=existing.get("full_name", ""),
                access_token=token, expires_in=ttl,
            )
        plain_pwd = _gen_password(contact.first_name or "", contact.last_name or "")
        pwd_hash  = _pwd.hash(plain_pwd)
        full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
        import uuid as _uuid, datetime as _dt
        user_id = f"usr_{_uuid.uuid4().hex[:12]}"
        _USERS[email] = {
            "id": user_id, "email": email, "full_name": full_name,
            "first_name": (contact.first_name or "").strip().capitalize(),
            "last_name":  (contact.last_name or "").strip(),
            "phone": contact.phone or "",
            "password_hash":  pwd_hash,
            "plain_password": plain_pwd,
            "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        }
        _save_users()
        token, ttl = _make_token(user_id, email)
        return dict(
            created=True, email=email, plain_password=plain_pwd,
            full_name=full_name, access_token=token, expires_in=ttl,
        )

    reg = await _aio.to_thread(_register)

    return RegisterFromCVResponse(
        resume_id=resume_id,
        suggested_query=suggested_query,
        preview=resume_text[:200],
        contact=contact,
        **reg,
    )


@router.get("/stream-jobs")
async def stream_jobs(
    resume_id: str,
    query: str = "",
    country: str = "United States",
    work_modes: str = "all",    # comma-sep: all | remote | onsite | hybrid
    job_types: str = "",        # comma-sep: full-time | contract | part-time | freelance | internship
    limit: int = 500,
) -> StreamingResponse:
    """
    SSE stream. Events: {"type":"job","job":{...}} | {"type":"done","total":N}

    Source routing:
    - country specified + work_modes includes onsite/all → run location-aware boards
    - work_modes includes remote → also run remote-only boards
    - country=All/empty → run all boards

    Query matching: at least one keyword must appear in title, OR ≥50% of keywords
    in the combined title+description+tags (less strict than before → more results).
    """
    import inspect as _inspect

    resume_text  = _load_resume(resume_id) or ""

    # Support comma-separated multi-query: "AI Engineer, ML Engineer, Data Scientist"
    raw_queries = [q.strip() for q in query.split(",") if q.strip()]
    if not raw_queries:
        raw_queries = [_infer_query_from_resume(resume_text)]
    search_query = raw_queries[0]   # primary (used for display / source routing)

    modes         = {m.strip().lower() for m in work_modes.split(",") if m.strip()}
    want_all      = not modes or "all" in modes
    want_remote   = want_all or "remote" in modes
    want_onsite   = want_all or "onsite" in modes or "hybrid" in modes
    is_global     = country.lower() in ("", "all")
    selected_types: set[str] = {t.strip().lower() for t in job_types.split(",") if t.strip()}

    # Build the source list once (outside generator, safe to reference in closure)
    _ALL_LOCATION_SRCS  = [
        "_search_indeed_rss",          # biggest general board
        "_search_dice",                # US tech-focused
        "_search_ziprecruiter",        # large US aggregator
        "_search_themuse",             # US + global
        "_search_greenhouse",          # top tech companies (Stripe, OpenAI…)
        "_search_lever",               # top tech companies (Netflix, Spotify…)
        "_search_arbeitnow",           # EU + remote
        "_search_adzuna",              # comprehensive (needs ADZUNA_APP_ID/KEY in .env)
        "_search_serpapi_google_jobs", # Google Jobs (needs SERPAPI_KEY in .env)
        "_search_usajobs",             # US federal jobs (no key)
        "_search_linkedin",            # LinkedIn public jobs (no auth)
        "_search_monster",             # Monster job listings
        # ── FANG / top-tier tech company career portals ──────────────────────
        "_search_google_careers",      # Google Careers API (no key)
        "_search_amazon_jobs",         # Amazon Jobs API (no key)
        "_search_apple_jobs",          # Apple Careers API (no key)
        "_search_microsoft_jobs",      # Microsoft Careers API (no key)
        "_search_meta_careers",        # Meta Careers GraphQL (no key)
        "_search_nvidia_jobs",         # NVIDIA Workday API (no key)
    ]
    _ALL_REMOTE_SRCS    = [
        "_search_remotive",
        "_search_remoteok",
        "_search_himalayas",
        "_search_weworkremotely",
        "_search_jobicy",              # remote-first
        "_search_aijobs_net",          # AI/ML specific
    ]
    # ── AI company career portals (always searched regardless of work mode) ──
    _AI_COMPANY_SRCS = [
        "_search_openai_jobs",         # OpenAI / ChatGPT — Greenhouse
        "_search_anthropic_jobs",      # Anthropic / Claude — Greenhouse
        "_search_deepmind_jobs",       # Google DeepMind — Greenhouse
        "_search_huggingface_jobs",    # Hugging Face — Greenhouse
        "_search_cohere_jobs",         # Cohere — Lever
        "_search_mistral_jobs",        # Mistral AI — Lever
        "_search_scale_ai_jobs",       # Scale AI — Greenhouse
        "_search_databricks_jobs",     # Databricks — Greenhouse
        "_search_perplexity_jobs",     # Perplexity AI — Greenhouse
        "_search_xai_jobs",            # xAI (Grok) — Greenhouse
        "_search_stability_jobs",      # Stability AI — Greenhouse
        "_search_elevenlabs_jobs",     # ElevenLabs — Greenhouse
        "_search_runway_jobs",         # Runway ML — Greenhouse
        "_search_midjourney_jobs",     # Midjourney — Greenhouse
    ]

    if is_global:
        src_names = _ALL_LOCATION_SRCS + _ALL_REMOTE_SRCS + _AI_COMPANY_SRCS
    else:
        src_names = []
        if want_onsite:
            src_names += _ALL_LOCATION_SRCS
        if want_remote:
            src_names += _ALL_REMOTE_SRCS
        if not src_names:           # fallback
            src_names = _ALL_LOCATION_SRCS + _ALL_REMOTE_SRCS
        src_names += _AI_COMPANY_SRCS   # AI companies always included

    async def generate() -> AsyncGenerator[str, None]:
        import httpx as _httpx

        searcher = JobSearchService()
        queue: asyncio.Queue = asyncio.Queue()

        # CV keywords are cheap (pure Python) — compute before launching searches
        cv_keywords = _extract_cv_keywords(resume_text) if resume_text else []

        # Queries used for scoring; updated in-place when expansion finishes
        scoring_queries: list[str] = list(raw_queries)

        _FAST_SRCS = frozenset([
            "_search_indeed_rss", "_search_dice",
            "_search_greenhouse", "_search_lever",
        ])

        async def _fetch(coro) -> None:
            try:
                jobs = await coro
                for j in jobs:
                    await queue.put(("job", j))
            except Exception:
                pass
            await queue.put(("done", None))

        async with _httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            # Cache signatures once
            sig_cache: dict[str, list[str]] = {
                name: list(_inspect.signature(getattr(searcher, name)).parameters.keys())
                for name in src_names
            }

            def _make_coro(name: str, q: str):
                fn = getattr(searcher, name)
                params = sig_cache[name]
                if "remote_ok" in params:
                    return fn(client, q, country, want_remote)
                if "country" in params:
                    return fn(client, q, country)
                return fn(client, q)

            # ── Launch ALL primary searches immediately — no waiting ──────────
            tasks: list[asyncio.Task] = [
                asyncio.create_task(_fetch(_make_coro(name, raw_queries[0])))
                for name in src_names
            ]
            total = len(tasks)

            # ── Expand queries in background while searches run ───────────────
            async def _expand_all() -> list[str]:
                expanded: list[str] = []
                for rq in raw_queries:
                    try:
                        nbrs = await asyncio.wait_for(
                            _expand_query_with_neighbors(rq), timeout=5.0
                        )
                    except Exception:
                        words = [w for w in rq.split() if len(w) >= 4]
                        nbrs = [rq] + words[:2]
                    expanded.extend(nbrs[:2])
                seen_q: set[str] = set()
                return [q for q in expanded if not (q in seen_q or seen_q.add(q))]  # type: ignore[func-returns-value]

            expansion_task = asyncio.create_task(_expand_all())

            done_count = sent_count = 0
            seen: set[str] = set()
            alt_launched = False

            while done_count < total and sent_count < limit:
                # When expansion finishes, fire alt-query tasks on fast sources
                if not alt_launched and expansion_task.done():
                    alt_launched = True
                    try:
                        expanded_qs = expansion_task.result()
                        scoring_queries[:] = expanded_qs
                        alt_qs = [q for q in expanded_qs if q != raw_queries[0]][:2]
                        for name in src_names:
                            if name in _FAST_SRCS:
                                for alt_q in alt_qs:
                                    tasks.append(asyncio.create_task(
                                        _fetch(_make_coro(name, alt_q))
                                    ))
                                    total += 1
                    except Exception:
                        pass

                try:
                    ev, data = await asyncio.wait_for(queue.get(), timeout=20.0)
                except asyncio.TimeoutError:
                    break

                if ev == "done":
                    done_count += 1
                    continue

                job: Job = data
                if not job.title:
                    continue

                if not any(_query_matches(job, rq) for rq in raw_queries):
                    continue

                if not is_global and not _passes_location_filter(job, country, modes):
                    continue

                if not want_all:
                    is_remote = job.remote or _is_worldwide_remote(job.location)
                    if "remote" in modes and "onsite" not in modes and "hybrid" not in modes:
                        if not is_remote:
                            continue
                    elif "onsite" in modes and "remote" not in modes and "hybrid" not in modes:
                        if is_remote:
                            continue

                if selected_types and not _type_matches(job.employment_type, selected_types):
                    continue

                key = f"{job.title.lower().strip()}|{job.company.lower().strip()}"
                if key in seen:
                    continue
                seen.add(key)

                rel = max(
                    (_relevance_score(job, q, cv_keywords) for q in scoring_queries[:3]),
                    default=0,
                )
                yield f"data: {json.dumps({'type': 'job', 'job': _job_dict(job, rel)})}\n\n"
                sent_count += 1

            for t in tasks:
                t.cancel()
            if not expansion_task.done():
                expansion_task.cancel()

        yield f"data: {json.dumps({'type': 'done', 'total': sent_count})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── helpers ───────────────────────────────────────────────────────────────────

# ── Stopwords ─────────────────────────────────────────────────────────────────
_STOP_WORDS = frozenset("""
a about above after again all am an and any are as at be because been before being
below between both but by can cannot could did do does doing down during each for
from further get go had has have having he her here hers herself him himself his how
i if in into is it its itself let me more most my myself no nor not of off on once
only or other our ours out over own same she should so some such than that the their
theirs them themselves then there these they this those through to too under until up
very was we were what when where which while who whom why will with would you your
yours yourself yourselves
""".split())

# ── Stemmer ───────────────────────────────────────────────────────────────────
_STEM_RULES: list[tuple[str, str, int]] = [
    # (suffix, replacement, min_stem_length) — longest first
    ("ization", "ize", 3), ("isation", "ise", 3), ("ational", "ate", 3),
    ("iveness", "",    4), ("fulness", "",    4), ("ousness", "",    4),
    ("ement",   "",    3), ("ation",   "",    4), ("ience",   "",    4),
    ("iance",   "",    4), ("ment",    "",    4), ("ness",    "",    4),
    ("ance",    "",    4), ("ence",    "",    4), ("tion",    "",    4),
    ("sion",    "",    4), ("ship",    "",    4),
    ("ing",     "",    4), ("ize",     "",    4), ("ise",     "",    4),
    ("ion",     "",    4), ("ive",     "",    4), ("ful",     "",    4),
    ("ous",     "",    4), ("al",      "",    4),
    ("er",      "",    4), ("or",      "",    4), ("ed",      "",    4),
    ("ly",      "",    4),
]

def _stem(word: str) -> str:
    """Strip common English derivational suffixes."""
    w = word.lower()
    if len(w) <= 3:
        return w
    for suffix, repl, min_len in _STEM_RULES:
        if w.endswith(suffix):
            candidate = w[: -len(suffix)] + repl
            if len(candidate) >= min_len:
                return candidate
    # Simple plural: "engineers" → "engineer" (only when consonant precedes s)
    if w.endswith("s") and not w.endswith("ss") and len(w) > 4 and w[-2] not in "aeiousy":
        return w[:-1]
    return w


# ── Synonym groups ─────────────────────────────────────────────────────────────
_SYN_GROUPS: list[frozenset[str]] = [
    frozenset(["ai", "artificial intelligence"]),
    frozenset(["ml", "machine learning"]),
    frozenset(["nlp", "natural language processing", "text analytics"]),
    frozenset(["llm", "large language model", "generative ai", "gen ai", "genai"]),
    frozenset(["dl", "deep learning", "neural network", "neural networks"]),
    frozenset(["cv", "computer vision"]),
    frozenset(["rl", "reinforcement learning"]),
    frozenset(["js", "javascript"]),
    frozenset(["ts", "typescript"]),
    frozenset(["py", "python"]),
    frozenset(["k8s", "kubernetes"]),
    frozenset(["aws", "amazon web services"]),
    frozenset(["gcp", "google cloud", "google cloud platform"]),
    frozenset(["azure", "microsoft azure"]),
    frozenset(["devops", "dev ops", "cicd", "ci cd", "continuous integration"]),
    frozenset(["ux", "user experience"]),
    frozenset(["ui", "user interface"]),
    frozenset(["api", "rest api", "restful", "rest"]),
    frozenset(["sql", "relational database", "rdbms"]),
    frozenset(["nosql", "non relational", "no sql", "document database"]),
    frozenset(["developer", "engineer", "programmer"]),
    frozenset(["senior", "sr"]),
    frozenset(["backend", "back end", "server side"]),
    frozenset(["frontend", "front end", "client side"]),
    frozenset(["fullstack", "full stack"]),
    frozenset(["data science", "data scientist"]),
    frozenset(["mlops", "ml engineer", "machine learning engineer"]),
    frozenset(["sap", "s4hana", "sap s4hana"]),
    frozenset(["software engineer", "software developer", "swe", "sde"]),
    frozenset(["product manager", "product management", "pm"]),
    frozenset(["data analyst", "business analyst", "bi analyst"]),
    frozenset(["c++", "cpp"]),
    frozenset(["c#", "csharp", "dotnet"]),
    frozenset([".net", "dotnet", "asp net", "aspnet"]),
]

_SYN_LOOKUP: dict[str, frozenset[str]] = {}
for _g in _SYN_GROUPS:
    for _t in _g:
        _SYN_LOOKUP[_t] = _g


def _get_synonyms(term: str) -> frozenset[str]:
    return _SYN_LOOKUP.get(term.lower(), frozenset([term.lower()]))


def _tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase tokens, preserving c++ and c#."""
    return re.findall(r"c\+\+|c#|\.net|[a-z][a-z0-9]*|[0-9]+", text.lower())


def _text_forms(text: str) -> frozenset[str]:
    """
    Index all canonical forms present in text:
      original tokens + stemmed tokens + consecutive bigrams.
    Enables stemmed and phrase matching in O(1).
    """
    tokens = _tokenize(text)
    forms: set[str] = set()
    for t in tokens:
        forms.add(t)
        forms.add(_stem(t))
    for i in range(len(tokens) - 1):
        forms.add(tokens[i] + " " + tokens[i + 1])
    return frozenset(forms)


def _term_in_forms(term: str, forms: frozenset[str]) -> bool:
    """Return True if term, any stem, or any synonym appears in precomputed forms."""
    candidates: set[str] = set()
    t = term.lower()
    candidates.add(t)
    candidates.add(_stem(t))
    for syn in _get_synonyms(t):
        candidates.add(syn)
        candidates.add(_stem(syn))
    return bool(candidates & forms)


def _extract_query_terms(query: str) -> list[str]:
    """
    Extract meaningful search terms from a query string.
    - Unigrams: tokens ≥ 2 chars, not stopwords  (allows 'AI', 'ML', 'UX' …)
    - Bigrams:  all adjacent pairs ≥ 2 chars each (phrase matching)
    """
    tokens = _tokenize(query)
    terms: list[str] = []
    for t in tokens:
        if len(t) >= 2 and t not in _STOP_WORDS:
            terms.append(t)
    for i in range(len(tokens) - 1):
        a, b = tokens[i], tokens[i + 1]
        if len(a) >= 2 and len(b) >= 2:
            terms.append(a + " " + b)
    return terms


def _extract_cv_keywords(cv_text: str, top_n: int = 40) -> list[str]:
    """Return the top-N most frequent meaningful unigrams + bigrams from a CV."""
    tokens = _tokenize(cv_text[:6000])
    freq: dict[str, int] = {}
    for i, t in enumerate(tokens):
        if len(t) >= 3 and t not in _STOP_WORDS:
            freq[t] = freq.get(t, 0) + 1
        if i + 1 < len(tokens):
            b = tokens[i + 1]
            if len(t) >= 3 and len(b) >= 3 and t not in _STOP_WORDS and b not in _STOP_WORDS:
                freq[t + " " + b] = freq.get(t + " " + b, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:top_n]]


async def _expand_query_with_neighbors(query: str) -> list[str]:
    """
    Use the local LLM (Ollama) to generate semantically related job search terms.
    The blocking OpenAI SDK call runs in a thread so it never stalls the event loop.
    Falls back to rule-based expansion if LLM is unavailable or slow.
    """
    def _call_llm() -> list[str]:
        from openai import OpenAI
        import json as _json, re as _re
        client = OpenAI(
            base_url=os.environ.get("AI_BASE_URL", "http://localhost:11434/v1"),
            api_key=os.environ.get("AI_API_KEY", "ollama"),
            timeout=4.0,
        )
        model = os.environ.get("AI_CHAT_MODEL", "llama3.2:3b")
        prompt = (
            f'Given the job search query "{query}", return exactly 4 alternative job title '
            f'search queries that are semantically related (nearest neighbors in job-title space). '
            f'Include roles that require similar skills. Return ONLY a JSON array of strings, '
            f'no explanation. Example: ["AI Engineer", "Machine Learning Engineer", "MLOps Engineer", "LLM Engineer"]'
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=120,
            temperature=0.3,
        )
        raw = resp.choices[0].message.content.strip()
        raw = _re.sub(r"^```(?:json)?\n?", "", raw)
        raw = _re.sub(r"\n?```$", "", raw)
        neighbors = _json.loads(raw)
        if isinstance(neighbors, list):
            return [query] + [str(n) for n in neighbors[:3]]
        return [query]

    try:
        return await asyncio.wait_for(asyncio.to_thread(_call_llm), timeout=5.0)
    except Exception:
        pass
    words = [w for w in query.split() if len(w) >= 4]
    return [query] + words[:2]


def _relevance_score(
    job: Job, query: str, cv_keywords: list[str] | None = None
) -> int:
    """
    0-100 relevance score using stemming, synonym expansion, and phrase matching.

    Per matched query term (unigrams + bigrams):
      +40  — appears in job title
      +20  — appears in job tags
      +8   — appears in description (first 600 chars)

    CV keyword bonus (up to 15 pts):
      Fraction of the CV's top keywords found anywhere in the job.
    """
    terms = _extract_query_terms(query)
    if not terms:
        return 50

    title_f = _text_forms(job.title)
    tag_f   = _text_forms(" ".join(job.tags))
    desc_f  = _text_forms(job.description[:600])

    score = 0
    for term in terms:
        if _term_in_forms(term, title_f):
            score += 40
        elif _term_in_forms(term, tag_f):
            score += 20
        elif _term_in_forms(term, desc_f):
            score += 8

    max_score = len(terms) * 40
    normalized = int(score * 100 / max_score) if max_score else 50
    normalized = min(100, normalized)

    if cv_keywords:
        full_f = _text_forms(
            job.title + " " + " ".join(job.tags) + " " + job.description[:1000]
        )
        hits = sum(1 for kw in cv_keywords if _term_in_forms(kw, full_f))
        cv_bonus = int(hits / len(cv_keywords) * 15)
        normalized = min(100, normalized + cv_bonus)

    return normalized


def _infer_query_from_resume(resume_text: str) -> str:
    """
    Detect the PRIMARY domain of the CV, then return all synonyms / related
    job-search terms for that domain so the search is broad and domain-aware.

    Logic:
      1. Score every domain by counting how many of its signal words appear in the CV.
      2. Pick the domain with the highest score.
      3. Return that domain's full set of search terms (comma-separated).
      4. Fallback to the first meaningful CV line if nothing scores.
    """

    # Each domain: (signal_words_to_detect, search_query_to_emit)
    DOMAINS: list[tuple[list[str], str]] = [
        # ── Artificial Intelligence / Machine Learning ─────────────────────────
        (
            [
                "machine learning", "deep learning", "neural network", "artificial intelligence",
                " ai ", "llm", "large language model", "generative ai", "gen ai", "genai",
                "nlp", "natural language processing", "computer vision", "reinforcement learning",
                "pytorch", "tensorflow", "transformers", "hugging face", "bert", "gpt",
                "scikit-learn", "sklearn", "xgboost", "lightgbm", "mlops", "model training",
                "fine-tun", "rag", "retrieval augmented", "langchain", "vector database",
                "embedding", "diffusion", "stable diffusion", "openai", "anthropic",
            ],
            "AI Engineer, Machine Learning Engineer, ML Engineer, Deep Learning Engineer, "
            "LLM Engineer, Generative AI Engineer, MLOps Engineer, AI Researcher, "
            "NLP Engineer, Computer Vision Engineer, Data Scientist",
        ),

        # ── Data Science / Analytics ───────────────────────────────────────────
        (
            [
                "data science", "data scientist", "statistical model", "hypothesis test",
                "a/b test", "regression", "classification", "pandas", "numpy", "matplotlib",
                "seaborn", "tableau", "power bi", "looker", "data visualization", "analytics",
                "business intelligence", "bi developer", "r programming", "statistics",
            ],
            "Data Scientist, Data Analyst, Analytics Engineer, Business Intelligence Developer, "
            "BI Analyst, Research Scientist, Quantitative Analyst, Statistical Analyst",
        ),

        # ── Data Engineering ──────────────────────────────────────────────────
        (
            [
                "data engineering", "data pipeline", "etl", "elt", "apache spark", "kafka",
                "airflow", "dbt", "data warehouse", "snowflake", "bigquery", "databricks",
                "hadoop", "hive", "flink", "data lake", "delta lake", "iceberg",
            ],
            "Data Engineer, Senior Data Engineer, ETL Developer, Analytics Engineer, "
            "Data Platform Engineer, Big Data Engineer, Databricks Engineer",
        ),

        # ── Cloud / DevOps / Platform ─────────────────────────────────────────
        (
            [
                "devops", "site reliability", "sre", "platform engineer", "infrastructure",
                "terraform", "ansible", "kubernetes", "k8s", "docker", "helm",
                "ci/cd", "jenkins", "github actions", "gitlab", "aws", "azure", "gcp",
                "cloud architect", "cloud engineer", "devsecops",
            ],
            "DevOps Engineer, Platform Engineer, Site Reliability Engineer, SRE, "
            "Cloud Engineer, Infrastructure Engineer, Cloud Architect, "
            "Kubernetes Engineer, AWS Engineer, Azure Engineer",
        ),

        # ── Backend / Full-Stack ──────────────────────────────────────────────
        (
            [
                "backend", "back-end", "api development", "microservices", "rest api",
                "graphql", "django", "flask", "fastapi", "spring boot", "node.js",
                "express", "ruby on rails", "laravel", "postgresql", "mysql", "mongodb",
                "software engineer", "software developer", "full stack", "fullstack",
            ],
            "Backend Engineer, Software Engineer, Full Stack Engineer, "
            "API Developer, Python Developer, Java Developer, Node.js Developer, "
            "Senior Software Engineer",
        ),

        # ── Frontend ──────────────────────────────────────────────────────────
        (
            [
                "frontend", "front-end", "react", "vue", "angular", "next.js", "nuxt",
                "typescript", "javascript", "html", "css", "tailwind", "ui developer",
                "ux engineer", "web developer",
            ],
            "Frontend Engineer, React Developer, Frontend Developer, UI Engineer, "
            "Web Developer, JavaScript Developer, TypeScript Developer, Full Stack Developer",
        ),

        # ── Cybersecurity ─────────────────────────────────────────────────────
        (
            [
                "cybersecurity", "security engineer", "penetration test", "pen test",
                "vulnerability", "soc analyst", "threat intel", "siem", "firewalls",
                "zero trust", "devsecops", "security operations", "incident response",
                "ethical hack", "ctf",
            ],
            "Security Engineer, Cybersecurity Engineer, SOC Analyst, "
            "Penetration Tester, Security Analyst, Information Security Engineer, "
            "Cloud Security Engineer",
        ),

        # ── SAP / ERP ─────────────────────────────────────────────────────────
        (
            [
                "sap", "s/4hana", "s4hana", "erp", "sap fico", "sap mm", "sap sd",
                "sap hana", "abap", "sap basis", "sap wm", "sap ewm", "sap crm",
                "sap bw", "sap bi", "successfactors", "ariba",
            ],
            "SAP Consultant, SAP Engineer, SAP Functional Consultant, SAP Technical Consultant, "
            "SAP FICO Consultant, SAP S/4HANA Consultant, ERP Consultant, SAP Architect",
        ),

        # ── Mobile ────────────────────────────────────────────────────────────
        (
            [
                "ios developer", "android developer", "swift", "kotlin", "flutter",
                "react native", "mobile developer", "xcode", "android studio",
            ],
            "Mobile Developer, iOS Developer, Android Developer, "
            "React Native Developer, Flutter Developer",
        ),
    ]

    text_lower = resume_text.lower()

    # Score each domain
    best_score = 0
    best_query = ""
    for signals, query in DOMAINS:
        score = sum(1 for kw in signals if kw in text_lower)
        if score > best_score:
            best_score = score
            best_query = query

    # Require at least 2 signal hits to trust the domain detection
    if best_score >= 2:
        return best_query

    # Fallback: first meaningful non-contact line (often the person's job title)
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    for line in lines[1:6]:
        if len(line) > 10 and not any(c in line for c in ["@", "+", "http", "/"]):
            return line[:80]
    return "Software Engineer, Senior Engineer, Technical Lead"


def _job_dict(job: Job, relevance: int = 0) -> dict:
    return {
        "id": job.id, "title": job.title, "company": job.company,
        "location": job.location, "employment_type": job.employment_type,
        "source": job.source, "apply_url": job.apply_url,
        "tags": job.tags, "remote": job.remote,
        "description_snippet": job.description[:300],
        "relevance": relevance,
    }


def _query_matches(job: Job, query: str) -> bool:
    """
    Gate filter — drops jobs that don't meet a minimum relevance bar.
    Uses stemming and synonym expansion.

    Passes if:
    - At least one unigram term matches the job title, OR
    - ≥35% of unigram terms match anywhere in the job.
    """
    if not query:
        return True
    terms = _extract_query_terms(query)
    unigrams = [t for t in terms if " " not in t]
    if not unigrams:
        return True

    title_f = _text_forms(job.title)
    full_f  = _text_forms(
        job.title + " " + job.description + " " + " ".join(job.tags)
    )

    if any(_term_in_forms(t, title_f) for t in unigrams):
        return True

    matched = sum(1 for t in unigrams if _term_in_forms(t, full_f))
    return matched >= max(1, len(unigrams) * 0.35)


_US_STATE_ABBRS = {
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA",
    "KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ",
    "NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT",
    "VA","WA","WV","WI","WY","DC",
}
_US_CITIES = {
    "new york","los angeles","chicago","houston","phoenix","philadelphia",
    "san antonio","san diego","dallas","san jose","austin","jacksonville",
    "fort worth","columbus","charlotte","san francisco","indianapolis","seattle",
    "denver","boston","nashville","portland","oklahoma city","las vegas",
    "memphis","louisville","baltimore","milwaukee","albuquerque","tucson",
    "fresno","sacramento","mesa","kansas city","atlanta","omaha","colorado springs",
    "raleigh","minneapolis","miami","new jersey","washington dc","silicon valley",
    "bay area","new england","pacific northwest",
}
_COUNTRY_TERMS: dict[str, list[str]] = {
    "united states": ["united states", "usa", "u.s.a", "u.s.", "america"],
    "united kingdom": ["united kingdom", "england", "britain", "scotland", "wales",
                       "london", "manchester", "birmingham", "leeds", "glasgow",
                       "sheffield", "edinburgh", "bristol", "liverpool"],
    "canada": ["canada", "toronto", "vancouver", "montreal", "calgary", "ottawa",
               "edmonton", "winnipeg", "quebec"],
    "australia": ["australia", "sydney", "melbourne", "brisbane", "perth", "adelaide"],
    "germany": ["germany", "deutschland", "berlin", "munich", "hamburg", "frankfurt",
                "cologne", "stuttgart", "düsseldorf"],
    "india": ["india", "bangalore", "bengaluru", "mumbai", "hyderabad", "delhi",
              "chennai", "pune", "kolkata"],
    "singapore": ["singapore"],
    "netherlands": ["netherlands", "holland", "amsterdam", "rotterdam", "the hague"],
    "france": ["france", "paris", "lyon", "marseille"],
    "ireland": ["ireland", "dublin", "cork", "galway"],
    "sweden": ["sweden", "stockholm", "gothenburg", "malmö"],
    "switzerland": ["switzerland", "zurich", "geneva", "basel"],
    "norway": ["norway", "oslo", "bergen"],
    "denmark": ["denmark", "copenhagen"],
    "poland": ["poland", "warsaw", "krakow"],
    "brazil": ["brazil", "brasil", "são paulo", "rio de janeiro", "belo horizonte",
               "brasília", "florianópolis", "porto alegre", "curitiba"],
    "mexico": ["mexico", "ciudad de méxico", "guadalajara", "monterrey"],
}


def _is_worldwide_remote(location: str) -> bool:
    """True if the location string indicates a truly worldwide/location-agnostic remote role."""
    loc = location.lower().strip()
    return (not loc or loc in ("remote", "worldwide", "anywhere", "global", "international")
            or loc.startswith("remote") and len(loc) < 12)


def _location_matches(job_location: str, country: str) -> bool:
    """True if job_location is in the given country (case-insensitive)."""
    loc = job_location.lower().strip()
    c   = country.lower().strip()

    # ── Non-US country lookup ─────────────────────────────────────────────────
    if c not in ("united states", "usa", "us"):
        terms = _COUNTRY_TERMS.get(c, [c])
        return any(t in loc for t in terms)

    # ── United States ─────────────────────────────────────────────────────────
    # 1. Explicit US terms ("usa", "united states", …)
    for term in _COUNTRY_TERMS.get("united states", []):
        if term in loc:
            return True

    # 2. Exclude locations that clearly belong to another country BEFORE
    #    applying state-abbreviation matching.
    #    e.g. "Mumbai, IN" → India (not Indiana)
    #         "Berlin, DE" → Germany (not Delaware)
    for other, terms in _COUNTRY_TERMS.items():
        if other == "united states":
            continue
        if any(t in loc for t in terms):
            return False  # belongs to a different country

    # 3. State abbreviation: "City, ST" pattern
    m = re.search(r",\s*([A-Z]{2})\b", job_location)
    if m and m.group(1) in _US_STATE_ABBRS:
        return True

    # 4. Major US cities
    if any(city in loc for city in _US_CITIES):
        return True

    return False


def _passes_location_filter(job: Job, country: str, modes: set[str]) -> bool:
    """
    Core location gate applied whenever a specific country is chosen.

    Rules:
    1. Truly worldwide remote (no location / 'Remote' / 'Worldwide') → always keep
       (these can be worked from any country, including USA)
    2. Job has a specific location that matches the country → keep
    3. Job has a specific location in a DIFFERENT country → reject
    """
    loc          = job.location.strip()
    is_worldwide = _is_worldwide_remote(loc)

    if is_worldwide:
        return True   # "Remote" / "" / "Worldwide" — keeps regardless of country

    # Has a specific location — check if it matches
    return _location_matches(loc, country)


def _type_matches(employment_type: str, selected: set[str]) -> bool:
    """True if the job's employment_type matches any of the selected types."""
    et = (employment_type or "").lower()
    _ALIASES = {
        "full-time": ["full", "permanent", "regular"],
        "part-time": ["part"],
        "contract": ["contract", "contractor"],
        "freelance": ["freelance", "consult", "independen"],
        "internship": ["intern"],
        "temporary": ["temp", "seasonal"],
    }
    for chosen in selected:
        aliases = _ALIASES.get(chosen, [chosen])
        if any(a in et for a in aliases):
            return True
    return False


