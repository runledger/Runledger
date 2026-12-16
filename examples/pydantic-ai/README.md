# Pydantic AI under RunLedger

This example runs a `pydantic_ai.Agent` from `pydantic-ai==2.79.0` and sends each framework tool call through RunLedger's JSONL protocol. Replay reads `cassettes/password-reset.jsonl`. The passing command does not need an API key and does not call a model provider.

Use Python 3.11 or newer. From the repository root:

```bash
python3 -m pip install -e .
python3 -m pip install -r examples/pydantic-ai/requirements.txt
python3 -m runledger run examples/pydantic-ai/evals/pass --mode replay
```

`password-reset` passes. The agent calls `search_docs` with the task prompt, then `read_doc` with the document id from that recorded search result. The final `reply` is the recorded document body, and `source` is that id. The suite checks `schema.json`, `call_order` of `search_docs` then `read_doc`, `max_tool_calls: 2`, and `baselines/pass.json` at `min_pass_rate: 1.0`. Wall time is stored on the baseline and is not a merge gate.

## What replay covers

RunLedger replays `tool_call` lines the adapter writes to stdout. Those lines come from the `@agent.tool` functions `search_docs` and `read_doc`. Logs stay on stderr. Protocol JSON stays on stdout.

The model is `pydantic_ai.models.function.FunctionModel`. Its function looks at the tool results Pydantic AI already appended, including the cassette result, and returns the next tool call or the structured output. It does not call a provider.

`TestModel` is also local. On this pin, `TestModel(call_tools=["search_docs", "read_doc"])` called both tools with the placeholder argument `"a"`. Those arguments do not match this cassette, so the example uses `FunctionModel`.

A provider model, such as `Agent("openai:...")`, would send each model step to that provider. RunLedger would not replay those requests. They would run live and could require an API key. This adapter constructs `FunctionModel` only. It sets `PYDANTIC_AI_NO_BANNER` so the startup banner is not printed.

## Tool order RunLedger catches

`evals/wrong-order` uses the same cassette, schema, and tool budget. The model function calls `read_doc` before `search_docs`. The arguments still match the cassette, so both results are replayed and the final JSON still matches the schema. RunLedger then fails `call_order`.

```bash
python3 -m runledger run examples/pydantic-ai/evals/wrong-order --mode replay
```

The command exits 1. The failure is `Tool call order not satisfied: search_docs -> read_doc`, observed `read_doc -> search_docs`.

Check both passing replays and that failure together:

```bash
python3 examples/pydantic-ai/verify.py
```

`verify.py` exits 0 only when the two passing replays agree and the wrong-order run fails on `call_order`. It does not forward API keys into the RunLedger process. `.github/workflows/ci.yml` runs it on Python 3.11.
