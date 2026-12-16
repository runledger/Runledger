"""Pydantic AI support agent whose tools speak RunLedger's JSONL protocol.

The model is ``FunctionModel``: a local function, not a provider client. Tool
results come back from RunLedger (a cassette in replay). A real provider model
passed to ``Agent`` would call that provider on every model step. RunLedger does
not record or replay those calls.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

# The startup banner is written to stderr. Set this before the first run so a
# TTY cannot mix it into a captured session. Protocol JSON stays on stdout.
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"

from pydantic import BaseModel
from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel


class SupportReply(BaseModel):
    category: str
    reply: str
    source: str


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class ToolBridge:
    """One RunLedger tool call. The framework tool body is the only caller."""

    def __init__(self) -> None:
        self._next = 0

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self._next += 1
        call_id = f"call-{self._next}"
        send({"type": "tool_call", "name": name, "call_id": call_id, "args": args})
        line = sys.stdin.readline()
        if not line:
            raise RuntimeError(f"RunLedger closed stdin before a result for {call_id}")
        message = json.loads(line)
        if message.get("type") != "tool_result" or message.get("call_id") != call_id:
            raise RuntimeError(f"Unexpected protocol message for {call_id}: {message!r}")
        if not message.get("ok"):
            raise RuntimeError(message.get("error") or f"{name} failed")
        result = message.get("result")
        if not isinstance(result, dict):
            raise RuntimeError(f"{name} result was not a JSON object")
        return result


def _parts(messages: list[ModelMessage]) -> list[Any]:
    found: list[Any] = []
    for message in messages:
        found.extend(getattr(message, "parts", []))
    return found


def _user_prompt(messages: list[ModelMessage]) -> str:
    for part in _parts(messages):
        if isinstance(part, UserPromptPart) and isinstance(part.content, str):
            return part.content
    raise RuntimeError("Pydantic AI request did not include a text user prompt")


def _tool_returns(messages: list[ModelMessage]) -> dict[str, ToolReturnPart]:
    returns: dict[str, ToolReturnPart] = {}
    for part in _parts(messages):
        if isinstance(part, ToolReturnPart):
            returns[part.tool_name] = part
    return returns


def _call(name: str, args: dict[str, Any], call_id: str) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args, tool_call_id=call_id)])


def build_model(scenario: str) -> FunctionModel:
    """Script the two model decisions. ``wrong-order`` reads before it searches."""

    def decide(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = _user_prompt(messages)
        returns = _tool_returns(messages)
        if scenario == "wrong-order":
            if "read_doc" not in returns:
                return _call("read_doc", {"doc_id": "reset-password"}, "read")
            if "search_docs" not in returns:
                return _call("search_docs", {"q": prompt}, "search")
        elif scenario == "pass":
            if "search_docs" not in returns:
                return _call("search_docs", {"q": prompt}, "search")
            if "read_doc" not in returns:
                content = returns["search_docs"].content
                hits = content.get("hits") if isinstance(content, dict) else None
                if not hits or not isinstance(hits[0], dict) or "id" not in hits[0]:
                    raise RuntimeError("search_docs result did not include a document id")
                return _call("read_doc", {"doc_id": hits[0]["id"]}, "read")
        else:
            raise RuntimeError(f"Unknown scenario: {scenario}")

        search = returns["search_docs"].content
        document = returns["read_doc"].content
        if not isinstance(search, dict) or not isinstance(document, dict):
            raise RuntimeError("Tool results were not JSON objects")
        if not info.output_tools:
            raise RuntimeError("Pydantic AI did not expose an output tool for SupportReply")
        return _call(
            info.output_tools[0].name,
            {
                "category": "account",
                "reply": document["body"],
                "source": search["hits"][0]["id"],
            },
            "final",
        )

    return FunctionModel(decide, model_name="function:support-replay")


def main() -> int:
    scenario = sys.argv[1] if len(sys.argv) > 1 else "pass"
    if scenario not in {"pass", "wrong-order"}:
        print(f"Unknown scenario: {scenario}", file=sys.stderr)
        return 2
    start_line = sys.stdin.readline()
    if not start_line:
        print("Missing task_start", file=sys.stderr)
        return 2
    start = json.loads(start_line)
    if start.get("type") != "task_start":
        print("Expected task_start", file=sys.stderr)
        return 2
    prompt = start["input"]["prompt"]
    if not isinstance(prompt, str):
        print("task_start input.prompt must be a string", file=sys.stderr)
        return 2

    bridge = ToolBridge()
    agent = Agent(
        build_model(scenario),
        output_type=SupportReply,
        name="support-docs",
        instructions="Answer the support question using search_docs and then read_doc.",
    )

    @agent.tool
    def search_docs(ctx: RunContext[None], q: str) -> dict[str, Any]:
        """Search support documentation."""
        del ctx
        return bridge.call("search_docs", {"q": q})

    @agent.tool
    def read_doc(ctx: RunContext[None], doc_id: str) -> dict[str, Any]:
        """Read one support document by id."""
        del ctx
        return bridge.call("read_doc", {"doc_id": doc_id})

    agent_type = f"{type(agent).__module__}.{type(agent).__name__}"
    if not type(agent).__module__.startswith("pydantic_ai"):
        raise RuntimeError(f"Expected a pydantic-ai Agent, got {agent_type}")
    send(
        {
            "type": "log",
            "level": "info",
            "message": "model boundary",
            "data": {
                "framework": "pydantic-ai",
                "agent": agent_type,
                "model": "pydantic_ai.models.function.FunctionModel",
                "scenario": scenario,
                "live_provider_call": False,
            },
        }
    )
    result = agent.run_sync(prompt)
    output = result.output
    send(
        {
            "type": "final_output",
            "output": {
                "category": output.category,
                "reply": output.reply,
                "source": output.source,
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
