# CareerCopilot AI

**CareerCopilot AI** is an AI-powered career agent that helps candidates:
- extract structured data from **resume PDF/DOCX**
- compute an **ATS score** + explain weaknesses
- generate an **optimized resume** and **role-tailored cover letters**
- match candidates to jobs using **embeddings** and produce a **fit score**
- track applications and receive **email notifications** on status changes
- review outcomes in an **analytics dashboard**

This repository is structured as a production-ready monorepo with a FastAPI backend (PostgreSQL + Alembic + JWT), a React/TypeScript frontend, an AI orchestration layer, and Docker-based infrastructure.

> **Recruiter note:** This repo prioritizes workflow automation, matching/optimization quality, explainability, and maintainable architecture over brittle integrations.

## Key Features
- Resume ingestion (PDF/DOCX) → structured extraction
- ATS scoring engine:
  - keyword coverage
  - skill gap analysis
  - section completeness
  - quantified impact detection
- Resume optimizer + ATS before/after comparison
- Job search from configurable sources (compliant, no anti-bot bypass)
- Embedding-based resume↔job matching with weighted fit scoring
- Explainability: why a role matches and why the ATS score changed
- Tailored resume + tailored cover letter per job
- Application tracking:
  - application state transitions
  - application events timeline
- Notification service:
  - email notifications on status change
- Analytics dashboard:
  - ATS history
  - job match trends
  - application funnel metrics

## Architecture Overview
- **Backend:** FastAPI, Clean Architecture, service/repository layers, dependency injection
- **AI Layer:** LangGraph (or equivalent), RAG pipeline, provider abstraction for OpenAI-compatible models
- **Vector Search:** ChromaDB for embeddings + nearest-neighbor retrieval
- **Frontend:** React + TypeScript + Tailwind CSS + shadcn/ui
- **Auth:** JWT (OAuth-ready architecture)

See [architecture.md](architecture.md).

## Screenshots
Placeholders:
- Resume analysis / ATS dashboard (screenshot)
- Job matching (screenshot)
- Application tracker (screenshot)
- Analytics dashboard (screenshot)

## Local Development
### Prerequisites
- Docker + Docker Compose
- Node.js (for frontend) and Python 3.12 (if running outside containers)

### Start services
```bash
docker compose up --build
```

### API
OpenAPI docs:
- `http://localhost:8000/docs`

### Frontend
- `http://localhost:3000`

## Environment Variables
See `.env.example`.

## API Documentation
FastAPI OpenAPI is available at:
- `/docs` (Swagger UI)
- `/redoc` (ReDoc)

## Deployment
The repo includes:
- Dockerfiles
- Docker Compose for local parity
- GitHub Actions pipeline (to be added next)

## Future Roadmap
- Add additional job sources/providers (configured, compliant integrations)
- Improve resume extraction with higher recall section classifiers
- Personalization: user-specific keyword weighting and target job profiles
- Multi-model evaluation harness for scoring/optimization quality
