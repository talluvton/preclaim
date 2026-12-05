"""Models for the interview conversation (POST /api/chat).

The conversation history is the case: there is no field-level case state. The
only structured value kept is the claim amount, because Python enforces it.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MAX_MESSAGES = 80
MAX_MESSAGE_CHARS = 4000
# Every assistant reply returns in the next request as a ChatMessage, so it must fit in
# MAX_MESSAGE_CHARS together with the application's amount-clarification note, which may
# be appended to it (services/ai_service.py). A longer reply fails validation and is
# retried once, like any invalid output; it is never truncated.
REPLY_NOTE_RESERVE_CHARS = 200
MAX_REPLY_CHARS = MAX_MESSAGE_CHARS - REPLY_NOTE_RESERVE_CHARS

AmountNote = Literal["invalid", "needs_clarification", "withdrawn"]

# Text that must contain something other than whitespace.
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# A finite, positive amount with at most two decimals.
Amount = Annotated[Decimal, Field(gt=0, decimal_places=2, allow_inf_nan=False)]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: NonBlank = Field(max_length=MAX_MESSAGE_CHARS)


class InterviewReply(BaseModel):
    """Structured output of the interview LLM call (one call per turn)."""

    model_config = ConfigDict(extra="forbid")

    message: NonBlank = Field(
        max_length=MAX_REPLY_CHARS, description="The assistant's reply to the user, in Hebrew."
    )
    ready_to_draft: bool = Field(
        description="True when enough information exists and the message offers a draft."
    )
    claim_amount_update: Literal["none", "stated", "withdrawn"] = Field(
        description=(
            "'stated': the user's latest message explicitly states or confirms the amount "
            "they are claiming AND contains that amount written in digits. 'withdrawn': the "
            "user's latest message explicitly withdraws the previously stated claim amount. "
            "'none': anything else, including a confirmation without the number and any "
            "ambiguous statement."
        )
    )
    claim_amount: str | None = Field(
        description="For 'stated' only: the claimed amount in canonical form, digits with an "
        "optional dot and up to two decimals, e.g. '3200' or '3200.50'; else null."
    )


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    claim_amount: Amount | None = None  # re-checked against the conversation every turn
    cap_ack_amount: Amount | None = None  # the exact over-cap amount the user accepted

    @model_validator(mode="after")
    def _conversation_shape(self) -> "ChatRequest":
        if self.messages[0].role != "user" or self.messages[-1].role != "user":
            raise ValueError("The conversation must start and end with a user message.")
        return self


class CapInfo(BaseModel):
    """The monetary cap check result, returned to the client as is."""

    status: Literal["unknown", "within", "exceeds"]
    cap_amount: Decimal
    effective_from: dt.date
    excess: Decimal | None = None
    acknowledged: bool = False  # the user accepted this exact over-cap amount
    notice_he: str | None = None  # fixed Hebrew notice when over the cap and not acknowledged


class ChatResponse(BaseModel):
    message: str
    ready_to_draft: bool
    claim_amount: Decimal | None
    amount_note: AmountNote | None = None
    cap: CapInfo
