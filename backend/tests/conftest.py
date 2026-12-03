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


@dataclass
class FakeLLM:
    """Returns queued outputs (or raises queued exceptions) and records every call."""

    outputs: list[BaseModel | Exception] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def parse(self, system: str, messages: Sequence[ChatMessage], output_model: type) -> Any:
        self.calls.append({"system": system, "messages": list(messages), "model": output_model})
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
