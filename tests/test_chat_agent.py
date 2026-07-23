"""Tests for DawProducerAgent.send()'s message-history orchestration.

Fully offline: mocks client.beta.messages.tool_runner(...) with a scripted
FakeRunner that mirrors the real SDK's async-iteration +
generate_tool_call_response() contract exactly (confirmed by reading
anthropic/lib/tools/_beta_runner.py directly — see agent.py's module
docstring). No real Anthropic API call is made anywhere in this project;
there is no ANTHROPIC_API_KEY / `ant` profile in this dev environment, so
live verification of the actual API integration remains pending (same
"VERIFY-ON-FIRST-LIVE-RUN" posture as the REAPER backend in Ф1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest

from chat_app.backend.agent import DawProducerAgent


@dataclass
class FakeContentBlock:
    type: str
    text: str = ""
    name: str = ""
    input: dict = field(default_factory=dict)


@dataclass
class FakeMessage:
    role: str
    content: list
    stop_reason: str = "end_turn"
    stop_details: object = None


class FakeRunner:
    """Simulates the real tool_runner: a scripted sequence of
    (yielded_message, tool_call_response) pairs. `tool_call_response` is
    whatever `await runner.generate_tool_call_response()` should return
    immediately after that message is yielded (None if no tool was called).
    """

    def __init__(self, steps: list[tuple[FakeMessage, dict | None]]):
        self._steps = steps
        self._index = -1

    def __aiter__(self):
        return self

    async def __anext__(self):
        self._index += 1
        if self._index >= len(self._steps):
            raise StopAsyncIteration
        return self._steps[self._index][0]

    async def generate_tool_call_response(self):
        return self._steps[self._index][1]


def _snapshot(kwargs):
    # The real SDK's BaseToolRunner.__init__ copies `messages` at
    # construction time (confirmed in _beta_runner.py), so later mutations
    # of the caller's list don't retroactively change what a past call
    # "saw". Mirror that here so captured calls are true snapshots.
    return {**kwargs, "messages": list(kwargs["messages"])}


def _make_agent(steps):
    agent = DawProducerAgent(daw_mcp_python="/fake/python", effort="low")
    captured_calls = []

    def fake_tool_runner(**kwargs):
        captured_calls.append(_snapshot(kwargs))
        return FakeRunner(steps)

    agent._client = SimpleNamespace(
        beta=SimpleNamespace(messages=SimpleNamespace(tool_runner=fake_tool_runner))
    )
    agent._tools = []
    return agent, captured_calls


async def _collect(agen):
    return [event async for event in agen]


# --- basic text reply --------------------------------------------------


@pytest.mark.asyncio
async def test_send_yields_text_for_simple_reply():
    steps = [
        (FakeMessage(role="assistant", content=[FakeContentBlock(type="text", text="Sure, done.")]), None),
    ]
    agent, calls = _make_agent(steps)

    events = await _collect(agent.send("say hi"))

    assert events == [{"type": "text", "text": "Sure, done."}]
    assert agent.messages == [
        {"role": "user", "content": "say hi"},
        {"role": "assistant", "content": steps[0][0].content},
    ]


# --- tool call + result reconstruction --------------------------------


@pytest.mark.asyncio
async def test_send_yields_tool_call_and_reconstructs_history():
    tool_use_block = FakeContentBlock(type="tool_use", name="create_project", input={"bpm": 124.0})
    tool_result_msg = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}
    steps = [
        (FakeMessage(role="assistant", content=[tool_use_block]), tool_result_msg),
        (FakeMessage(role="assistant", content=[FakeContentBlock(type="text", text="Project created.")]), None),
    ]
    agent, calls = _make_agent(steps)

    events = await _collect(agent.send("start a house track"))

    assert events == [
        {"type": "tool_call", "name": "create_project", "input": {"bpm": 124.0}},
        {"type": "text", "text": "Project created."},
    ]
    assert agent.messages == [
        {"role": "user", "content": "start a house track"},
        {"role": "assistant", "content": [tool_use_block]},
        tool_result_msg,
        {"role": "assistant", "content": [FakeContentBlock(type="text", text="Project created.")]},
    ]


# --- refusal -------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_yields_refusal_event():
    steps = [
        (FakeMessage(role="assistant", content=[], stop_reason="refusal", stop_details={"category": "cyber"}), None),
    ]
    agent, calls = _make_agent(steps)

    events = await _collect(agent.send("do something disallowed"))

    assert events == [{"type": "refusal", "stop_details": {"category": "cyber"}}]


# --- token-economy wiring: cache_control + effort ------------------------


@pytest.mark.asyncio
async def test_send_applies_cache_control_and_effort():
    steps = [(FakeMessage(role="assistant", content=[FakeContentBlock(type="text", text="ok")]), None)]
    agent, calls = _make_agent(steps)

    await _collect(agent.send("hi"))

    assert calls[0]["cache_control"] == {"type": "ephemeral"}
    assert calls[0]["output_config"] == {"effort": "low"}
    assert calls[0]["model"] == agent.model


# --- multi-turn continuity ------------------------------------------------


@pytest.mark.asyncio
async def test_multi_turn_history_persists_across_send_calls():
    first_steps = [(FakeMessage(role="assistant", content=[FakeContentBlock(type="text", text="ok 1")]), None)]
    agent, calls = _make_agent(first_steps)
    await _collect(agent.send("first message"))

    second_steps = [(FakeMessage(role="assistant", content=[FakeContentBlock(type="text", text="ok 2")]), None)]

    def fake_tool_runner_2(**kwargs):
        calls.append(_snapshot(kwargs))
        return FakeRunner(second_steps)

    agent._client.beta.messages.tool_runner = fake_tool_runner_2
    await _collect(agent.send("second message"))

    # The second call's `messages` kwarg must include the full accumulated
    # history from the first turn, not just the new user message.
    second_call_messages = calls[1]["messages"]
    assert second_call_messages[0] == {"role": "user", "content": "first message"}
    assert second_call_messages[-1] == {"role": "user", "content": "second message"}
    assert len(agent.messages) == 4  # user1, assistant1, user2, assistant2
