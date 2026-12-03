"""AnthropicLLM (SDK call mocked), LLM output validation, and the interview prompt."""

from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from pydantic import ValidationError

from models.chat import ChatMessage, InterviewReply
from services.ai_service import AnthropicLLM, LLMError, load_prompt
from tests.conftest import reply

MESSAGES = [
    ChatMessage(role="user", content="שלום"),
    ChatMessage(role="assistant", content="מה קרה?"),
    ChatMessage(role="user", content="המזגן התקלקל"),
]
_REQUEST = httpx.Request("POST", "https://api.anthropic.test/v1/messages")


def _response(stop_reason: str = "end_turn", parsed=None):
    return SimpleNamespace(
        stop_reason=stop_reason,
        parsed_output=parsed,
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )


def _llm(*results) -> tuple[AnthropicLLM, list[dict]]:
    """An AnthropicLLM whose SDK call returns or raises the given results in order."""
    calls: list[dict] = []
    queue = list(results)

    def parse(**kwargs):
        calls.append(kwargs)
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    llm = AnthropicLLM(api_key="test-key", model="test-model")
    llm._client = SimpleNamespace(messages=SimpleNamespace(parse=parse))  # type: ignore[assignment]
    return llm, calls


def _schema_error() -> ValidationError:
    try:
        InterviewReply.model_validate_json("{}")
    except ValidationError as error:
        return error
    raise AssertionError("expected a validation error")


def test_sends_the_full_conversation_and_returns_parsed_output() -> None:
    expected = reply()
    llm, calls = _llm(_response(parsed=expected))
    assert llm.parse("system", MESSAGES, InterviewReply) == expected
    assert calls[0]["system"] == "system"
    assert calls[0]["messages"] == [{"role": m.role, "content": m.content} for m in MESSAGES]
    assert calls[0]["output_format"] is InterviewReply


@pytest.mark.parametrize(
    "output",
    [
        {"message": "   ", "ready_to_draft": False, "claim_amount_update": "none",
         "claim_amount": None},  # blank reply
        {"message": "שלום", "ready_to_draft": False, "claim_amount_update": "changed",
         "claim_amount": None},  # unknown update kind
        {"message": "שלום", "ready_to_draft": False, "claim_amount_update": "none",
         "claim_amount": None, "extra": 1},  # unknown field
        {"message": "שלום", "ready_to_draft": False},  # missing fields
    ],
)  # fmt: skip
def test_invalid_structured_output_is_rejected(output: dict) -> None:
    with pytest.raises(ValidationError):
        InterviewReply.model_validate(output)


def test_invalid_output_is_retried_once_then_a_bad_response() -> None:
    llm, calls = _llm(_schema_error(), _response(parsed=reply()))
    assert llm.parse("system", MESSAGES, InterviewReply) == reply()
    assert len(calls) == 2

    llm, calls = _llm(_schema_error(), _response(stop_reason="max_tokens"))
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply)
    assert error.value.code == "llm_bad_response" and error.value.status_code == 502
    assert len(calls) == 2


def test_refusal_is_a_bad_response_without_retry() -> None:
    llm, calls = _llm(_response(stop_reason="refusal"))
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply)
    assert error.value.code == "llm_bad_response"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("exception", "code", "status"),
    [
        (anthropic.APIConnectionError(request=_REQUEST), "llm_unavailable", 503),
        (
            anthropic.RateLimitError(
                "rate limited", response=httpx.Response(429, request=_REQUEST), body=None
            ),
            "llm_rate_limited",
            429,
        ),
        (
            anthropic.InternalServerError(
                "server error", response=httpx.Response(500, request=_REQUEST), body=None
            ),
            "llm_bad_response",
            502,
        ),
    ],
)
def test_api_errors_are_mapped(exception: Exception, code: str, status: int) -> None:
    llm, _ = _llm(exception)
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply)
    assert error.value.code == code and error.value.status_code == status
    assert error.value.message_he


def test_interview_prompt_renders_completely() -> None:
    prompt = load_prompt("interview", case_status="- Validated claim amount: none yet.")
    assert "$" not in prompt
    assert "- Validated claim amount: none yet." in prompt
