"""Replay the Pydantic AI example and confirm the deliberate tool-order failure."""

from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROMPT = "How do I reset my password?"
PINNED = {"pydantic-ai": "2.79.0", "pydantic-ai-slim": "2.79.0"}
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
    environment["PYDANTIC_AI_NO_BANNER"] = "1"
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


def _calls(events: list[dict[str, object]]) -> list[tuple[str, dict[str, object]]]:
    calls = []
    for event in events:
        if event.get("type") == "tool_call":
            calls.append((event["name"], event["args"]))
    return calls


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
    pass_runs = []
    for index in range(2):
        result = _run("pass", output / f"pass-{index + 1}")
        case = result["case"]
        calls = _calls(result["events"])
        boundary = _boundary(result["events"])
        final = next(event["output"] for event in result["events"] if event["type"] == "final_output")
        if result["exit_code"] != 0 or case["status"] != "pass":
            raise SystemExit(f"pass replay failed: {case.get('failure_reason')}")
        if calls != [
            ("search_docs", {"q": PROMPT}),
            ("read_doc", {"doc_id": expected["source"]}),
        ]:
            raise SystemExit(f"unexpected tool sequence: {calls}")
        if final != expected:
            raise SystemExit(f"unexpected final output: {final}")
        if boundary.get("live_provider_call") is not False:
            raise SystemExit(f"model boundary was not the offline FunctionModel: {boundary}")
        if not str(boundary.get("agent", "")).startswith("pydantic_ai"):
            raise SystemExit(f"agent was not pydantic-ai: {boundary}")
        if boundary.get("model") != "pydantic_ai.models.function.FunctionModel":
            raise SystemExit(f"model was not FunctionModel: {boundary}")
        regression = result["summary"].get("regression") or {}
        if regression.get("passed") is not True:
            raise SystemExit(f"baseline comparison failed: {regression}")
        pass_runs.append(calls)
    if pass_runs[0] != pass_runs[1]:
        raise SystemExit("two passing replays did not make the same tool calls")

    failed = _run("wrong-order", output / "wrong-order")
    case = failed["case"]
    failures = [item["type"] for item in case.get("failed_assertions") or []]
    observed = [name for name, _args in _calls(failed["events"])]
    if failed["exit_code"] != 1 or case["status"] != "fail":
        raise SystemExit(
            f"wrong-order exited {failed['exit_code']} with status {case['status']}; "
            "expected call_order to fail the run"
        )
    if "call_order" not in failures:
        raise SystemExit(f"wrong-order failed for {failures or case.get('failure_reason')}, not call_order")
    if observed != ["read_doc", "search_docs"]:
        raise SystemExit(f"wrong-order tool sequence was {observed}")
    print("PASS: 2/2 replays; call_order caught read_doc -> search_docs")
    print(f"Evidence: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
