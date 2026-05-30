# TODO - CareerCopilot AI

## Step 1: Monorepo skeleton
- [ ] Create `career-copilot-ai/` with required top-level folders:
  - backend/, frontend/, docs/, infrastructure/, scripts/, tests/, docker/, .github/workflows/
- [ ] Add root files:
  - README.md, architecture.md, docker-compose.yml, .env.example

## Step 2: Backend (FastAPI) foundation
- [ ] Add `backend/` clean architecture scaffolding:
  - api/, services/, repositories/, domain/, core/, ai/, vector/
- [ ] Add configuration, logging, error handling, DI wiring
- [ ] Add JWT auth module + OAuth-ready abstractions
- [ ] Add SQLAlchemy models + Alembic setup

## Step 3: Database schema + migrations
- [ ] Implement normalized PostgreSQL tables:
  - users, resumes, resume_versions, skills, experiences, projects, certifications
  - jobs, companies, job_matches
  - applications, application_events
  - notifications, user_preferences
- [ ] Generate initial Alembic migration(s)

## Step 4: Resume ingestion + parsing
- [ ] Implement PDF/DOCX text extraction
- [ ] Implement agent-based extraction into structured resume schema
- [ ] Persist parsed results and compute preliminary ATS data

## Step 5: ATS engine + explainability
- [ ] Implement ATS scoring:
  - keyword coverage, skill gap analysis, section completeness, quantified impact detection
- [ ] Implement ATS explanation (“weaknesses”)

## Step 6: Resume optimizer
- [ ] Implement resume optimization pipeline
  - bullet rewriting / achievement enhancement / keyword recommendations
- [ ] Compare ATS score before/after and persist resume_versions

## Step 7: Job search + embeddings matching
- [ ] Implement job source abstraction (configurable, compliant)
- [ ] Implement embeddings indexing + cosine similarity
- [ ] Implement job match scoring + explanations
- [ ] Persist job_matches and tailored resume/cover letter outputs

## Step 8: Application tracking + notifications
- [ ] Implement applications workflow module
- [ ] Implement application_events recording
- [ ] Implement notification service abstraction + email provider
- [ ] Add API endpoints for notifications + dashboard data

## Step 9: Analytics dashboard API
- [ ] Add `/dashboard` aggregations
  - ATS history, funnel metrics, fit score distribution, keyword trends

## Step 10: Frontend (React + TS)
- [ ] Create frontend app scaffolding
- [ ] Implement auth UI (login)
- [ ] Implement resume upload + analyze
- [ ] Implement ATS dashboard, job recommendations, resume comparison
- [ ] Implement application tracker + analytics dashboard
- [ ] Add typed API client + auth token handling

## Step 11: Infrastructure
- [ ] Add Dockerfiles for backend/frontend
- [ ] Add Docker Compose for local dev (Postgres + app services)
- [ ] Add GitHub Actions workflow (lint/typecheck/test/build)

## Step 12: Docs + recruiter readiness
- [ ] Update README with:
  - overview, architecture diagram, feature list
  - install/run, deployment, API docs, screenshots placeholders, roadmap
- [ ] Update architecture.md with diagrams + key sequences

## Step 13: Testing
- [ ] Backend: pytest unit + integration tests
- [ ] Frontend: basic component tests (RTL) and API mocking

## Step 14: Verification
- [ ] Run:
  - docker compose up --build
  - migrations + basic endpoint smoke tests
- [ ] Ensure API docs are reachable via OpenAPI
