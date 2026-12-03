"""Draft endpoints. Logic lives in services/ and core/."""

from fastapi import APIRouter, Request

from models.documents import DraftCheck, DraftRequest, DraftResponse, ValidateRequest
from services.ai_service import LLMError
from services.document_service import generate_draft, validate_draft

router = APIRouter(prefix="/api")


@router.post("/draft")
def draft(body: DraftRequest, request: Request) -> DraftResponse:
    llm = request.app.state.llm
    if llm is None:
        raise LLMError("llm_not_configured")
    return generate_draft(llm, body)


@router.post("/validate")
def validate(body: ValidateRequest) -> DraftCheck:
    return validate_draft(body)
