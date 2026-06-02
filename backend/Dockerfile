FROM python:3.12-slim

WORKDIR /app

# System deps for bcrypt / playwright / pymupdf
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libffi-dev libssl-dev build-essential curl \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN pip install --no-cache-dir poetry==1.8.3

COPY pyproject.toml poetry.lock* ./
RUN poetry config virtualenvs.create false \
    && poetry install --no-interaction --no-ansi --no-root

# Copy source
COPY . .

# Create upload dir (persisted via Railway volume)
RUN mkdir -p /tmp/career_copilot_uploads/texts

EXPOSE 8080

# Multiple workers for horizontal scale; tune with WORKERS env var
CMD uvicorn career_copilot_ai.api.main:app \
    --host 0.0.0.0 \
    --port 8080 \
    --workers ${WORKERS:-2} \
    --log-level ${LOG_LEVEL:-info}
