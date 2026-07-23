"""The chat app's agent loop: bridges a chat UI to the daw-mcp MCP server via
Claude's Tool Runner. No manual tool-use loop or MCP protocol handling is
hand-rolled here — `anthropic[mcp]`'s `async_mcp_tool()` converts the MCP
server's tools directly into Tool-Runner-compatible tools (see the
claude-api skill's "Tool Runner" + "MCP Tool Conversion Helpers" sections).

VERIFY-ON-FIRST-LIVE-RUN: no ANTHROPIC_API_KEY or `ant` CLI profile was
available in this dev environment, so this module is built against verified
SDK *source* — `client.beta.messages.tool_runner`'s actual keyword-argument
signature, `async_mcp_tool`, and `BaseAsyncToolRunner.generate_tool_call_response`
(an async method — confirmed by reading
anthropic/lib/tools/_beta_runner.py directly, not assumed) — and tested here
only via a mocked client (see tests/test_chat_agent.py), never against a
real API call.

Message-history design note: the Tool Runner does NOT mutate the `messages`
list you pass in — it copies it internally (confirmed in
BaseToolRunner.__init__). So for multi-turn continuity across separate
`send()` calls, the assistant/tool_result exchanges are reconstructed here
manually, exactly matching the SDK's own documented `pause_turn` recovery
pattern: append each yielded message, then append
`await runner.generate_tool_call_response()` (cached, so calling it here
doesn't re-run tools).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from typing import Any

import anthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

DEFAULT_MODEL = "claude-opus-4-8"
DEFAULT_SYSTEM_PROMPT = (
    "You are an AI music producer/songwriter operating a real DAW (REAPER) "
    "through the tools available to you. Make concrete musical decisions — "
    "key, tempo, chord progression, arrangement, plugin choices — rather "
    "than asking the user to specify everything up front; propose something "
    "concrete and let them redirect. Never propose a plugin that isn't "
    "actually installed — check suggest_plugin_for_role or "
    "list_installed_plugins first when unsure what's available."
)


class DawProducerAgent:
    """One conversation with the DAW producer agent. Owns the daw-mcp
    server subprocess for its lifetime — use as an async context manager:

        async with DawProducerAgent(daw_mcp_python="/path/to/venv/bin/python") as agent:
            async for event in agent.send("make a house track at 124 bpm"):
                ...
    """

    def __init__(
        self,
        daw_mcp_python: str,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
        max_tokens: int = 16000,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        profile: str | None = None,
    ) -> None:
        self._daw_mcp_python = daw_mcp_python
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self._profile = profile

        self.messages: list[dict[str, Any]] = []
        self._client: anthropic.AsyncAnthropic | None = None
        self._mcp_session: ClientSession | None = None
        self._tools: list[Any] = []
        self._exit_stack: AsyncExitStack | None = None

    async def __aenter__(self) -> "DawProducerAgent":
        self._exit_stack = AsyncExitStack()
        self._client = anthropic.AsyncAnthropic()

        env = dict(os.environ)
        if self._profile:
            env["DAW_MCP_PROFILE"] = self._profile

        server_params = StdioServerParameters(
            command=self._daw_mcp_python, args=["-m", "daw_mcp.server"], env=env
        )
        read, write = await self._exit_stack.enter_async_context(stdio_client(server_params))
        self._mcp_session = await self._exit_stack.enter_async_context(ClientSession(read, write))
        await self._mcp_session.initialize()

        tools_result = await self._mcp_session.list_tools()
        self._tools = [async_mcp_tool(t, self._mcp_session) for t in tools_result.tools]
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._exit_stack is not None:
            await self._exit_stack.aclose()

    async def send(self, user_text: str) -> AsyncIterator[dict[str, Any]]:
        """Send a user message; yields structured events as the agent
        works ({"type": "text", ...}, {"type": "tool_call", ...},
        {"type": "refusal", ...}) — the caller decides how to render these
        (e.g. forward over a WebSocket to the frontend).
        """
        if self._client is None:
            raise RuntimeError("DawProducerAgent must be used as an async context manager")

        self.messages.append({"role": "user", "content": user_text})

        runner = self._client.beta.messages.tool_runner(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            tools=self._tools,
            messages=self.messages,
            output_config={"effort": self.effort},
            # Auto-caches the last cacheable block (the system prompt, which
            # is identical across every turn) — see the plan's token-economy
            # section and the claude-api skill's prompt-caching guidance.
            cache_control={"type": "ephemeral"},
        )

        final_message = None
        async for message in runner:
            final_message = message
            self.messages.append({"role": message.role, "content": message.content})

            for block in message.content:
                if block.type == "tool_use":
                    yield {"type": "tool_call", "name": block.name, "input": block.input}
                elif block.type == "text" and block.text:
                    yield {"type": "text", "text": block.text}

            tool_response = await runner.generate_tool_call_response()
            if tool_response is not None:
                self.messages.append(tool_response)

        if final_message is not None and final_message.stop_reason == "refusal":
            yield {"type": "refusal", "stop_details": final_message.stop_details}
