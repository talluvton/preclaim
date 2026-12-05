"""Shared test helpers. All personal data in tests is synthetic."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from core.config import load_settings
from main import create_app
from models.chat import ChatMessage, InterviewReply
from services.ai_service import Tool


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
        tools: Sequence[Tool] = (),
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
            call["tool_results"].append(tool.run(tool.input_model.model_validate(queued.input)))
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


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    return TestClient(create_app(load_settings({}), llm=fake_llm))
