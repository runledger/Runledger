"""Compare observed rule outcomes in two local canonical captures of one task."""
from __future__ import annotations

from pathlib import Path

from .importer import normalize_export
from .replay import evaluate_incident
from .schema import IncidentError, canonical, read_json


def _summary(incident: dict) -> dict:
    events = incident["events"]
    return {
        "tool_calls": sum(event["type"] == "tool_call" for event in events),
        "tool_errors": sum(event["type"] == "tool_result" and not event["ok"] for event in events),
        "effects": sum(event["type"] == "business_effect" for event in events),
        "effects_complete": incident["effects_complete"],
        "completed": events[-1]["type"] == "final_output",
    }


def _rule_results(original: dict, candidate: dict) -> list[dict]:
    """Keep matching event counts as reported by the exporter, without inferring provider state."""
    try:
        before_checks = evaluate_incident(original)["assertions"]
        after_checks = {check["id"]: check for check in evaluate_incident(candidate)["assertions"]}
    except (ValueError, TypeError, OverflowError):
        # Evaluator diagnostics can contain source pointer segments or scalar values.
        raise IncidentError("A declared rule could not be evaluated on the captured structure") from None
    rows = []
    for first in before_checks:
        second = after_checks[first["id"]]
        row = {"id": first["id"], "type": first["type"]}
        for side, check in (("before", first), ("after", second)):
            row[side] = check["status"]
            if check["type"] in {"effect_count", "effect_matches"}:
                row[side + "_effects"] = check["actual"]["total"]
                if check["actual"].get("missing_group"):
                    row[side] = "inconclusive"
        rows.append(row)
    return rows


def compare_captures(before: Path, after: Path, expect_failure: str) -> dict:
    """Compare original typed inputs and rules in memory; publish only counts and statuses."""
    original = normalize_export(read_json(before))
    contract = {rule["id"]: rule for rule in original["assertions"]}
    if not isinstance(expect_failure, str) or expect_failure not in contract:
        raise IncidentError("The expected failure must name a rule declared in the before capture")

    raw_after = read_json(after)
    # A canonical export may omit assertions when its caller supplies the rules.
    # Validate its events with the original contract, but record the missing declaration.
    missing_contract = isinstance(raw_after, dict) and (
        "assertions" not in raw_after or raw_after["assertions"] == []
    )
    candidate = normalize_export(raw_after, original["assertions"] if missing_contract else None)
    candidate_contract = {rule["id"]: rule for rule in candidate["assertions"]}
    result = {
        "schema_version": 1,
        "expected_failure": expect_failure,
        "before": _summary(original),
        "after": _summary(candidate),
        "rules": [],
    }

    # Canonical serialization preserves distinctions that Python equality drops,
    # such as true versus 1 and 1 versus 1.0, throughout nested values.
    if canonical(original["input"]) != canonical(candidate["input"]):
        status, reason = "incomparable", "The captures have different task inputs."
    elif missing_contract or canonical(contract) != canonical(candidate_contract):
        status, reason = "incomparable", "The captures declare different assertion contracts."
    else:
        result["rules"] = _rule_results(original, candidate)
        target = next(rule for rule in result["rules"] if rule["id"] == expect_failure)
        if not result["before"]["completed"] or not result["after"]["completed"]:
            status, reason = "failed", "Both captures must finish with a final output."
        elif any("inconclusive" in (rule["before"], rule["after"]) for rule in result["rules"]):
            status, reason = "inconclusive", "An effect rule lacks a complete ledger or required field evidence."
        elif target["before"] != "fail":
            status, reason = "failed", "The selected rule already passed in the before capture."
        elif any(rule["after"] != "pass" for rule in result["rules"]):
            status, reason = "failed", "One or more rules failed in the after capture."
        else:
            status, reason = "passed", "The selected rule failed before, and every rule passed after."

    return {**result, "status": status, "reason": reason}
