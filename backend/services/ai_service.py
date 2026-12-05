"""Anthropic integration and the interview turn.

One interview turn is one LLM call over the full conversation, followed by
deterministic enforcement of the claim amount and the monetary cap
(core/validation.py). Logs never contain prompt or conversation text.
"""

import logging
import time
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from string import Template
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from core.validation import check_cap, format_ils, resolve_claim_amount, validated_amount
from models.chat import ChatMessage, ChatRequest, ChatResponse, InterviewReply

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parents[1] / "prompts"

# Appended to the reply when the amount could not be recorded, so the user is
# always asked to state it explicitly, whatever the model wrote.
CLARIFY_AMOUNT_HE = (
    "לא הצלחתי לרשום את סכום התביעה. יש לציין את הסכום הנתבע במספרים, למשל: 3,200 ₪."
)

_ERRORS: dict[str, tuple[int, str]] = {
    "llm_not_configured": (503, "השירות אינו מוגדר כרגע. יש להגדיר מפתח גישה למודל השפה."),
    "llm_unavailable": (503, "לא ניתן להתחבר לשירות כרגע. אפשר לנסות שוב בעוד מספר רגעים."),
    "llm_rate_limited": (429, "השירות עמוס כרגע. אפשר לנסות שוב בעוד מספר רגעים."),
    "llm_bad_response": (502, "התקבלה תשובה לא תקינה מהשירות. אפשר לנסות שוב."),
}

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.status_code, self.message_he = _ERRORS[code]


class LLM(Protocol):
    """What the interview needs from a model client; tests pass a fake."""

    def parse(self, system: str, messages: Sequence[ChatMessage], output_model: type[T]) -> T: ...


class AnthropicLLM:
    def __init__(
        self, api_key: str, model: str, max_tokens: int = 8000, timeout: float = 90.0
    ) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self._model = model
        self._max_tokens = max_tokens

    def parse(self, system: str, messages: Sequence[ChatMessage], output_model: type[T]) -> T:
        """Call the model with structured output. Invalid output is retried once; truncated
        output is not, since the same request would hit the same token limit."""
        payload = [{"role": message.role, "content": message.content} for message in messages]
        for attempt in (1, 2):
            started = time.perf_counter()
            try:
                response = self._client.messages.parse(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    system=system,
                    messages=payload,  # type: ignore[arg-type]
                    output_format=output_model,
                )
            except anthropic.APIConnectionError as error:  # includes timeouts
                logger.warning("LLM connection error: %s", type(error).__name__)
                raise LLMError("llm_unavailable") from error
            except anthropic.RateLimitError as error:
                logger.warning("LLM rate limited")
                raise LLMError("llm_rate_limited") from error
            except anthropic.APIError as error:  # other status errors, unexpected responses
                logger.error("LLM API error: %s", type(error).__name__)
                raise LLMError("llm_bad_response") from error
            except ValidationError:
                logger.warning("LLM output failed schema validation (attempt %d)", attempt)
                continue

            logger.info(
                "LLM call output=%s stop=%s in=%s out=%s ms=%d",
                output_model.__name__,
                response.stop_reason,
                response.usage.input_tokens,
                response.usage.output_tokens,
                (time.perf_counter() - started) * 1000,
            )
            if response.stop_reason == "max_tokens":
                logger.warning("LLM output truncated at the token limit")
                raise LLMError("llm_bad_response")
            if response.stop_reason == "refusal":
                raise LLMError("llm_bad_response")
            if response.parsed_output is None:
                logger.warning("LLM output incomplete (attempt %d)", attempt)
                continue
            return response.parsed_output
        raise LLMError("llm_bad_response")


def load_prompt(name: str, **values: str) -> str:
    """Fill a prompt file's $placeholders; a missing value raises KeyError."""
    template = Template((PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8"))
    return template.substitute(values)


def case_status(amount: Decimal | None, ack_amount: Decimal | None) -> str:
    """Application facts for the prompt. Contains no user text, only validated values."""
    if amount is None:
        return "- Validated claim amount: none yet."
    lines = [f"- Validated claim amount: {format_ils(amount)}."]
    cap = check_cap(amount, ack_amount)
    if cap.status == "exceeds":
        state = "has chosen to continue anyway" if cap.acknowledged else "has not yet decided"
        lines.append(
            f"- This amount exceeds the small claims cap of {format_ils(cap.cap_amount)}. "
            "The application shows the user a fixed notice with the options to update the "
            f"amount or continue with a warning. The user {state}. Do not pressure the user "
            "and never change the amount yourself."
        )
    return "\n".join(lines)


def run_turn(llm: LLM, request: ChatRequest) -> ChatResponse:
    user_messages = [m.content for m in request.messages if m.role == "user"]
    current = validated_amount(request.claim_amount, user_messages)
    if request.claim_amount is not None and current is None:
        logger.warning("Supplied claim amount is not supported by the conversation; ignored")

    system = load_prompt("interview", case_status=case_status(current, request.cap_ack_amount))
    reply = llm.parse(system, request.messages, InterviewReply)

    amount, note = resolve_claim_amount(current, reply, user_messages[-1])
    if note is None and request.claim_amount is not None and amount is None:
        note = "needs_clarification"  # the supplied amount was rejected and nothing replaced it

    cap = check_cap(amount, request.cap_ack_amount)
    ready = reply.ready_to_draft and amount is not None and note is None

    message = reply.message
    if note in ("invalid", "needs_clarification"):
        message = f"{message}\n\n{CLARIFY_AMOUNT_HE}"

    logger.info(
        "Interview turn: messages=%d amount_update=%s amount_note=%s cap=%s ready=%s",
        len(request.messages),
        reply.claim_amount_update,
        note,
        cap.status,
        ready,
    )
    return ChatResponse(
        message=message, ready_to_draft=ready, claim_amount=amount, amount_note=note, cap=cap
    )
