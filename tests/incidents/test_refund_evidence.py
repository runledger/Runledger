import copy

import pytest

from runledger.incidents import verify_fix
from runledger.incidents.cli import main


@pytest.mark.parametrize("change", ["same-receipt", "missing-receipt", "wrong-receipt-returned"])
def test_refund_mapping_identifies_two_distinct_payments(change):
    incident = verify_fix.read(verify_fix.REFUND_EXAMPLE / "production-example.json")
    effects = [event["effect"] for event in incident["events"] if event["type"] == "business_effect"]
    response = [event["result"] for event in incident["events"] if event["type"] == "tool_result"][-1]
    if change == "same-receipt":
        response["refund_id"] = effects[1]["refund_id"] = effects[0]["refund_id"]
    elif change == "missing-receipt":
        effects[0].pop("refund_id")
    else:
        response["refund_id"] = effects[0]["refund_id"]

    assert not verify_fix.matches_model(incident, verify_fix.get_scenario("timeout-after-commit"))


def test_regression_accepts_fresh_call_ids_and_preserves_original_traces(tmp_path):
    source = (verify_fix.REFUND_EXAMPLE / "agent.py").read_text(encoding="utf-8")
    adapter = tmp_path / "candidate.py"
    adapter.write_text("from uuid import uuid4\n" + source.replace('f"adapter-{call_number}"', "uuid4().hex"),
                       encoding="utf-8")
    out = tmp_path / "results"
    assert main(["verify-fix", "--out", str(out), "--agent-script", str(adapter)]) == 0
    cases = verify_fix.read(out / "comparison/comparison.json")["scenarios"]
    first = next(item["after"] for item in cases if item["id"] == "timeout-after-commit")
    second = verify_fix.read(out / "regression/result.json")
    first_ids = [event["call_id"] for event in first["trace"] if event["type"] == "tool_call"]
    second_ids = [event["call_id"] for event in second["trace"] if event["type"] == "tool_call"]
    assert first_ids and len(first_ids) == len(second_ids)
    assert set(first_ids).isdisjoint(second_ids)

    wrong_link = copy.deepcopy(second)
    last_response = [event for event in wrong_link["trace"] if event["type"] == "tool_result"][-1]
    last_response["call_id"] = second_ids[0]
    assert verify_fix._comparable_result(wrong_link) != verify_fix._comparable_result(first)

    wrong_amount = copy.deepcopy(second)
    wrong_amount["effects"][0]["amount_cents"] += 100
    assert verify_fix._comparable_result(wrong_amount) != verify_fix._comparable_result(first)
