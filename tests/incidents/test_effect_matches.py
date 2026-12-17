"""Audited effect matching for the $73 example and other incident captures."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from runledger.incidents.cli import main
from runledger.incidents.importer import import_incident, normalize_export
from runledger.incidents.replay import evaluate_incident
from runledger.incidents.schema import IncidentError, read_json, validate_rules

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "incident-compare"


def example(side="after"):
    return read_json(EXAMPLE / f"{side}.json")


def match(data):
    result = evaluate_incident(normalize_export(data))
    return next(check for check in result["assertions"] if check["type"] == "effect_matches")


@pytest.mark.parametrize("key", ["input_fields", "output_fields"])
@pytest.mark.parametrize("fields", [
    [], "order_id", [None], [{}], ["a", "a"], ["/nested/path"], [f"k{i}" for i in range(31)],
])
def test_match_fields_are_bounded_unique_identifiers(key, fields):
    rule = example()["assertions"][-1]
    with pytest.raises(IncidentError):
        validate_rules([{**rule, key: fields}])


@pytest.mark.parametrize("change,expected", [
    ("valid", "passed"), ("amount", "failed"), ("order", "failed"), ("currency", "failed"),
    ("missing-receipt", "failed"), ("null-receipt", "failed"), ("wrong-receipt", "failed"),
    ("extra-order", "failed"), ("missing-evidence", "inconclusive"), ("incomplete", "inconclusive"),
])
def test_example_rejects_incorrect_refunds_despite_passing_count_and_status(tmp_path, change, expected):
    candidate = example()
    events = candidate["events"]
    effect = events[1]["effect"]
    final = events[-1]["output"]
    if change == "amount":
        effect["amount_cents"] = 1
    elif change == "order":
        effect["order_id"] = "private-different-order"
    elif change == "currency":
        effect["currency"] = "EUR"
    elif change == "missing-receipt":
        del final["refund_id"]
    elif change == "null-receipt":
        final["refund_id"] = None
    elif change == "wrong-receipt":
        final["refund_id"] = "private-wrong-receipt"
    elif change == "extra-order":
        extra = deepcopy(events[1])
        extra["effect"]["order_id"] = "private-extra-order"
        events.insert(2, extra)
    elif change == "missing-evidence":
        del effect["amount_cents"]
    elif change == "incomplete":
        del candidate["effects_complete"]
    after = tmp_path / "after.json"
    after.write_text(json.dumps(candidate), encoding="utf-8")
    out = tmp_path / "result"
    code = main(["compare", str(EXAMPLE / "before.json"), str(after), "--expect-failure",
                 "one-refund-per-order", "--gate", "--out", str(out)])
    assert code == int(expected != "passed")
    report = read_json(out / "comparison.json")
    assert report["status"] == expected
    checks = {row["id"]: row for row in report["rules"]}
    assert checks["refund-status"]["after"] == "pass"
    if change != "incomplete":
        assert checks["one-refund-per-order"]["after"] == "pass"
    assert checks["refund-matches-request"]["before"] == "fail"
    assert checks["refund-matches-request"]["after"] == {
        "passed": "pass", "failed": "fail", "inconclusive": "inconclusive"
    }[expected]
    for artifact in out.iterdir():
        content = artifact.read_text(encoding="utf-8")
        assert "private-" not in content and "refund-after-" not in content and "order-example-" not in content


@pytest.mark.parametrize("requested,recorded", [
    (1, True), (False, 0), (7300, "7300"), (7300, 7300.0), (None, None),
    ("", ""), ("  ", "  "), ([1], [1]), ({}, {}),
])
def test_request_and_ledger_need_matching_typed_scalars(requested, recorded):
    data = example()
    data["input"]["amount_cents"] = requested
    data["events"][1]["effect"]["amount_cents"] = recorded
    assert not match(data)["passed"]


@pytest.mark.parametrize("receipt", [None, "", "   ", 42, False, {}, []])
def test_receipt_must_be_nonblank_text_even_if_values_are_equal(receipt):
    data = example()
    data["events"][1]["effect"]["refund_id"] = data["events"][-1]["output"]["refund_id"] = receipt
    assert match(data)["status"] == "inconclusive"


def test_rule_selects_only_declared_effect_type_and_uses_captured_evidence():
    data = example()
    events = data["events"]
    events.insert(2, {"type": "business_effect", "call_id": "after-1", "effect": {"type": "email"}})
    assert match(data)["status"] == "pass"
    del events[1]
    assert match(data)["status"] == "fail"  # Tool result alone includes a receipt.
    data["effects_complete"] = False
    assert match(data)["status"] == "inconclusive"


def test_missing_original_evidence_cannot_establish_a_repair(tmp_path):
    data = example("before")
    del data["events"][1]["effect"]["currency"]
    before = tmp_path / "before.json"
    before.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "out"
    assert main(["compare", str(before), str(EXAMPLE / "after.json"), "--expect-failure",
                 "one-refund-per-order", "--gate", "--out", str(out)]) == 1
    assert read_json(out / "comparison.json")["status"] == "inconclusive"


def test_import_checks_aliases_without_changing_effect_outcome(tmp_path):
    path = EXAMPLE / "after.json"
    bundle = import_incident(path)
    assert bundle["incident"]["assertions"] == example()["assertions"]
    assert "refund-after-201" not in json.dumps(bundle)
    assert evaluate_incident(bundle["incident"])["passed"]

    data = example()
    data["input"]["order_id"] = 123456
    data["events"][1]["effect"]["order_id"] = "123456"
    assert match(data)["status"] == "fail"
    source = tmp_path / "source.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(IncidentError, match="Redaction would change an effect match"):
        import_incident(source)


def test_distinct_redacted_order_ids_still_fail_inspection(tmp_path):
    data = example()
    data["events"][1]["effect"]["order_id"] = "some-other-order"
    source = tmp_path / "source.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    imported = import_incident(source)["incident"]
    assert "some-other-order" not in json.dumps(imported)
    assert evaluate_incident(imported)["assertions"][-1]["status"] == "fail"


def test_redaction_cannot_turn_blank_receipts_into_matching_evidence(tmp_path):
    data = example()
    data["events"][1]["effect"]["refund_id"] = data["events"][-1]["output"]["refund_id"] = "    "
    source = tmp_path / "source.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(IncidentError, match="Redaction would change an effect match"):
        import_incident(source)


def test_existing_presence_rule_keeps_its_0_5_semantics():
    data = example()
    data["assertions"][-1] = {"id": "has-receipt", "type": "required_output", "fields": ["refund_id"]}
    data["events"][-1]["output"]["refund_id"] = None
    assert evaluate_incident(normalize_export(data))["passed"]
