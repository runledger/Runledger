"""Replay the LangGraph example and confirm the deliberate tool-call budget failure."""

from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROMPT = "How do I reset my password?"
PINNED = {
    "langgraph": "1.2.25",
    "langgraph-prebuilt": "1.1.3",
    "langchain-core": "1.9.2",
    "langsmith": "0.16.9",
}
KEEP_ENV = {
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "HOME",
    "USERPROFILE",
    "TMP",
    "TEMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
}


def _expected_output() -> dict[str, str]:
    entries = [
        json.loads(line)
        for line in (ROOT / "cassettes" / "password-reset.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_tool = {entry["tool"]: entry["result"] for entry in entries}
    return {
        "category": "account",
        "reply": by_tool["read_doc"]["body"],
        "source": by_tool["search_docs"]["hits"][0]["id"],
    }


def _run(scenario: str, destination: Path) -> dict[str, object]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in KEEP_ENV
    }
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["LANGCHAIN_TRACING_V2"] = "false"
    environment["LANGCHAIN_TRACING"] = "false"
    environment["LANGSMITH_TRACING_V2"] = "false"
    environment["LANGSMITH_TRACING"] = "false"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "runledger",
            "run",
            str(ROOT / "evals" / scenario),
            "--mode",
            "replay",
            "--output-dir",
            str(destination),
        ],
        cwd=ROOT.parents[1],
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
    )
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "console.txt").write_text(completed.stdout + completed.stderr, encoding="utf-8")
    summaries = list(destination.rglob("summary.json"))
    if len(summaries) != 1:
        raise RuntimeError(
            f"{scenario}: expected one summary, found {len(summaries)}. See {destination / 'console.txt'}"
        )
    summary_path = summaries[0]
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    events = [
        json.loads(line)
        for line in summary_path.with_name("run.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {
        "exit_code": completed.returncode,
        "summary": summary,
        "events": events,
        "case": summary["cases"][0],
    }


def _boundary(events: list[dict[str, object]]) -> dict[str, object]:
    for event in events:
        if event.get("type") == "log" and event.get("message") == "model boundary":
            data = event.get("data")
            if isinstance(data, dict):
                return data
    raise RuntimeError("model boundary log was not recorded")


def _calls(events: list[dict[str, object]]) -> list[str]:
    return [event["name"] for event in events if event.get("type") == "tool_call"]


def main() -> int:
    for distribution, version in PINNED.items():
        installed = importlib.metadata.version(distribution)
        if installed != version:
            raise SystemExit(f"{distribution} {installed} is installed; this example pins {version}")
    output = ROOT / "runledger_out" / "verify"
    if output.exists():
        raise SystemExit(f"{output} already exists; remove it or run elsewhere")
    output.mkdir(parents=True)
    expected = _expected_output()
    sequences = []
    for index in range(2):
        result = _run("pass", output / f"pass-{index + 1}")
        case = result["case"]
        calls = _calls(result["events"])
        boundary = _boundary(result["events"])
        final = next(event["output"] for event in result["events"] if event["type"] == "final_output")
        if result["exit_code"] != 0 or case["status"] != "pass":
            raise SystemExit(f"pass replay failed: {case.get('failure_reason')}")
        if calls != ["search_docs", "read_doc"]:
            raise SystemExit(f"unexpected tool sequence: {calls}")
        if final != expected:
            raise SystemExit(f"unexpected final output: {final}")
        graph = str(boundary.get("compiled_graph", ""))
        if not graph.startswith("langgraph."):
            raise SystemExit(f"compiled graph was not LangGraph: {boundary}")
        if "GenericFakeChatModel" not in str(boundary.get("model", "")):
            raise SystemExit(f"model was not GenericFakeChatModel: {boundary}")
        if boundary.get("live_provider_call") is not False:
            raise SystemExit(f"model boundary claimed a live provider call: {boundary}")
        regression = result["summary"].get("regression") or {}
        if regression.get("passed") is not True:
            raise SystemExit(f"baseline comparison failed: {regression}")
        sequences.append(calls)
    if sequences[0] != sequences[1]:
        raise SystemExit("two passing replays did not make the same tool calls")

    failed = _run("extra-tool", output / "extra-tool")
    case = failed["case"]
    calls = _calls(failed["events"])
    results = [event for event in failed["events"] if event.get("type") == "tool_result"]
    budget = [
        item.get("field")
        for event in failed["events"]
        if event.get("type") == "budget_failure"
        for item in event.get("failures", [])
    ]
    if failed["exit_code"] != 1 or case["status"] != "fail":
        raise SystemExit(
            f"extra-tool exited {failed['exit_code']} with status {case['status']}; "
            "expected max_tool_calls to fail the run"
        )
    if "max_tool_calls" not in budget and "max_tool_calls" not in str(case.get("failure_reason")):
        raise SystemExit(f"extra-tool failed for {case.get('failure_reason')}, not max_tool_calls")
    if calls != ["search_docs", "read_doc", "search_docs"]:
        raise SystemExit(f"extra-tool sequence was {calls}")
    if len(results) != 2:
        raise SystemExit(
            f"expected 2 tool results before the budget stop, saw {len(results)}"
        )
    print("PASS: 2/2 replays; max_tool_calls caught the third search_docs call")
    print(f"Evidence: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
