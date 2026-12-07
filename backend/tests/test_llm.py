"""AnthropicLLM over a mocked Messages API (the real SDK parses the responses): structured
output, the court lookup tool run by the SDK's tool runner, errors, privacy-safe logging,
and the interview prompt. Synthetic data only."""

import json
import logging

import httpx2 as httpx
import pytest
from pydantic import ValidationError

from config import load_settings
from main import create_app
from models.chat import ChatMessage, InterviewReply
from services.ai_service import AnthropicLLM, LLMError, load_prompt, lookup_small_claims_court
from tests.conftest import reply

MESSAGES = [
    ChatMessage(role="user", content="שלום"),
    ChatMessage(role="assistant", content="מה קרה?"),
    ChatMessage(role="user", content="המזגן התקלקל"),
]
PROVIDER_TEXT = "provider detail sk-ant-secret"  # must never reach the user or the logs


def _message(content: list[dict], stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }  # fmt: skip


def _output(output: InterviewReply | str, stop_reason: str = "end_turn") -> dict:
    text = output if isinstance(output, str) else output.model_dump_json()
    return _message([{"type": "text", "text": text}], stop_reason)


def _tool_use(locality: str, call_id: str = "call_1", **extra: str) -> dict:
    block = {"type": "tool_use", "id": call_id, "name": "lookup_small_claims_court",
             "input": {"locality": locality, **extra}}  # fmt: skip
    return _message([block], "tool_use")


LOW_CREDIT = "Your credit balance is too low to access the Anthropic API. " + PROVIDER_TEXT


def _error(
    status: int, error_type: str, error_code: str | None = None, message: str = PROVIDER_TEXT
) -> httpx.Response:
    """An API error response in the documented shape."""
    error: dict = {"type": error_type, "message": message}
    if error_code:
        error["details"] = {"error_code": error_code}
    return httpx.Response(status, json={"type": "error", "error": error})


def _llm(*results, llm: AnthropicLLM | None = None, retries: int = 0):
    """An AnthropicLLM whose HTTP requests get the given results in order. Returns it and
    the requests made (JSON body and headers). Retries are off unless asked for."""
    requests: list[dict] = []
    queue = list(results)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append({"body": json.loads(request.content), "headers": request.headers})
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, httpx.Response) else httpx.Response(200, json=result)

    llm = llm or AnthropicLLM(api_key="test-key", model="test-model")
    llm._client = llm._client.with_options(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=retries
    )
    return llm, requests


def test_sends_the_full_conversation_and_returns_parsed_output() -> None:
    llm, requests = _llm(_output(reply()))
    assert llm.parse("system", MESSAGES, InterviewReply) == reply()
    body = requests[0]["body"]
    assert body["system"] == "system"
    assert body["messages"] == [{"role": m.role, "content": m.content} for m in MESSAGES]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in body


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


@pytest.mark.parametrize(
    "second",
    [_output("{}"), _output('{"message": "מתי', "max_tokens"), _output("", "refusal")],
    ids=["invalid", "truncated", "refused"],
)
def test_invalid_output_is_retried_once_then_a_bad_response(second: dict) -> None:
    llm, requests = _llm(_output("{}"), _output(reply()))
    assert llm.parse("system", MESSAGES, InterviewReply) == reply()
    assert len(requests) == 2

    llm, requests = _llm(_output("{}"), second)
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply)
    assert error.value.code == "llm_bad_response" and error.value.status_code == 502
    assert len(requests) == 2


