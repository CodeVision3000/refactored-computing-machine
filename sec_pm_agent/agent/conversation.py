"""
Conversational agent loop for the SEC PM forecasting agent.

Manages the multi-turn conversation with Claude, including:
  - Sending user messages
  - Executing tool calls (agentic loop)
  - Maintaining message history
  - Prompt caching via system blocks
"""
from __future__ import annotations

import json
from typing import Optional

import anthropic

from ..agent_tools.tools import TOOL_DEFINITIONS, ToolDispatcher
from ..parser.models import Report
from ..storage.store import list_periods, load_all_periods
from ..ui.display import Display
from .context_builder import build_system_prompt

_MODEL = "claude-sonnet-4-6"
_MAX_TOKENS = 4096


class ConversationManager:
    """
    Manages a multi-turn conversation session with Claude.

    Attributes:
        report: The currently loaded report.
        history: All previously saved report periods for trend comparison.
    """

    def __init__(self, report: Report, api_key: str, display: Display):
        self.report = report
        self.display = display

        self.client = anthropic.Anthropic(api_key=api_key)
        self.history = load_all_periods()
        self.dispatcher = ToolDispatcher(report, self.history)

        # System prompt — built once, cached across turns via cache_control
        self.system = build_system_prompt(report, self.history)

        # Message history: list of {"role": ..., "content": ...} turns
        # Does NOT include system — that's passed separately each call
        self._messages: list[dict] = []

    def run(self) -> None:
        """Blocking interactive loop. Exits on 'exit' / 'quit'."""
        self.display.show_welcome(self.report, list_periods())

        while True:
            user_text = self.display.prompt_user()
            if not user_text:
                continue
            if user_text.lower() in ("exit", "quit", "q", "bye"):
                self.display.console.print("\n[dim]Goodbye.[/dim]\n")
                break

            self._messages.append({"role": "user", "content": user_text})

            with self.display.thinking_spinner():
                response_text = self._agentic_call()

            self.display.show_response(response_text)

    def _agentic_call(self) -> str:
        """
        Call Claude and handle tool use in a loop until stop_reason == 'end_turn'.
        Returns the final text response.
        """
        while True:
            response = self.client.messages.create(
                model=_MODEL,
                max_tokens=_MAX_TOKENS,
                system=self.system,
                messages=self._messages,
                tools=TOOL_DEFINITIONS,
            )

            # Append the full assistant turn (may contain text + tool_use blocks)
            self._messages.append(
                {"role": "assistant", "content": response.content}
            )

            if response.stop_reason == "end_turn":
                return self._extract_text(response.content)

            if response.stop_reason == "tool_use":
                tool_results = self._execute_tools(response.content)
                self._messages.append({"role": "user", "content": tool_results})
                # Loop — Claude will process the tool results
                continue

            # Unexpected stop reason — return whatever text we have
            return self._extract_text(response.content) or f"[Stopped: {response.stop_reason}]"

    def _execute_tools(self, content_blocks: list) -> list[dict]:
        """Execute all tool_use blocks and return tool_result content blocks."""
        results = []
        for block in content_blocks:
            if block.type != "tool_use":
                continue
            with self.display.tool_spinner(block.name):
                result = self.dispatcher.dispatch(block.name, block.input)

            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(result, default=str),
            })
        return results

    @staticmethod
    def _extract_text(content_blocks: list) -> str:
        """Extract and join all text blocks from a response."""
        parts = []
        for block in content_blocks:
            if hasattr(block, "type") and block.type == "text":
                parts.append(block.text)
        return "\n".join(parts).strip()

    def _trim_history_if_needed(self, max_turns: int = 40) -> None:
        """
        Trim old turns from message history to avoid context overflow.
        Keeps the most recent max_turns turns. Tool result content is
        replaced with a summary to free context space.
        """
        if len(self._messages) <= max_turns:
            return

        # Keep last max_turns messages
        self._messages = self._messages[-max_turns:]

        # Summarize any tool_result content in trimmed window to save tokens
        for msg in self._messages:
            if msg["role"] == "user" and isinstance(msg["content"], list):
                for block in msg["content"]:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        content = block.get("content", "")
                        if isinstance(content, str) and len(content) > 2000:
                            block["content"] = content[:2000] + "\n...[truncated]"
