from __future__ import annotations

import json
from copy import deepcopy

import pytest

from runledger.incidents.compare import compare_captures
from runledger.incidents.schema import IncidentError


def capture():
    return {
        "schema_version": 1,
        "input": {"case": {"order_id": "private-order", "attempt": 1}},
        "metadata": {"origin": "private-host"},
        "events": [{"type": "final_output", "output": {"receipt": "private-receipt"}}],
        "assertions": [
            {"id": "lookup", "type": "must_call", "tools": ["private_lookup"]},
            {"id": "receipt", "type": "output_equals", "path": "/receipt", "value": "private-receipt"},
        ],
    }


def pair():
    before = capture()
    after = deepcopy(before)
    after["events"][:0] = [
        {"type": "tool_call", "call_id": "private-id", "name": "private_lookup",
         "args": {"secret": "private-key"}},
        {"type": "tool_result", "call_id": "private-id", "ok": True,
         "result": {"secret": "private-result"}},
    ]
    return before, after


def compare(tmp_path, before, after, rule="lookup"):
    paths = [tmp_path / "private-before.json", tmp_path / "private-after.json"]
    for path, data in zip(paths, (before, after)):
        path.write_text(json.dumps(data), encoding="utf-8")
    return compare_captures(*paths, rule)


def test_same_task_different_path_and_rule_order(tmp_path):
    before, after = pair()
    after["assertions"].reverse()
    after["input"]["case"] = {"attempt": 1, "order_id": "private-order"}
    after["metadata"] = {"origin": "private-second-host"}
    after["events"][1]["ok"] = False
    report = compare(tmp_path, before, after)
    assert report["status"] == "passed"
    assert report["expected_failure"] == "lookup"
    assert report["rules"] == [
        {"id": "lookup", "type": "must_call", "before": "fail", "after": "pass"},
        {"id": "receipt", "type": "output_equals", "before": "pass", "after": "pass"},
    ]
    assert report["before"] == {"tool_calls": 0, "tool_errors": 0, "effects": 0,
                                "effects_complete": False, "completed": True}
    assert report["after"] == {"tool_calls": 1, "tool_errors": 1, "effects": 0,
                               "effects_complete": False, "completed": True}
    assert "private" not in json.dumps(report)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["private-after.json", "private-before.json"]


@pytest.mark.parametrize("changed", [True, 1.0, "1", 2])
def test_different_typed_task_inputs_are_incomparable(tmp_path, changed):
    before, after = pair()
    after["input"]["case"]["attempt"] = changed
    result = compare(tmp_path, before, after)
    assert result["status"] == "incomparable"
    assert result["rules"] == []


@pytest.mark.parametrize("change", ["removed-target", "missing-contract", "empty-contract", "rule-type", "literal", "extra"])
def test_after_cannot_change_the_contract(tmp_path, change):
    before, after = pair()
    before["assertions"][1]["value"] = after["assertions"][1]["value"] = 1
    if change == "removed-target":
        after["assertions"].pop(0)
    elif change == "missing-contract":
        del after["assertions"]
    elif change == "empty-contract":
        after["assertions"] = []
    elif change == "rule-type":
        after["assertions"][0] = {"type": "max_tool_errors", "id": "lookup", "max": 0}
    elif change == "literal":
        after["assertions"][1]["value"] = True
    else:
        after["assertions"].append({"id": "added", "type": "required_output", "fields": ["receipt"]})
    result = compare(tmp_path, before, after)
    assert result["status"] == "incomparable"
    assert result["rules"] == []


