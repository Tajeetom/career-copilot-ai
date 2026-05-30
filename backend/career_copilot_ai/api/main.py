from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from career_copilot_ai.api.routers.auth import router as auth_router
from career_copilot_ai.api.routers.resume import router as resume_router
from career_copilot_ai.api.routers.jobs import router as jobs_router
from career_copilot_ai.api.routers.applications import router as applications_router
from career_copilot_ai.api.routers.notifications import router as notifications_router
from career_copilot_ai.api.routers.dashboard import router as dashboard_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="CareerCopilot AI",
        version="0.1.0",
        description="AI-powered career agent: resume ATS scoring, optimization, job matching, tracking, and analytics.",
    )

    # CORS (configurable via environment variables in a later step)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health
    @app.get("/healthz", tags=["system"])
    def healthz() -> dict:
        return {"status": "ok"}

    # Routers
    app.include_router(auth_router, prefix="/auth", tags=["auth"])
    app.include_router(resume_router, prefix="/resume", tags=["resume"])
    app.include_router(jobs_router, prefix="/jobs", tags=["jobs"])
    app.include_router(applications_router, prefix="/applications", tags=["applications"])
    app.include_router(notifications_router, prefix="/notifications", tags=["notifications"])
    app.include_router(dashboard_router, prefix="/dashboard", tags=["dashboard"])

    return app


app = create_app()
