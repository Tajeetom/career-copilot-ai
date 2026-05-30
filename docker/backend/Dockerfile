FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System deps for PDF/DOCX extraction
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency manifests
COPY backend/pyproject.toml backend/poetry.lock* /app/backend/

WORKDIR /app/backend

# Install dependencies (use poetry if lock exists; fallback to pip)
RUN if [ -f poetry.lock ]; then \
      pip install --no-cache-dir poetry && poetry config virtualenvs.create false && poetry install --no-interaction --no-ansi; \
    else \
      pip install --no-cache-dir -r requirements.txt; \
    fi

# Copy source
COPY backend /app/backend

WORKDIR /app/backend

EXPOSE 8000

CMD ["uvicorn", "career_copilot_ai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
