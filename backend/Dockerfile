# PreClaim backend: FastAPI served by Uvicorn, dependencies from the committed uv.lock.
# Secrets are never part of the image: ANTHROPIC_API_KEY is passed at runtime
# (compose.yaml reads backend/.env).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Production dependencies only, exactly as locked; cached until the lock file changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# The application with its runtime assets: prompts, court data, the form template and fonts.
COPY . .

RUN useradd --system --no-create-home preclaim
USER preclaim

EXPOSE 8000
CMD ["uvicorn", "main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
