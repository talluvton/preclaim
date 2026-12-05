"""AnthropicLLM (SDK call mocked), the tool loop, LLM output validation, and the
interview prompt."""

import json
import logging
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from pydantic import ValidationError

from models.chat import ChatMessage, InterviewReply
from services.ai_service import COURT_LOOKUP, AnthropicLLM, LLMError, load_prompt
from tests.conftest import reply

MESSAGES = [
    ChatMessage(role="user", content="שלום"),
    ChatMessage(role="assistant", content="מה קרה?"),
    ChatMessage(role="user", content="המזגן התקלקל"),
]
_REQUEST = httpx.Request("POST", "https://api.anthropic.test/v1/messages")


def _response(stop_reason: str = "end_turn", parsed=None, text: str | None = None, content=None):
    if content is None:
        body = text if text is not None else (parsed.model_dump_json() if parsed else "")
        content = [SimpleNamespace(type="text", text=body)]
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=content,
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )


def _tool_use(locality, call_id: str = "call_1"):
    block = SimpleNamespace(
        type="tool_use", id=call_id, name="lookup_small_claims_court", input={"locality": locality}
    )
    return _response(stop_reason="tool_use", content=[block])


def _llm(*results) -> tuple[AnthropicLLM, list[dict]]:
    """An AnthropicLLM whose SDK call returns or raises the given results in order."""
    calls: list[dict] = []
    queue = list(results)

    def create(**kwargs):
        calls.append(kwargs)
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    llm = AnthropicLLM(api_key="test-key", model="test-model")
    llm._client = SimpleNamespace(messages=SimpleNamespace(create=create))  # type: ignore[assignment]
    return llm, calls


def test_sends_the_full_conversation_and_returns_parsed_output() -> None:
    expected = reply()
    llm, calls = _llm(_response(parsed=expected))
    assert llm.parse("system", MESSAGES, InterviewReply) == expected
    assert calls[0]["system"] == "system"
    assert calls[0]["messages"] == [{"role": m.role, "content": m.content} for m in MESSAGES]
    assert calls[0]["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in calls[0]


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
    llm, calls = _llm(_response(text="{}"), _response(parsed=reply()))
    assert llm.parse("system", MESSAGES, InterviewReply) == reply()
    assert len(calls) == 2

    llm, calls = _llm(_response(text="{}"), _response(stop_reason="max_tokens"))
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


def test_tool_results_are_returned_and_the_call_continues(caplog) -> None:
    caplog.set_level(logging.INFO)
    llm, calls = _llm(_tool_use("באר שבע"), _response(parsed=reply()))
    assert llm.parse("system", MESSAGES, InterviewReply, tools=[COURT_LOOKUP]) == reply()
    assert calls[0]["tools"][0]["name"] == "lookup_small_claims_court"
    assistant, user = calls[1]["messages"][-2:]
    assert assistant["content"][0]["type"] == "tool_use"
    result = user["content"][0]
    assert result["tool_use_id"] == "call_1" and not result["is_error"]
    assert json.loads(result["content"])["status"] == "found"
    assert "באר שבע" not in caplog.text  # a locality is personal data


def test_invalid_tool_input_is_an_error_result() -> None:
    llm, calls = _llm(_tool_use(""), _response(parsed=reply()))
    llm.parse("system", MESSAGES, InterviewReply, tools=[COURT_LOOKUP])
    assert calls[1]["messages"][-1]["content"][0]["is_error"]


def test_tool_rounds_are_limited_then_the_model_must_answer() -> None:
    llm, calls = _llm(
        _tool_use("חיפה", "call_1"), _tool_use("עכו", "call_2"), _response(parsed=reply())
    )
    assert llm.parse("system", MESSAGES, InterviewReply, tools=[COURT_LOOKUP]) == reply()
    assert "tool_choice" not in calls[1]
    assert calls[2]["tool_choice"] == {"type": "none"}

    llm, _ = _llm(*[_tool_use("חיפה", f"call_{i}") for i in range(3)])
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply, tools=[COURT_LOOKUP])
    assert error.value.code == "llm_bad_response"


def test_interview_prompt_renders_completely() -> None:
    prompt = load_prompt("interview", case_status="- Validated claim amount: none yet.")
    assert "$" not in prompt
    assert "- Validated claim amount: none yet." in prompt
