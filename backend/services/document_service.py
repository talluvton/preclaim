"""Draft generation and quality control.

Flow: gate (Python) -> draft (LLM) -> checks (Python) + review (LLM) -> at most
one repair -> checks + final review. Never more. The checks and the review are
quality checks of the draft, not legal verification. Logs contain only counts
and flags.
"""

import logging
from decimal import Decimal

from core.validation import CAP_AMOUNT, check_cap, check_draft, format_ils, validated_amount
from models.chat import CapInfo, ChatMessage
from models.documents import (
    ClaimDraft,
    DraftCheck,
    DraftIssue,
    DraftRequest,
    DraftResponse,
    DraftReview,
    ValidateRequest,
)
from services.ai_service import LLM, load_prompt

logger = logging.getLogger(__name__)

_GATE_ERRORS: dict[str, str] = {
    "draft_amount_required": (
        "כדי ליצור טיוטה מלאה נדרש סכום תביעה. אפשר לציין את הסכום בשיחה, או לבקש טיוטה חלקית."
    ),
    "draft_cap_not_acknowledged": (
        "סכום התביעה גבוה מתקרת התביעות הקטנות. לפני יצירת הטיוטה יש לעדכן את הסכום "
        "או לאשר המשך עם הסכום הנוכחי."
    ),
}


class DraftGateError(Exception):
    """The draft cannot be created yet; the user must act first."""

    status_code = 409

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.message_he = _GATE_ERRORS[code]


def generate_draft(llm: LLM, request: DraftRequest) -> DraftResponse:
    user_messages = [m.content for m in request.messages if m.role == "user"]
    amount, cap = _gate(request, user_messages)

    context = draft_context(amount, cap, request.incomplete)
    conversation = _conversation(request.messages)
    draft_system = load_prompt("draft", draft_context=context)
    review_system = load_prompt("review", draft_context=context, review_mode="generated")

    draft = llm.parse(draft_system, [_input(conversation)], ClaimDraft)
    check = check_draft(draft, amount, cap, user_messages)
    review = llm.parse(review_system, [_input(conversation, draft)], DraftReview)

    repaired = False
    if _has_blocking(check.issues + review.issues):
        issues = check.issues + review.issues
        draft = llm.parse(draft_system, [_input(conversation, draft, issues)], ClaimDraft)
        check = check_draft(draft, amount, cap, user_messages)
        review = llm.parse(review_system, [_input(conversation, draft)], DraftReview)
        repaired = True

    passed = not _has_blocking(check.issues + review.issues)
    logger.info(
        "Draft: messages=%d incomplete_requested=%s complete=%s missing=%d check_issues=%d "
        "review_issues=%d repaired=%s passed=%s",
        len(request.messages),
        request.incomplete,
        check.complete,
        len(check.missing),
        len(check.issues),
        len(review.issues),
        repaired,
        passed,
    )
    return DraftResponse(
        draft=draft, check=check, review_issues=review.issues, passed=passed, repaired=repaired
    )


def review_draft(llm: LLM, request: ValidateRequest) -> DraftReview:
    """A new AI review of the user's current (edited) draft, at the user's explicit request.

    One review call with the existing review prompt. For an edited draft it uses the
    "edited" mode (details the user may have added are warnings to verify, contradictions
    stay blocking); an unedited draft gets the strict "generated" mode. The draft is never
    repaired or changed here.
    """
    user_messages = [m.content for m in request.messages if m.role == "user"]
    amount = validated_amount(request.claim_amount, user_messages)
    cap = check_cap(amount, request.cap_ack_amount)
    context = draft_context(amount, cap, request.incomplete)
    mode = "edited" if request.edited else "generated"
    system = load_prompt("review", draft_context=context, review_mode=mode)
    review = llm.parse(
        system, [_input(_conversation(request.messages), request.draft)], DraftReview
    )
    logger.info(
        "Review: messages=%d issues=%d blocking=%s",
        len(request.messages),
        len(review.issues),
        _has_blocking(review.issues),
    )
    return review


def validate_draft(request: ValidateRequest) -> DraftCheck:
    """Deterministic checks only (e.g. after the user edits the draft). No LLM call."""
    user_messages = [m.content for m in request.messages if m.role == "user"]
    amount = validated_amount(request.claim_amount, user_messages)
    return check_draft(
        request.draft, amount, check_cap(amount, request.cap_ack_amount), user_messages
    )


def draft_context(amount: Decimal | None, cap: CapInfo, incomplete: bool) -> str:
    """Application facts for the draft and review prompts. Validated values only."""
    if amount is None:
        lines = [
            "- Claim amount: not provided. Do not invent one; in the requested relief write "
            "the placeholder `[להשלים: סכום התביעה]`."
        ]
    else:
        lines = [f"- Claim amount: {format_ils(amount)}. This is the only claim amount."]
    if cap.status == "exceeds":
        lines.append(
            f"- The claim amount exceeds the small claims cap of {format_ils(CAP_AMOUNT)}. "
            "The user chose to continue with it; keep the amount unchanged."
        )
    if incomplete:
        lines.append(
            "- The user explicitly asked for an incomplete draft before the interview was "
            "finished. Mark every missing detail with a placeholder."
        )
    return "\n".join(lines)


def _gate(request: DraftRequest, user_messages: list[str]) -> tuple[Decimal | None, CapInfo]:
    """The backend re-checks the amount and the cap; client state is not proof."""
    amount = validated_amount(request.claim_amount, user_messages)
    if amount is None and not request.incomplete:
        raise DraftGateError("draft_amount_required")
    cap = check_cap(amount, request.cap_ack_amount)
    if cap.status == "exceeds" and not cap.acknowledged:
        raise DraftGateError("draft_cap_not_acknowledged")
    return amount, cap


def _has_blocking(issues: list[DraftIssue]) -> bool:
    return any(issue.severity == "blocking" for issue in issues)


def _conversation(messages: list[ChatMessage]) -> str:
    labels = {"user": "User", "assistant": "Interviewer"}
    turns = "\n\n".join(f"{labels[m.role]}: {m.content}" for m in messages)
    return f"<conversation>\n{turns}\n</conversation>"


def _input(
    conversation: str, draft: ClaimDraft | None = None, issues: list[DraftIssue] | None = None
) -> ChatMessage:
    """One user message with the data for a draft, review or repair call."""
    parts = [conversation]
    if draft is not None:
        tag = "previous_draft" if issues is not None else "draft"
        parts.append(f"<{tag}>\n{draft.model_dump_json(indent=2)}\n</{tag}>")
    if issues is not None:
        listed = "\n".join(f"- [{i.severity}] {i.section}: {i.message}" for i in issues)
        parts.append(f"<issues>\n{listed}\n</issues>")
    # Built by the application, so the per-message length limit for user input does not apply.
    return ChatMessage.model_construct(role="user", content="\n\n".join(parts))
