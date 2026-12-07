"""Shared test helpers. All personal data in tests is synthetic."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from anthropic.lib.tools import BetaFunctionTool
from fastapi.testclient import TestClient
from pydantic import BaseModel

from config import load_settings
from main import create_app
from models.chat import ChatMessage, InterviewReply


@dataclass
class ToolCall:
    """A queued tool call: FakeLLM runs the named tool, then continues with the next output."""

    name: str
    input: dict[str, Any]


@dataclass
class FakeLLM:
    """Returns queued outputs (or raises queued exceptions) and records every call."""

    outputs: list[BaseModel | Exception | ToolCall] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def parse(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        output_model: type,
        tools: Sequence[BetaFunctionTool[Any]] = (),
    ) -> Any:
        call: dict[str, Any] = {
            "system": system,
            "messages": list(messages),
            "model": output_model,
            "tools": [tool.name for tool in tools],
            "tool_results": [],
        }
        self.calls.append(call)
        while isinstance(self.outputs[0], ToolCall):
            queued = self.outputs.pop(0)
            assert isinstance(queued, ToolCall)
            tool = next(tool for tool in tools if tool.name == queued.name)
            call["tool_results"].append(json.loads(tool.call(queued.input)))
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        assert isinstance(output, output_model)
        return output


def reply(
    message: str = "מתי קנית את המזגן?",
    *,
    ready: bool = False,
    update: str = "none",
    amount: str | None = None,
) -> InterviewReply:
    return InterviewReply(
        message=message,
        ready_to_draft=ready,
        claim_amount_update=update,  # type: ignore[arg-type]
        claim_amount=amount,
    )


@pytest.fixture(autouse=True)
def _no_real_api_calls(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Outside the opt-in live tests, no request can reach the Anthropic API, whatever key
    the environment holds: the SDK's base URL points at a closed local port. Tests that
    need responses use FakeLLM or a mocked HTTP transport."""
    if request.node.get_closest_marker("live") is None:
        monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    return TestClient(create_app(load_settings({}), llm=fake_llm))