@pytest.mark.parametrize(
    ("result", "code", "status"),
    [
        (httpx.ConnectError("unreachable"), "llm_unavailable", 503),
        (httpx.ReadTimeout("timed out"), "llm_unavailable", 503),
        (_error(429, "rate_limit_error"), "llm_rate_limited", 429),
        (_error(500, "api_error"), "llm_bad_response", 502),
        (_error(400, "invalid_request_error"), "llm_bad_response", 502),
        (_error(400, "invalid_request_error", message=LOW_CREDIT), "llm_billing", 503),
        (_error(529, "overloaded_error"), "llm_bad_response", 502),
        (_error(402, "billing_error"), "llm_billing", 503),
        (_error(429, "rate_limit_error", "enforced_spend_limit_reached"), "llm_billing", 503),
        (_error(401, "authentication_error"), "llm_auth", 503),
        (_error(403, "permission_error"), "llm_auth", 503),
    ],
)
def test_api_errors_are_mapped_without_provider_details(
    caplog, result, code: str, status: int
) -> None:
    caplog.set_level(logging.INFO)
    llm, _ = _llm(result)
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply)
    assert error.value.code == code and error.value.status_code == status
    assert error.value.message_he and PROVIDER_TEXT not in error.value.message_he
    assert PROVIDER_TEXT not in caplog.text


@pytest.mark.parametrize(
    ("status", "error_type", "message"),
    [
        (402, "billing_error", PROVIDER_TEXT),
        (400, "invalid_request_error", LOW_CREDIT),
        (401, "authentication_error", PROVIDER_TEXT),
    ],
)
def test_the_sdk_does_not_retry_billing_or_authentication_errors(
    status: int, error_type: str, message: str
) -> None:
    error = _error(status, error_type, message=message)
    llm, requests = _llm(*[error] * 3, retries=2)  # the app's retry policy
    with pytest.raises(LLMError):
        llm.parse("system", MESSAGES, InterviewReply)
    assert len(requests) == 1


def test_the_tool_runs_statelessly_and_its_input_never_reaches_the_logs(caplog) -> None:
    secret = "רחוב-בדיקה-סודי 7"  # an unexpected argument: invalid input
    # The application's logging setup, at its most verbose.
    app = create_app(load_settings({"ANTHROPIC_API_KEY": "sk-test-secret", "LOG_LEVEL": "DEBUG"}))
    caplog.set_level(logging.DEBUG)
    llm, requests = _llm(
        _tool_use("באר שבע", "call_1"),
        _tool_use("חיפה", "call_2", street=secret),
        _output(reply()),
        llm=app.state.llm,
    )
    tools = [lookup_small_claims_court]
    assert llm.parse("system", MESSAGES, InterviewReply, tools=tools) == reply()

    found, invalid = (r["body"]["messages"][-1]["content"][0] for r in requests[1:])
    assert found["tool_use_id"] == "call_1" and not found.get("is_error")
    assert json.loads(found["content"])["status"] == "found"
    assert invalid["tool_use_id"] == "call_2" and invalid["is_error"]
    assert secret not in json.dumps(invalid, ensure_ascii=False)  # not echoed to the model
    # Every request carries the full history: no server-side conversation thread.
    assert all("thread" not in r["body"] for r in requests)
    assert all("message-threads" not in r["headers"].get("anthropic-beta", "") for r in requests)
    # Neither the tool input nor the conversation nor the key is logged, tracebacks included.
    for private in ("באר שבע", secret, "המזגן התקלקל", "sk-test-secret"):
        assert private not in caplog.text
    assert "Tool call: name=lookup_small_claims_court status=found" in caplog.text


def test_tool_rounds_are_limited_then_the_model_must_answer() -> None:
    tools = [lookup_small_claims_court]
    llm, requests = _llm(_tool_use("חיפה", "call_1"), _tool_use("עכו", "call_2"), _output(reply()))
    assert llm.parse("system", MESSAGES, InterviewReply, tools=tools) == reply()
    assert [r["body"].get("tool_choice") for r in requests] == [None, None, {"type": "none"}]

    # The hard limit: a model that still calls a tool gets no further round.
    llm, requests = _llm(*[_tool_use("חיפה", f"call_{i}") for i in range(3)])
    with pytest.raises(LLMError) as error:
        llm.parse("system", MESSAGES, InterviewReply, tools=tools)
    assert error.value.code == "llm_bad_response" and len(requests) == 3


def test_interview_prompt_renders_completely() -> None:
    prompt = load_prompt("interview", case_status="- Validated claim amount: none yet.")
    assert "$" not in prompt
    assert "- Validated claim amount: none yet." in prompt
