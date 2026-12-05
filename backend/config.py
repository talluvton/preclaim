"""Application settings loaded from environment variables.

Secrets are read from the environment only (e.g. via ``uv run --env-file .env``)
and are never logged or included in ``repr``.
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

DEFAULT_MODEL = "claude-sonnet-5-5"
# Model call settings: code decisions, not environment variables. The frontend's request
# time limits (frontend/src/services/api.ts) allow for these.
LLM_MAX_TOKENS = 8000
LLM_TIMEOUT_SECONDS = 90.0  # per attempt
LLM_MAX_RETRIES = 2  # SDK retries: connection errors, timeouts, 408, 409, 429 and 5xx
DEFAULT_CORS_ORIGINS = ("http://localhost:3000",)
DEFAULT_LOG_LEVEL = "INFO"


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None = field(default=None, repr=False)
    model: str = DEFAULT_MODEL
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    log_level: str = DEFAULT_LOG_LEVEL


def _parse_origins(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    return origins or DEFAULT_CORS_ORIGINS


def _parse_log_level(raw: str | None) -> str:
    level = (raw or DEFAULT_LOG_LEVEL).strip().upper()
    if level not in logging.getLevelNamesMapping():
        raise ValueError(f"Invalid LOG_LEVEL: {raw!r}")
    return level


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build settings from the given mapping (defaults to ``os.environ``)."""
    source = os.environ if env is None else env
    return Settings(
        anthropic_api_key=(source.get("ANTHROPIC_API_KEY") or "").strip() or None,
        model=(source.get("PRECLAIM_MODEL") or "").strip() or DEFAULT_MODEL,
        cors_origins=_parse_origins(source.get("CORS_ORIGINS")),
        log_level=_parse_log_level(source.get("LOG_LEVEL")),
    )
