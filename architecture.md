# CareerCopilot AI — Architecture

This document describes the high-level architecture of **CareerCopilot AI**, focusing on:
- preparation (resume ingestion & normalization)
- matching (job search + embedding similarity)
- optimization (ATS scoring + resume/cover letter generation)
- tracking & workflow automation (applications + notifications)
- explainability (why scores changed / why jobs were recommended)

## System Context

```mermaid
flowchart LR
  User -->|Resume PDF/DOCX| Web[Frontend]
  Web --> API[FastAPI Backend]
  API --> DB[(PostgreSQL)]
  API --> Vec[(ChromaDB)]
  API --> AI[AI Orchestration (LangGraph)]
  AI --> Provider[OpenAI-compatible Providers]
  API --> Jobs[Job Source Providers (configurable)]
  API --> Email[Email Notification Provider]
  API --> Dash[Agg. for /dashboard]
```

## Backend Clean Architecture (Recommended Layout)

- **api/**: REST routes (FastAPI routers)
- **services/**: business logic orchestration (use-cases)
- **repositories/**: persistence (SQLAlchemy repositories)
- **domain/**: typed entities & DTOs
- **core/**: configuration, logging, auth (JWT), dependency wiring
- **ai/**: agent orchestration, RAG pipelines, provider abstraction
- **vector/**: ChromaDB operations (index/query)

## Agent / Workflow Orchestration

A LangGraph-style orchestration layer will coordinate multi-step tasks such as:
1. Resume ingestion → extraction
2. Structured extraction → normalization → entity persistence
3. ATS scoring → explanation generation
4. Optimization plan → optimized resume generation
5. Job search → candidate/job embedding matching
6. Fit scoring + explanations → tailored resume/cover letter
7. Application events → notifications → analytics updates

## RAG (Resume ↔ Requirements)

RAG will be used to:
- retrieve relevant resume passages
- retrieve relevant job requirement phrases
- generate explanations using evidence (stored extraction + matched evidence)

## Vector Search (Embeddings)

ChromaDB stores:
- job embeddings + metadata
- resume profile embedding
- optional chunk embeddings for evidence lookup

Similarity is computed via cosine similarity and combined with weighted rules.

## Explainability

The system returns machine-readable explanations:
- ATS weaknesses:
  - missing sections
  - low keyword/skill coverage
  - missing quantified impact
- ATS changes:
  - delta contributions by factor
- Job match explanations:
  - evidence-backed alignment between extracted skills/projects and role requirements

## Compliance Note

Job opportunity ingestion is designed around:
- configurable/compliant sources (APIs, RSS, user-provided feeds)
- no brittle website automation
- no bypassing of anti-bot protections

This keeps the project recruiter-ready and legally safer for future deployments.
