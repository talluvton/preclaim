"""Interview endpoints. Logic lives in services/ and core/."""

from fastapi import APIRouter, Request

from models.chat import ChatRequest, ChatResponse
from services.ai_service import LLMError, run_turn

router = APIRouter(prefix="/api")


@router.get("/health")
def health(request: Request) -> dict:
    return {"status": "ok", "llm_configured": request.app.state.llm is not None}


@router.post("/chat")
def chat(body: ChatRequest, request: Request) -> ChatResponse:
    llm = request.app.state.llm
    if llm is None:
        raise LLMError("llm_not_configured")
    return run_turn(llm, body)
