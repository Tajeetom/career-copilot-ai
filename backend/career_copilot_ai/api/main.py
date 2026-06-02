from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from career_copilot_ai.api.routers.auth import router as auth_router
from career_copilot_ai.api.routers.resume import router as resume_router
from career_copilot_ai.api.routers.jobs import router as jobs_router
from career_copilot_ai.api.routers.applications import router as applications_router, send_daily_summary
from career_copilot_ai.api.routers.notifications import router as notifications_router
from career_copilot_ai.api.routers.dashboard import router as dashboard_router
from career_copilot_ai.api.routers.pipeline import router as pipeline_router
from career_copilot_ai.core.config import settings


def _start_scheduler():
    try:
        from apscheduler.schedulers.background import BackgroundScheduler

        scheduler = BackgroundScheduler()

        def _daily_job():
            # Send to the configured SMTP username (the account sending emails)
            email = settings.smtp_username or ""
            if email:
                send_daily_summary(to_email=email)

        # Fire every day at 06:00 UTC
        scheduler.add_job(_daily_job, "cron", hour=6, minute=0, id="daily_summary")
        scheduler.start()
        return scheduler
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("APScheduler not started: %s", exc)
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = _start_scheduler()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    app = FastAPI(
        title="CareerCopilot AI",
        version="0.1.0",
        description="AI-powered career agent: resume ATS scoring, optimization, job matching, tracking, and analytics.",
        lifespan=lifespan,
    )

    app.settings = {"max_upload_limit": 10 * 1024 * 1024}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://localhost:3001", "http://localhost:3002", "http://127.0.0.1:3000", "http://127.0.0.1:3001", "http://127.0.0.1:3002"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", tags=["system"])
    def healthz() -> dict:
        return {"status": "ok"}

    app.include_router(auth_router,          prefix="/auth",          tags=["auth"])
    app.include_router(resume_router,        prefix="/resume",        tags=["resume"])
    app.include_router(jobs_router,          prefix="/jobs",          tags=["jobs"])
    app.include_router(applications_router,  prefix="/applications",  tags=["applications"])
    app.include_router(notifications_router, prefix="/notifications",  tags=["notifications"])
    app.include_router(dashboard_router,     prefix="/dashboard",     tags=["dashboard"])
    app.include_router(pipeline_router,      prefix="/pipeline",      tags=["pipeline"])

    return app


app = create_app()
