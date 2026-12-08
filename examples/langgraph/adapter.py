"""LangGraph support agent whose tools speak RunLedger's JSONL protocol.

``GenericFakeChatModel`` returns a fixed list of AIMessages. It does not call a
provider and it does not read tool results. LangGraph's compiled graph still
routes those messages through ``ToolNode``, and each tool body requests the
result from RunLedger. The final answer is built from the ``ToolMessage``
values the graph stored.

Replacing ``GenericFakeChatModel`` with a provider chat model would send every
model step to that provider. RunLedger does not record or replay those calls.
``create_react_agent`` is deprecated in langgraph 1.2.25 and calls
``bind_tools``, which this fake model does not implement, so the graph is built
with ``StateGraph`` directly.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

# Tracing clients read these at construction time. Force them off before import
# so a developer key in the environment cannot turn this replay into a live post.
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGCHAIN_TRACING"] = "false"
os.environ["LANGSMITH_TRACING_V2"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class ToolBridge:
    """One RunLedger tool call. The LangGraph tool body is the only caller."""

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


def _tool_call(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def scripted_messages(scenario: str, prompt: str) -> list[AIMessage]:
    """Fixed model script. ``extra-tool`` searches once more than the budget allows."""
    search = _tool_call("search_docs", {"q": prompt}, "search")
    read = _tool_call("read_doc", {"doc_id": "reset-password"}, "read")
    done = AIMessage(content="done")
    if scenario == "pass":
        return [search, read, done]
    if scenario == "extra-tool":
        again = _tool_call("search_docs", {"q": prompt}, "search-again")
        return [search, read, again, done]
    raise RuntimeError(f"Unknown scenario: {scenario}")


def build_tools(bridge: ToolBridge) -> list[Any]:
    @tool
    def search_docs(q: str) -> str:
        """Search support documentation."""
        return json.dumps(bridge.call("search_docs", {"q": q}))

    @tool
    def read_doc(doc_id: str) -> str:
        """Read one support document by id."""
        return json.dumps(bridge.call("read_doc", {"doc_id": doc_id}))

    return [search_docs, read_doc]


def build_graph(model: GenericFakeChatModel, tools: list[Any]) -> Any:
    def call_model(state: MessagesState) -> dict[str, list[AIMessage]]:
        response = model.invoke(state["messages"])
        if not isinstance(response, AIMessage):
            raise RuntimeError(f"Fake chat model returned {type(response).__name__}")
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", call_model)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")
    graph = builder.compile()
    compiled = f"{type(graph).__module__}.{type(graph).__name__}"
    if not type(graph).__module__.startswith("langgraph."):
        raise RuntimeError(f"Expected a compiled LangGraph, got {compiled}")
    return graph


def _payload(message: ToolMessage) -> dict[str, Any]:
    content = message.content
    if isinstance(content, str):
        content = json.loads(content)
    if not isinstance(content, dict):
        raise RuntimeError(f"{message.name} result was not a JSON object")
    return content


def output_from_graph(messages: list[Any]) -> dict[str, str]:
    """Use the tool results LangGraph stored, not the scripted final text."""
    found: dict[str, dict[str, Any]] = {}
    for message in messages:
        if isinstance(message, ToolMessage) and isinstance(message.name, str):
            found[message.name] = _payload(message)
    search = found.get("search_docs")
    document = found.get("read_doc")
    if search is None or document is None:
        raise RuntimeError("Graph finished without both tool results")
    hits = search.get("hits")
    if not hits or not isinstance(hits[0], dict) or "id" not in hits[0]:
        raise RuntimeError("search_docs result did not include a document id")
    body = document.get("body")
    if not isinstance(body, str):
        raise RuntimeError("read_doc result did not include a body")
    return {"category": "account", "reply": body, "source": hits[0]["id"]}


def main() -> int:
    scenario = sys.argv[1] if len(sys.argv) > 1 else "pass"
    if scenario not in {"pass", "extra-tool"}:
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
    tools = build_tools(bridge)
    model = GenericFakeChatModel(messages=iter(scripted_messages(scenario, prompt)))
    if not isinstance(model, GenericFakeChatModel):
        raise RuntimeError("Model is not GenericFakeChatModel")
    graph = build_graph(model, tools)
    send(
        {
            "type": "log",
            "level": "info",
            "message": "model boundary",
            "data": {
                "framework": "langgraph",
                "compiled_graph": f"{type(graph).__module__}.{type(graph).__name__}",
                "model": (
                    "langchain_core.language_models.fake_chat_models.GenericFakeChatModel"
                ),
                "scenario": scenario,
                "live_provider_call": False,
            },
        }
    )
    result = graph.invoke({"messages": [HumanMessage(content=prompt)]})
    send({"type": "final_output", "output": output_from_graph(result["messages"])})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
