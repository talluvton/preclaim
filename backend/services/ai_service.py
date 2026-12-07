"""Anthropic integration and the interview turn.

One interview turn is one LLM call over the full conversation (plus at most two
rounds of the deterministic court lookup tool, run by the SDK's tool runner),
followed by deterministic enforcement of the claim amount and the monetary cap
(services/validation.py). Logs never contain prompt or conversation text, or tool
inputs (main.py also limits the SDK's own loggers).
"""

import json
import logging
import time
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from string import Template
from typing import Annotated, Any, Protocol, TypeVar

import anthropic
from anthropic import beta_tool
from anthropic.lib.tools import BetaFunctionTool, ToolError
from pydantic import BaseModel, Field, ValidationError

from config import LLM_MAX_RETRIES, LLM_MAX_TOKENS, LLM_TIMEOUT_SECONDS
from models.chat import ChatMessage, ChatRequest, ChatResponse, InterviewReply
from services import courts
from services.validation import check_cap, format_ils, resolve_claim_amount, validated_amount

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parents[1] / "prompts"
MAX_TOOL_ROUNDS = 2  # then the model must answer without tools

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
        "שירות הבינה המלאכותית אינו זמין זמנית. השיחה והטיוטה לא נמחקו. "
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
    """The error code for an API error response, by the SDK's error classes. The SDK does
    not retry 400, 401, 402 or 403; it retries 429, the monthly spend cap included."""
    if isinstance(error, anthropic.PaymentRequiredError | anthropic.EnforcedSpendLimitReachedError):
        return "llm_billing"  # waiting does not help
    if isinstance(error, anthropic.BadRequestError) and _is_low_credit(error):
        return "llm_billing"
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "llm_auth"
    if isinstance(error, anthropic.RateLimitError):
        return "llm_rate_limited"
    return "llm_bad_response"


def _is_low_credit(error: anthropic.BadRequestError) -> bool:
    """An exhausted credit balance comes as a 400 invalid_request_error with no error code
    ("Your credit balance is too low ..."), so only its message tells it apart from an
    invalid request. The message is used for this check only, never logged or shown."""
    body = error.body if isinstance(error.body, dict) else {}
    details = body.get("error") if isinstance(body.get("error"), dict) else {}
    message = details.get("message") if isinstance(details.get("message"), str) else ""
    return "credit balance" in message.lower()


class LLMError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.status_code, self.message_he = _ERRORS[code]


class LLM(Protocol):
    """What the interview and the draft services need from a model client; tests pass a fake."""

    def parse(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        output_model: type[T],
        tools: Sequence[BetaFunctionTool[Any]] = (),
    ) -> T: ...


class AnthropicLLM:
    def __init__(self, api_key: str, model: str) -> None:
        self._client = anthropic.Anthropic(
            api_key=api_key, timeout=LLM_TIMEOUT_SECONDS, max_retries=LLM_MAX_RETRIES
        )
        self._model = model

    def parse(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        output_model: type[T],
        tools: Sequence[BetaFunctionTool[Any]] = (),
    ) -> T:
        """Call the model and return its output, validated as ``output_model``.

        Without tools this is one structured call. With tools, the SDK's tool runner runs
        the tool calls; after MAX_TOOL_ROUNDS rounds the model must answer without tools,
        so the run always ends. Invalid output is retried once; the SDK cannot tell
        truncated or refused output apart from it, so those get the one retry as well.
        """
        params: dict[str, Any] = {
            "model": self._model,
            "max_tokens": LLM_MAX_TOKENS,
            "system": system,
            "messages": [message.model_dump() for message in messages],
            "output_format": output_model,
        }
        for attempt in (1, 2):
            try:
                response = self._run_tools(params, tools) if tools else self._call(params)
            except ValidationError:
                logger.warning("LLM output failed schema validation (attempt %d)", attempt)
                continue
            except anthropic.APIConnectionError as error:  # includes timeouts
                logger.warning("LLM connection error: %s", type(error).__name__)
                raise LLMError("llm_unavailable") from error
            except anthropic.APIStatusError as error:
                # Classified by the SDK's error class, never by the provider's message,
                # which is not logged or shown either.
                code = _status_error_code(error)
                log = logger.warning if code == "llm_rate_limited" else logger.error
                name = type(error).__name__
                log("LLM API error: %s status=%d code=%s", name, error.status_code, code)
                raise LLMError(code) from error
            except anthropic.APIError as error:  # unexpected responses
                logger.error("LLM API error: %s", type(error).__name__)
                raise LLMError("llm_bad_response") from error
            if response.parsed_output is None:  # no answer, e.g. a refusal
                logger.warning("LLM returned no output (stop=%s)", response.stop_reason)
                raise LLMError("llm_bad_response")
            return response.parsed_output
        raise LLMError("llm_bad_response")

    def _call(self, params: dict[str, Any]) -> Any:
        started = time.perf_counter()
        response = self._client.messages.parse(**params)
        _log_call(params, response, started)
        return response

    def _run_tools(self, params: dict[str, Any], tools: Sequence[BetaFunctionTool[Any]]) -> Any:
        runner = self._client.beta.messages.tool_runner(
            **params,
            tools=list(tools),
            max_iterations=MAX_TOOL_ROUNDS + 1,  # a hard limit besides the forced answer
            thread=False,  # every request carries the full history: no server-side thread
        )
        started = time.perf_counter()
        for rounds, message in enumerate(runner, start=1):
            _log_call(params, message, started)
            started = time.perf_counter()
            if rounds == MAX_TOOL_ROUNDS:
                runner.set_messages_params(lambda p: {**p, "tool_choice": {"type": "none"}})
        return runner.until_done()


def _log_call(params: dict[str, Any], response: Any, started: float) -> None:
    logger.info(
        "LLM call output=%s stop=%s in=%s out=%s ms=%d",
        params["output_format"].__name__,
        response.stop_reason,
        response.usage.input_tokens,
        response.usage.output_tokens,
        (time.perf_counter() - started) * 1000,
    )


@beta_tool
def lookup_small_claims_court(
    locality: Annotated[str, Field(min_length=1, max_length=100)],
) -> str:
    """Looks up a locality's judicial district(s) and the small claims courts of each one.

    The source is the Israeli Judiciary's open data. Status 'found': one district;
    'ambiguous': the name exists in several districts (all returned); 'not_found': possible
    official names in 'suggestions', if any. The data does not assign a locality to a single
    court and is not a determination of jurisdiction: the user chooses among the returned
    courts. Call it only after the user has chosen the basis for the court and its locality,
    once for that locality. Courts with reception_only=true hold no hearings. Use official
    Hebrew spelling (for example קריית, not קרית); if a name is not found, you may retry once
    with a corrected spelling.

    Args:
        locality: A locality name in Hebrew.
    """
    # The SDK validates the input first; an invalid call gets an error result. Logs carry
    # only the result status: the locality may be personal data.
    try:
        result = courts.lookup(locality)
    except Exception as error:  # unexpected; the model gets an error result
        logger.error("Tool call failed: name=lookup_small_claims_court error=%s",
                     type(error).__name__)  # fmt: skip
        raise ToolError("The court lookup failed.") from error
    logger.info("Tool call: name=lookup_small_claims_court status=%s", result["status"])
    return json.dumps(result, ensure_ascii=False)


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
    reply = llm.parse(system, request.messages, InterviewReply, tools=[lookup_small_claims_court])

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
