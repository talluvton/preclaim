"""Models for the statement of claim (POST /api/draft, POST /api/validate).

There is one document structure for every dispute: the six fixed sections.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from models.chat import MAX_MESSAGES, Amount, ChatMessage, NonBlank

MAX_SECTION_CHARS = 20000

# The application supports one document type; its title is fixed, not generated or edited.
DOCUMENT_TITLE = "כתב תביעה\nבבית משפט לתביעות קטנות"

Section = Literal[
    "title",
    "parties",
    "factual_background",
    "cause_of_action",
    "requested_relief",
    "appendices",
    "general",  # an issue that concerns the whole draft
]


class ClaimDraft(BaseModel):
    """The statement of claim: exactly six sections, in this order. Plain Hebrew text."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(
        max_length=MAX_SECTION_CHARS, description=f"כותרת. תמיד בדיוק: {DOCUMENT_TITLE}"
    )
    parties: str = Field(max_length=MAX_SECTION_CHARS, description="פרטי הצדדים")
    factual_background: str = Field(max_length=MAX_SECTION_CHARS, description="רקע עובדתי")
    cause_of_action: str = Field(max_length=MAX_SECTION_CHARS, description="עילת התביעה")
    requested_relief: str = Field(max_length=MAX_SECTION_CHARS, description="הסעד המבוקש")
    appendices: str = Field(max_length=MAX_SECTION_CHARS, description="רשימת נספחים")

    @field_validator("title")
    @classmethod
    def _fixed_title(cls, _: str) -> str:
        """Whatever the model or the client sends, the title is the application's."""
        return DOCUMENT_TITLE


class DraftIssue(BaseModel):
    """A quality issue found in the draft, by the checks or by the review."""

    model_config = ConfigDict(extra="forbid")

    section: Section
    severity: Literal["blocking", "warning"] = Field(
        description="'blocking': must be fixed before the draft can be relied on. "
        "'warning': worth the user's attention."
    )
    message: NonBlank = Field(description="A short description of the issue, in Hebrew.")


class DraftReview(BaseModel):
    """Structured output of the review LLM call."""

    model_config = ConfigDict(extra="forbid")

    issues: list[DraftIssue]


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    claim_amount: Amount | None = None  # re-checked against the conversation
    cap_ack_amount: Amount | None = None
    incomplete: bool = False  # the user explicitly asked for an incomplete draft

    @model_validator(mode="after")
    def _starts_with_user(self) -> "DraftRequest":
        if self.messages[0].role != "user":
            raise ValueError("The conversation must start with a user message.")
        return self


class ValidateRequest(DraftRequest):
    draft: ClaimDraft
    # The user changed the generated text; /api/review then uses the review's "edited" mode.
    edited: bool = False


class DraftCheck(BaseModel):
    """Deterministic check results for one version of the draft."""

    claim_amount: Decimal | None
    complete: bool  # a valid claim amount and no placeholders
    missing: list[str]  # the contents of the [להשלים: …] placeholders
    over_cap: bool  # the amount exceeds the cap and the user chose to continue
    issues: list[DraftIssue]


class DraftResponse(BaseModel):
    draft: ClaimDraft
    check: DraftCheck
    review_issues: list[DraftIssue]
    passed: bool  # no blocking issue remains in the checks or the review
    repaired: bool  # the single repair was used
