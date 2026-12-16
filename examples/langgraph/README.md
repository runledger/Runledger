# LangGraph under RunLedger

This example compiles a LangGraph `StateGraph` (`langgraph==1.2.25`, `langgraph-prebuilt==1.1.3`) and sends each tool call through RunLedger's JSONL protocol. The model is `GenericFakeChatModel` from `langchain-core==1.9.2`. Replay reads `cassettes/password-reset.jsonl`. The passing command does not need an API key and does not call a model provider.

`langchain-core` 1.9.2 requires Python 3.11 or newer. From the repository root:

```bash
python3 -m pip install -e .
python3 -m pip install -r examples/langgraph/requirements.txt
python3 -m runledger run examples/langgraph/evals/pass --mode replay
```

`password-reset` passes. The compiled graph is `langgraph.graph.state.CompiledStateGraph`. `tools_condition` routes model tool calls to `ToolNode`. The tool bodies request `search_docs` and then `read_doc` from RunLedger. After the graph stops, the adapter reads the `ToolMessage` values the graph stored and builds `category`, `reply`, and `source` from those cassette results. The suite checks `schema.json`, `call_order` of `search_docs` then `read_doc`, `max_tool_calls: 2`, and `baselines/pass.json` at `min_pass_rate: 1.0`. Wall time is stored on the baseline and is not a merge gate.

## What replay covers

RunLedger replays `tool_call` lines the adapter writes to stdout. Those lines come from the LangChain tools `search_docs` and `read_doc` while `ToolNode` is executing them.

`GenericFakeChatModel` returns a fixed list of `AIMessage`s. It does not read the prompt or the tool results. The adapter fills the search query from the task prompt when it builds that list. The `read_doc` id in the list is `reset-password`, which is the id recorded in the cassette. The graph, not the fake model, decides when to execute a tool and when to stop. The final answer uses the cassette payloads that came back through `ToolNode`.

`langgraph.prebuilt.create_react_agent` is deprecated in langgraph 1.2.25, and on this pin it calls `bind_tools`. `GenericFakeChatModel.bind_tools` raises `NotImplementedError`. This example builds the graph with `StateGraph`, `ToolNode`, and `tools_condition` instead.

Before importing LangChain, the adapter sets `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_TRACING`, and `LANGCHAIN_TRACING` to `false`. langsmith 0.16.9 leaves tracing off for those values. A passing replay still succeeds when the parent process has the `*_TRACING_V2` variables set to `true`, because the adapter overwrites them before import.

A provider chat model in place of `GenericFakeChatModel` would send every model step to that provider. RunLedger would not replay those requests. They would run live and could require an API key. This adapter does not construct a provider chat model.

## Tool-call budget RunLedger catches

`evals/extra-tool` uses the same cassette, schema, and `max_tool_calls: 2`. The fake model returns a third `search_docs` call after `read_doc`. RunLedger counts that call and stops before returning a third tool result.

```bash
python3 -m runledger run examples/langgraph/evals/extra-tool --mode replay
```

The command exits 1. The failure is `Budget exceeded: max_tool_calls limit=2 actual=3`. The trace contains three tool calls and two tool results.

Check both passing replays and that failure together:

```bash
python3 examples/langgraph/verify.py
```

`verify.py` exits 0 only when the two passing replays agree and the extra-tool run fails on `max_tool_calls`. It does not forward API keys into the RunLedger process. `.github/workflows/ci.yml` runs it on Python 3.11.
