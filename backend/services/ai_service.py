"""Anthropic integration and the interview turn.

One interview turn is one LLM call over the full conversation (plus at most two
rounds of the deterministic court lookup tool), followed by deterministic
enforcement of the claim amount and the monetary cap (services/validation.py). Logs
never contain prompt or conversation text, or tool inputs.
"""

import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from string import Template
from typing import Any, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config import LLM_MAX_RETRIES, LLM_MAX_TOKENS, LLM_TIMEOUT_SECONDS
from models.chat import ChatMessage, ChatRequest, ChatResponse, InterviewReply
from services import courts
from services.validation import check_cap, format_ils, resolve_claim_amount, validated_amount

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parents[1] / "prompts"
MAX_TOOL_ROUNDS = 2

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
    # Account problems that retrying does not fix; the user can retry once they are resolved.
    "llm_billing": (
        503,
        "השירות אינו זמין כרגע בשל בעיה בחשבון השימוש במודל השפה (למשל יתרה שהסתיימה). "
        "יש לפנות למפעיל המערכת, ואפשר לנסות שוב לאחר שהבעיה תטופל.",
    ),
    "llm_auth": (
        503,
        "השירות אינו זמין כרגע: מפתח הגישה למודל השפה אינו תקין או שאין לו הרשאה. "
        "יש לפנות למפעיל המערכת, ואפשר לנסות שוב לאחר שהבעיה תטופל.",
    ),
}

T = TypeVar("T", bound=BaseModel)


def _status_error_code(error: anthropic.APIStatusError) -> str:
    """The error code for an API error response, by the official error types (401
    authentication, 402 billing, 403 permission, 429 rate limit or monthly spend cap).
    The SDK does not retry 401, 402 or 403; it retries 429 as a rate limit."""
    if error.status_code == 402 or error.type == "billing_error":
        return "llm_billing"
    if error.status_code == 429 and error.error_code == "enforced_spend_limit_reached":
        return "llm_billing"  # the monthly spend cap: waiting does not help
    if error.status_code in (401, 403):
        return "llm_auth"
    if error.status_code == 429:
        return "llm_rate_limited"
    return "llm_bad_response"


class LLMError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.status_code, self.message_he = _ERRORS[code]


@dataclass(frozen=True)
class Tool:
    """A deterministic function the model may call during one LLM call."""

    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[Any], dict[str, Any]]


class LLM(Protocol):
    """What the interview needs from a model client; tests pass a fake."""

    def parse(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        output_model: type[T],
        tools: Sequence[Tool] = (),
    ) -> T: ...


class AnthropicLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        max_tokens: int = LLM_MAX_TOKENS,
        timeout: float = LLM_TIMEOUT_SECONDS,
    ) -> None:
        self._client = anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=LLM_MAX_RETRIES
        )
        self._model = model
        self._max_tokens = max_tokens

    def parse(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        output_model: type[T],
        tools: Sequence[Tool] = (),
    ) -> T:
        """Call the model with structured output and the given tools.

        Tool calls are answered and the call continues. After MAX_TOOL_ROUNDS rounds the
        model must answer without tools, so the loop always ends. Invalid output is retried
        once; truncated output is not, since the same request would hit the same token limit.
        """
        payload: list[dict[str, Any]] = [{"role": m.role, "content": m.content} for m in messages]
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": system,
            "output_config": {
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(output_model),
                }
            },
        }
        if tools:
            request["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_model.model_json_schema(),
                }
                for tool in tools
            ]
        attempts = rounds = 0
        while attempts < 2:
            response = self._create(request, payload, output_model.__name__)
            if response.stop_reason == "tool_use":
                rounds += 1
                if rounds > MAX_TOOL_ROUNDS:  # tool use was not allowed on this call
                    logger.warning("LLM called a tool after the tool call limit")
                    raise LLMError("llm_bad_response")
                payload = payload + _tool_turn(response.content, tools)
                if rounds == MAX_TOOL_ROUNDS:
                    request["tool_choice"] = {"type": "none"}
                continue
            if response.stop_reason == "max_tokens":
                logger.warning("LLM output truncated at the token limit")
                raise LLMError("llm_bad_response")
            if response.stop_reason == "refusal":
                raise LLMError("llm_bad_response")
            attempts += 1
            text = "".join(block.text for block in response.content if block.type == "text")
            try:
                return output_model.model_validate_json(text)
            except ValidationError:
                logger.warning("LLM output failed schema validation (attempt %d)", attempts)
        raise LLMError("llm_bad_response")

    def _create(self, request: dict[str, Any], payload: list[dict[str, Any]], output: str) -> Any:
        started = time.perf_counter()
        try:
            response = self._client.messages.create(**request, messages=payload)
        except anthropic.APIConnectionError as error:  # includes timeouts
            logger.warning("LLM connection error: %s", type(error).__name__)
            raise LLMError("llm_unavailable") from error
        except anthropic.APIStatusError as error:
            # Classified by status, error type and error code, never by the provider's
            # message, which is not logged or shown either.
            code = _status_error_code(error)
            log = logger.warning if code == "llm_rate_limited" else logger.error
            name = type(error).__name__
            log("LLM API error: %s status=%d code=%s", name, error.status_code, code)
            raise LLMError(code) from error
        except anthropic.APIError as error:  # unexpected responses
            logger.error("LLM API error: %s", type(error).__name__)
            raise LLMError("llm_bad_response") from error
        logger.info(
            "LLM call output=%s stop=%s in=%s out=%s ms=%d",
            output,
            response.stop_reason,
            response.usage.input_tokens,
            response.usage.output_tokens,
            (time.perf_counter() - started) * 1000,
        )
        return response


def _tool_turn(content: Sequence[Any], tools: Sequence[Tool]) -> list[dict[str, Any]]:
    """The assistant's tool calls and the user turn with their results."""
    by_name = {tool.name: tool for tool in tools}
    assistant: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    for block in content:
        if block.type == "text" and block.text:
            assistant.append({"type": "text", "text": block.text})
        if block.type != "tool_use":
            continue
        assistant.append(
            {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
        )
        tool = by_name.get(block.name)
        try:
            if tool is None:
                raise ValueError("unknown tool")
            result, is_error = tool.run(tool.input_model.model_validate(block.input)), False
        except (ValidationError, ValueError):
            result, is_error = {"error": "invalid tool call"}, True
        # Only the tool name and the result status: the input may be personal data.
        logger.info("Tool call: name=%s status=%s", block.name, result.get("status", "error"))
        results.append(
            {
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(result, ensure_ascii=False),
                "is_error": is_error,
            }
        )
    return [{"role": "assistant", "content": assistant}, {"role": "user", "content": results}]


class CourtLookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locality: str = Field(min_length=1, max_length=100, description="A locality name in Hebrew.")


COURT_LOOKUP = Tool(
    name="lookup_small_claims_court",
    description=(
        "Looks up a locality in the Israeli Judiciary's open data and returns its judicial "
        "district(s) and the small claims courts of each district. Status 'found': one "
        "district; 'ambiguous': the name exists in several districts (all returned); "
        "'not_found': possible official names in 'suggestions', if any. The data does not "
        "assign a locality to a single court and is not a determination of jurisdiction: "
        "the user chooses among the returned courts. Call it only after the user has chosen the "
        "basis for the court and its locality, once for that locality. Courts with "
        "reception_only=true hold no hearings. Use official Hebrew spelling (for example "
        "קריית, not קרית); if a name is not found, you may retry once with a corrected spelling."
    ),
    input_model=CourtLookupInput,
    run=lambda arguments: courts.lookup(arguments.locality),
)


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
    reply = llm.parse(system, request.messages, InterviewReply, tools=[COURT_LOOKUP])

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
