"""Models for the statement of claim (POST /api/draft, /api/review, /api/validate, /api/export/pdf).

There is one document: the small claims statement of claim, following the official
form (טופס 114). It keeps the six sections of the requirements (title, parties, factual
background, grounds, requested relief, attachments) and adds the form's own structured
fields (witnesses, court selection, proceedings). Missing required information is a
`[להשלים: …]` placeholder; optional or inapplicable information is empty or null.
Signatures, signing dates and declarations are never part of the draft.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from models.chat import MAX_MESSAGES, Amount, ChatMessage, NonBlank

MAX_SECTION_CHARS = 20000
MAX_FIELD_CHARS = 300
MAX_PARTIES = 10
MAX_ISSUE_CHARS = 1000  # a review finding sent back by the client for the PDF notice

# The application supports one document type; its title is fixed, not generated or edited.
DOCUMENT_TITLE = "כתב תביעה\nבבית משפט לתביעות קטנות"

Section = Literal[
    "title",
    "parties",
    "factual_background",
    "cause_of_action",
    "requested_relief",
    "appendices",
    "witnesses",
    "court",
    "proceedings",
    "general",  # an issue that concerns the whole draft
]

# The identification types offered by the form: page 1-2 for individuals (including sole
# traders), page 3 for companies and public bodies.
IndividualIdType = Literal["id_card", "passport", "business_number"]
OrganizationIdType = Literal[
    "company", "association", "local_council", "government_office", "other"
]
INDIVIDUAL_ID_TYPES = {"id_card", "passport", "business_number"}

# The options of the form's court selection, page 7.
CourtBasis = Literal[
    "defendant_residence",
    "defendant_business",
    "obligation_place",
    "plaintiff_residence",
    "plaintiff_business",
]


def _text(description: str) -> str:
    """A short plain-text form field."""
    return Field(max_length=MAX_FIELD_CHARS, description=description)


class Party(BaseModel):
    """A plaintiff or a defendant, as the form's party tables record them."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["individual", "organization"] | None = Field(
        description="'individual': a person, including a sole trader (עוסק פטור / עוסק "
        "מורשה), who is recorded by the owner's name. 'organization': a company (חברה) or a "
        "public body. null: the user does not know which (defendants only)."
    )
    first_name: str = _text("Individual only: first name.")
    last_name: str = _text("Individual only: last name.")
    name: str = _text("Organization only: its full name.")
    id_type: IndividualIdType | OrganizationIdType | None = Field(
        description="Individual: 'id_card', 'passport' or 'business_number' (sole trader). "
        "Organization: 'company', 'association', 'local_council', 'government_office' or "
        "'other'. null when unknown."
    )
    id_number: str = _text("The identification number, as the user gave it.")
    street: str = _text("Street and house number.")
    apartment: str = _text("Apartment number, if any.")
    city: str = _text("Locality (יישוב).")
    phone: str = _text("Phone number.")
    email: str = _text("Email address.")
    minor: bool = Field(description="True only if the user said this person is a minor.")

    @model_validator(mode="after")
    def _id_type_matches_kind(self) -> "Party":
        if self.id_type is not None and self.kind is not None:
            if (self.id_type in INDIVIDUAL_ID_TYPES) != (self.kind == "individual"):
                raise ValueError("The identification type does not match the party kind.")
        return self


class ClaimDraft(BaseModel):
    """The statement of claim. Narrative sections are plain Hebrew text with paragraphs
    separated by blank lines; the renderers number them."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(
        max_length=MAX_SECTION_CHARS, description=f"כותרת. תמיד בדיוק: {DOCUMENT_TITLE}"
    )
    plaintiffs: list[Party] = Field(min_length=1, max_length=MAX_PARTIES)
    defendants: list[Party] = Field(min_length=1, max_length=MAX_PARTIES)
    factual_background: str = Field(max_length=MAX_SECTION_CHARS, description="רקע עובדתי")
    cause_of_action: str = Field(max_length=MAX_SECTION_CHARS, description="עילת התביעה")
    requested_relief: str = Field(max_length=MAX_SECTION_CHARS, description="הסעד המבוקש")
    additional_demand: Literal["replace", "repair", "cancel"] | None = Field(
        description="The form's optional additional demand for a product: 'replace' (החלפת "
        "מוצר), 'repair' (תיקון מוצר) or 'cancel' (ביטול עסקה). null unless the user asked."
    )
    appendices: str = Field(
        max_length=MAX_SECTION_CHARS, description="רשימת מסמכים לצירוף, מסמך אחד בכל שורה"
    )
    witnesses: str = Field(max_length=MAX_SECTION_CHARS, description="רשימת עדים, עד אחד בכל שורה")
    claims_last_year: int | None = Field(
        ge=0,
        le=999,
        description="Small claims the first plaintiff filed in the last year (the form has one "
        "field; with several plaintiffs it refers to the first, by application convention); "
        "null if unknown.",
    )
    court_basis: CourtBasis | None = Field(
        description="The basis for choosing the court, as the user chose it; null if not chosen."
    )
    court_locality: str = _text("The locality the court choice is based on.")
    court: str = _text("The small claims court the user chose, by its official name.")
    hearing_preferences: list[Literal["courtroom", "video", "written"]] = Field(
        max_length=3, description="The user's stated preferences; empty if none."
    )
    hearing_reason: str = Field(
        max_length=MAX_SECTION_CHARS, description="Why the user prefers this; empty if not given."
    )

    @field_validator("title")
    @classmethod
    def _fixed_title(cls, _: str) -> str:
        """Whatever the model or the client sends, the title is the application's."""
        return DOCUMENT_TITLE

    @field_validator("plaintiffs")
    @classmethod
    def _plaintiffs_are_individuals(cls, plaintiffs: list[Party]) -> list[Party]:
        """The form has plaintiff fields for individuals only, identified by an identity
        card or a passport."""
        if any(p.kind != "individual" or p.id_type == "business_number" for p in plaintiffs):
            raise ValueError("Plaintiffs must be individuals with an identity card or passport.")
        return plaintiffs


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


class ExportRequest(ValidateRequest):
    """The current draft for the PDF. The amounts, the cap and the deterministic checks are
    recomputed; the client supplies only what the stateless server cannot know: the AI
    review findings for this exact text (null when none is current), whether the
    conversation moved on, and whether the user approved the textual signature."""

    # The amount the draft was created with, printed in the form. `claim_amount` stays the
    # conversation's current amount, which the checks use, so a mismatch is reported.
    draft_amount: Amount | None = None
    review_issues: list[DraftIssue] | None = Field(default=None, max_length=50)
    conversation_changed: bool
    sign: bool = False  # the user approved the first plaintiff's textual signature

    @field_validator("review_issues")
    @classmethod
    def _short_messages(cls, issues: list[DraftIssue] | None) -> list[DraftIssue] | None:
        if issues and any(len(issue.message) > MAX_ISSUE_CHARS for issue in issues):
            raise ValueError("A review finding is too long.")
        return issues


class DraftCheck(BaseModel):
    """Deterministic check results for one version of the draft."""

    claim_amount: Decimal | None
    complete: bool  # a valid claim amount, no placeholders and no missing required field
    missing: list[str]  # placeholder contents and the missing required fields
    over_cap: bool  # the amount exceeds the cap and the user chose to continue
    issues: list[DraftIssue]


class DraftResponse(BaseModel):
    draft: ClaimDraft
    check: DraftCheck
    review_issues: list[DraftIssue]
    passed: bool  # no blocking issue remains in the checks or the review
    repaired: bool  # the single repair was used