@pytest.mark.parametrize("case", ["before-passed", "target-still-fails", "other-rule-fails", "before-crash", "after-crash"])
def test_requires_precise_before_failure_and_healthy_candidate(tmp_path, case):
    before, after = pair()
    if case == "before-passed":
        before = deepcopy(after)
    elif case == "target-still-fails":
        after = deepcopy(before)
    elif case == "other-rule-fails":
        after["events"][-1]["output"] = {}
    else:
        side = before if case == "before-crash" else after
        side["events"][-1] = {"type": "task_error", "message": "private-crash"}
    result = compare(tmp_path, before, after)
    assert result["status"] == "failed"
    assert result["before"]["completed"] == (case != "before-crash")
    assert result["after"]["completed"] == (case != "after-crash")
    assert "private" not in json.dumps(result)


def payment_pair():
    _, after = pair()
    after["assertions"].append({"id": "limit", "type": "effect_count", "effect_type": "charge",
                                "min": 1, "max": 1, "group_by": "order_id"})
    after["effects_complete"] = True
    event = {"type": "business_effect", "call_id": "private-id",
             "effect": {"type": "charge", "order_id": "private-order"}}
    after["events"][1:1] = [event, {"type": "business_effect", "call_id": "private-id",
                                    "effect": {"type": "notification"}}]
    before = deepcopy(after)
    before["events"].insert(1, deepcopy(event))
    return before, after


def test_distinguishes_matching_effects_from_all_ledger_entries(tmp_path):
    before, after = payment_pair()
    report = compare(tmp_path, before, after, "limit")
    assert report["status"] == "passed"
    assert (report["before"]["effects"], report["after"]["effects"]) == (3, 2)
    assert report["rules"][-1] == {
        "id": "limit", "type": "effect_count", "before": "fail", "after": "pass",
        "before_effects": 2, "after_effects": 1,
    }


@pytest.mark.parametrize("side", ["before", "after"])
@pytest.mark.parametrize("evidence", ["ledger", "group"])
def test_incomplete_effect_evidence_never_establishes_a_fix(tmp_path, side, evidence):
    before, after = payment_pair()
    change = before if side == "before" else after
    if evidence == "ledger":
        change["effects_complete"] = False
    else:
        del change["events"][1]["effect"]["order_id"]
    report = compare(tmp_path, before, after, "limit")
    assert report["status"] == "inconclusive"
    assert report["rules"][-1][side] == "inconclusive"
    assert "private" not in json.dumps(report)


def test_undeclared_target_and_noncanonical_input_raise_safe_errors(tmp_path):
    before, after = pair()
    with pytest.raises(IncidentError) as missing:
        compare(tmp_path, before, after, "private-unknown")
    assert "private" not in str(missing.value)
    for invalid in ({"kind": "runledger.production-incident", "incident": before}, {"private-key": 1}):
        with pytest.raises(IncidentError) as malformed:
            compare(tmp_path, before, invalid)
        assert "private" not in str(malformed.value)


def test_invalid_json_and_filesystem_errors_hide_source_details(tmp_path):
    before = tmp_path / "private-source.json"
    before.write_bytes(b'{"private":1,"private":2}')
    with pytest.raises(IncidentError) as invalid:
        compare_captures(before, before, "lookup")
    assert "private" not in str(invalid.value)
    with pytest.raises(IncidentError) as missing:
        compare_captures(tmp_path / "private-missing", before, "lookup")
    assert "private" not in str(missing.value)


def test_another_concrete_failure_before_may_also_be_repaired(tmp_path):
    before, after = pair()
    before["events"][-1]["output"] = {}
    result = compare(tmp_path, before, after)
    assert result["status"] == "passed"
    assert [row["before"] for row in result["rules"]] == ["fail", "fail"]


def test_an_unselected_inconclusive_rule_prevents_passing(tmp_path):
    before, after = pair()
    for capture_data in (before, after):
        capture_data["assertions"].append(
            {"id": "no-charges", "type": "effect_count", "effect_type": "charge", "max": 0}
        )
    result = compare(tmp_path, before, after)
    assert result["status"] == "inconclusive"
    assert result["rules"][0]["before"] == "fail" and result["rules"][0]["after"] == "pass"
    assert result["rules"][-1]["after"] == "inconclusive"
