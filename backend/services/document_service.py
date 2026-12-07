"""Draft generation and quality control.

Flow: gate (Python) -> draft (LLM) -> checks (Python) + review (LLM) -> at most
one repair -> checks + final review. Never more. The checks and the review are
quality checks of the draft, not legal verification. Logs contain only counts
and flags.
"""

import logging
from decimal import Decimal

from models.chat import CapInfo, ChatMessage
from models.documents import (
    ClaimDraft,
    DraftCheck,
    DraftIssue,
    DraftRequest,
    DraftResponse,
    DraftReview,
    ExportRequest,
    ValidateRequest,
)
from services.ai_service import LLM, load_prompt
from services.pdf_service import render_claim_pdf, signature_text
from services.validation import (
    CAP_AMOUNT,
    NARRATIVE_TITLES_HE,
    check_cap,
    check_draft,
    format_ils,
    validated_amount,
)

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
    user_messages, amount, cap = _gate(request)

    context = draft_context(amount, cap, request.incomplete)
    conversation = _conversation(request.messages)
    draft_system = load_prompt("draft", draft_context=context)
    review_system = load_prompt("review", draft_context=context, review_mode="generated")

    draft = llm.parse(draft_system, [_input(conversation)], ClaimDraft)
    check = check_draft(draft, amount, cap, user_messages)
    review = llm.parse(review_system, [_input(conversation, draft)], DraftReview)

    repaired = False
    if _has_blocking(check.issues + review.issues):
        # The blocking issues, and the review's warnings about the application's own text,
        # which the repair fixes only where the conversation allows: no extra call. The
        # checks' warnings (an email the user did not give, a court name not in the data)
        # cannot be fixed without inventing something; they stay for the user.
        issues = [i for i in check.issues if i.severity == "blocking"] + review.issues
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
    _, amount, cap = _amount_and_cap(request)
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
    user_messages, amount, cap = _amount_and_cap(request)
    return check_draft(request.draft, amount, cap, user_messages)


def export_pdf(request: ExportRequest) -> bytes:
    """The current draft as the filled official form. No LLM call.

    The form shows the amount the draft was created with (`draft_amount`), so that the
    document stays consistent with its own text; the checks use the conversation's
    current amount, so a draft that no longer matches it is reported. Both amounts are
    re-checked against the user's messages, and neither is ever changed.
    """
    user_messages, amount, cap = _amount_and_cap(request)
    draft_amount = validated_amount(request.draft_amount, user_messages)
    check = check_draft(request.draft, amount, cap, user_messages)

    notes = []
    if draft_amount != amount:
        notes.append(
            f"סכום התביעה בשיחה ({_ils_or_unset(amount)}) שונה מהסכום שבטיוטה "
            f"({_ils_or_unset(draft_amount)}). יש ליצור טיוטה חדשה כדי לעדכן אותה."
        )
    signature = signature_text(request.draft) if request.sign else None
    if request.sign and signature is None:
        notes.append(
            "החתימה הטקסטואלית לא נוספה: שם התובע/ת הראשון/ה או מספר הזיהוי חסרים, "
            "או ארוכים מדי למקום החתימה."
        )
    notice = pdf_notice(
        check,
        request.review_issues,
        over_cap=check_cap(draft_amount).status == "exceeds",
        conversation_changed=request.conversation_changed,
        notes=notes,
    )
    pdf = render_claim_pdf(request.draft, draft_amount, notice, signature)
    logger.info(
        "PDF export: complete=%s missing=%d issues=%d review=%s signed=%s notice=%s",
        check.complete,
        len(check.missing),
        len(check.issues),
        request.review_issues is not None,
        signature is not None,
        any(items for _, items in notice),
    )
    return pdf


SECTION_TITLES_HE = {
    "title": "כותרת",
    "parties": "פרטי הצדדים",
    **NARRATIVE_TITLES_HE,
    "appendices": "רשימת מסמכים",
    "witnesses": "רשימת עדים",
    "court": "בחירת בית המשפט",
    "proceedings": "שאלות נוספות ואופן ניהול המשפט",
}


def pdf_notice(
    check: DraftCheck,
    review_issues: list[DraftIssue] | None,
    *,
    over_cap: bool,
    conversation_changed: bool,
    notes: list[str] | None = None,
) -> list[tuple[str, list[str]]]:
    """The notice page: the draft's status, missing details, and the current findings of
    both checks (blocking and warnings), each listed once. `review_issues` is None when no
    AI review is current for this text, so no stale finding is ever listed."""
    findings: dict[str, DraftIssue] = {}
    for issue in sorted(
        check.issues + (review_issues or []), key=lambda i: i.severity != "blocking"
    ):
        findings.setdefault(issue.message, issue)  # identical messages once, blocking first

    status = []
    if review_issues is None:
        status.append("בדיקות האיכות לא הורצו במלואן על הגרסה הנוכחית של הטיוטה.")
    if not check.complete:
        status.append("פרטים להשלמה: יש להשלים את הפרטים המסומנים בטיוטה.")
    if _has_blocking(list(findings.values())):
        status.append("בבדיקת האיכות נמצאו נושאים שלא נפתרו.")
    if over_cap:
        status.append(f"סכום התביעה עולה על תקרת התביעות הקטנות ({format_ils(CAP_AMOUNT)}).")
    if conversation_changed:
        status.append("ייתכן שהטיוטה אינה משקפת את עדכוני השיחה האחרונים.")
    status += notes or []

    def listed(severity: str) -> list[str]:
        return [
            f"{SECTION_TITLES_HE[i.section]}: {i.message}" if i.section != "general" else i.message
            for i in findings.values()
            if i.severity == severity
        ]

    return [
        ("מצב הטיוטה", status),
        ("פרטים חסרים", check.missing),
        ("נושאים שיש לתקן", listed("blocking")),
        ("הערות לבדיקה", listed("warning")),
    ]


def _ils_or_unset(amount: Decimal | None) -> str:
    return format_ils(amount) if amount is not None else "לא נקבע"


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


def _amount_and_cap(request: DraftRequest) -> tuple[list[str], Decimal | None, CapInfo]:
    """The user's messages, and the amount and cap re-checked against them (client state
    is not proof)."""
    user_messages = [m.content for m in request.messages if m.role == "user"]
    amount = validated_amount(request.claim_amount, user_messages)
    return user_messages, amount, check_cap(amount, request.cap_ack_amount)


def _gate(request: DraftRequest) -> tuple[list[str], Decimal | None, CapInfo]:
    """A draft needs a validated amount (unless incomplete) and an acknowledged cap."""
    user_messages, amount, cap = _amount_and_cap(request)
    if amount is None and not request.incomplete:
        raise DraftGateError("draft_amount_required")
    if cap.status == "exceeds" and not cap.acknowledged:
        raise DraftGateError("draft_cap_not_acknowledged")
    return user_messages, amount, cap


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
