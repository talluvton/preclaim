"""Draft endpoints. Logic lives in services/ and core/."""

from fastapi import APIRouter, Request, Response

from models.documents import (
    DraftCheck,
    DraftRequest,
    DraftResponse,
    DraftReview,
    ExportRequest,
    ValidateRequest,
)
from services.ai_service import LLM, LLMError
from services.document_service import export_pdf, generate_draft, review_draft, validate_draft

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


@router.post("/export/pdf", response_class=Response)
def export(body: ExportRequest) -> Response:
    """The current draft as the filled official form, built in memory. No LLM call."""
    return Response(
        export_pdf(body),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="statement-of-claim.pdf"'},
    )
