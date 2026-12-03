"""Draft endpoints. Logic lives in services/ and core/."""

from fastapi import APIRouter, Request

from models.documents import DraftCheck, DraftRequest, DraftResponse, DraftReview, ValidateRequest
from services.ai_service import LLM, LLMError
from services.document_service import generate_draft, review_draft, validate_draft

router = APIRouter(prefix="/api")


def _llm(request: Request) -> LLM:
    llm = request.app.state.llm
    if llm is None:
        raise LLMError("llm_not_configured")
    return llm


@router.post("/draft")
def draft(body: DraftRequest, request: Request) -> DraftResponse:
    return generate_draft(_llm(request), body)


@router.post("/review")
def review(body: ValidateRequest, request: Request) -> DraftReview:
    """A new AI review of the user's current draft; the draft is not changed."""
    return review_draft(_llm(request), body)


@router.post("/validate")
def validate(body: ValidateRequest) -> DraftCheck:
    return validate_draft(body)
