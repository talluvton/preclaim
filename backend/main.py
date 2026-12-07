"""FastAPI application.

Run from backend/:  uv run --env-file .env uvicorn main:create_app --factory --reload
"""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import Settings, load_settings
from routes.chat import router as chat_router
from routes.documents import router as documents_router
from services.ai_service import LLM, AnthropicLLM, LLMError
from services.document_service import DraftGateError

logger = logging.getLogger(__name__)


async def _error_handler(_: Request, error: Exception) -> JSONResponse:
    """Expected errors with a code and a Hebrew message for the user."""
    assert isinstance(error, LLMError | DraftGateError)
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "message_he": error.message_he},
    )


def create_app(settings: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    """Build the app. Tests pass a fake ``llm``; otherwise one is created from settings."""
    settings = settings or load_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # The SDK and its HTTP client log request bodies (conversation text) at DEBUG, and the
    # tool runner logs a failed tool call with a traceback that quotes the tool input.
    level = max(logging.INFO, logging.getLevelNamesMapping()[settings.log_level])
    for name in ("anthropic", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(level)
    logging.getLogger("anthropic.lib.tools._beta_runner").setLevel(logging.CRITICAL)

    if llm is None and settings.anthropic_api_key:
        llm = AnthropicLLM(api_key=settings.anthropic_api_key, model=settings.model)

    app = FastAPI(title="PreClaim API", version="0.1.0")
    app.state.llm = llm
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.add_exception_handler(LLMError, _error_handler)
    app.add_exception_handler(DraftGateError, _error_handler)
    app.include_router(chat_router)
    app.include_router(documents_router)

    if llm is None:
        logger.error("ANTHROPIC_API_KEY is not set; LLM features will be unavailable.")
    logger.info("PreClaim API started (model=%s)", settings.model)
    return app
