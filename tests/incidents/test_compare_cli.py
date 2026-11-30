import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from xml.etree import ElementTree as ET

import pytest

from runledger.incidents import comparison_report
from runledger.incidents.cli import main


def export(path, count, *, complete=True, maximum=1):
    events = []
    for index in range(count):
        call_id = f"private-call-{index}"
        events.extend([
            {"type": "tool_call", "call_id": call_id, "name": "issue_refund", "args": {}},
            {"type": "business_effect", "call_id": call_id,
             "effect": {"type": "refund", "receipt": f"private-receipt-{index}"}},
            {"type": "tool_result", "call_id": call_id, "ok": True, "result": {}},
        ])
    events.append({"type": "final_output", "output": {"message": "private-customer-message"}})
    data = {
        "schema_version": 1, "effects_complete": complete,
        "input": {"account": "private-account-720"}, "events": events,
        "assertions": [{"id": "refund-limit", "type": "effect_count", "effect_type": "refund",
                        "min": 1, "max": maximum}],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("count,complete,maximum,status", [
    (1, True, 1, "passed"), (2, True, 1, "failed"),
    (1, False, 1, "inconclusive"), (1, True, 2, "incomparable"),
])
def test_comparison_report_and_gate(tmp_path, capsys, count, complete, maximum, status):
    before = export(tmp_path / "private-before.json", 2)
    after = export(tmp_path / "private-after.json", count, complete=complete, maximum=maximum)
    args = ["compare", before, after, "--expect-failure", "refund-limit"]
    for gate in (False, True):
        out = tmp_path / ("gated" if gate else "reported")
        if gate:
            out.mkdir()
        expected = int(gate and status != "passed")
        assert main([*args, "--out", str(out), *(["--gate"] if gate else [])]) == expected
        assert {path.name for path in out.iterdir()} == {"comparison.json", "junit.xml", "report.html"}
        data = json.loads((out / "comparison.json").read_text(encoding="utf-8"))
        assert data["status"] == status
        markup = (out / "report.html").read_text(encoding="utf-8")
        assert status.capitalize() in markup and "refund-limit" in markup
        assert "Recorded activity" in markup
        suite = ET.parse(out / "junit.xml").getroot()
        assert suite.get("tests") == "1" and suite.get("failures") == str(int(status != "passed"))
        captured = capsys.readouterr()
        combined = captured.out + captured.err + "".join(p.read_text(encoding="utf-8") for p in out.iterdir())
        assert "private-" not in combined


def test_invalid_comparison_and_occupied_output_leave_evidence_intact(tmp_path):
    before = export(tmp_path / "before.json", 2)
    after = export(tmp_path / "after.json", 1)
    args = ["compare", before, after, "--expect-failure", "refund-limit"]
    directory = tmp_path / "new"
    assert main(["compare", before, "missing-input", "--expect-failure", "refund-limit",
                 "--out", str(directory)]) == 2
    assert not directory.exists()
    directory.mkdir()
    (directory / "notes").write_text("keep", encoding="utf-8")
    assert main([*args, "--out", str(directory)]) == 2
    assert [p.name for p in directory.iterdir()] == ["notes"]
    assert (directory / "notes").read_text(encoding="utf-8") == "keep"


def test_report_failure_leaves_no_partial_files(tmp_path, monkeypatch):
    before = export(tmp_path / "before.json", 2)
    after = export(tmp_path / "after.json", 1)
    output = tmp_path / "evidence"
    output.mkdir()

    def fail(_comparison):
        raise OSError("interrupted report")

    monkeypatch.setattr(comparison_report, "_html", fail)
    assert main(["compare", before, after, "--expect-failure", "refund-limit", "--out", str(output)]) == 2
    assert list(output.iterdir()) == []
    assert not list(tmp_path.glob(".runledger-compare-*"))


def test_current_directory_keeps_its_identity_and_permissions(tmp_path, monkeypatch):
    before = export(tmp_path / "before.json", 2)
    after = export(tmp_path / "after.json", 1)
    output = tmp_path / "results"
    output.mkdir(mode=0o750)
    original = output.stat()
    monkeypatch.chdir(output)
    assert main(["compare", before, after, "--expect-failure", "refund-limit", "--out", "."]) == 0
    assert os.path.samestat(original, output.stat()) and os.path.samestat(original, Path(".").stat())
    assert stat.S_IMODE(original.st_mode) == stat.S_IMODE(output.stat().st_mode)
    assert {p.name for p in Path(".").iterdir()} == {"comparison.json", "junit.xml", "report.html"}


@pytest.mark.parametrize("replace_report", [False, True])
def test_interrupted_publication_rolls_back_only_its_own_files(tmp_path, monkeypatch, replace_report):
    before = export(tmp_path / "before.json", 2)
    after = export(tmp_path / "after.json", 1)
    output = tmp_path / "results"
    output.mkdir()
    replacement = tmp_path / "replacement.html"
    replacement.write_text("keep me", encoding="utf-8")
    original_open = Path.open

    def interrupt(path, mode="r", *args, **kwargs):
        if path == output / "junit.xml" and mode == "xb":
            assert (output / "comparison.json").is_file() and (output / "report.html").is_file()
            if replace_report:
                replacement.replace(output / "report.html")
            raise OSError("output interrupted")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", interrupt)
    assert main(["compare", before, after, "--expect-failure", "refund-limit", "--out", str(output)]) == 2
    if replace_report:
        assert list(output.iterdir()) == [output / "report.html"]
        assert (output / "report.html").read_text(encoding="utf-8") == "keep me"
    else:
        assert list(output.iterdir()) == []


@pytest.mark.parametrize("already_exists", [False, True])
def test_concurrent_comparisons_publish_one_complete_result(tmp_path, monkeypatch, already_exists):
    before = export(tmp_path / "before.json", 2)
    afters = [export(tmp_path / "repaired.json", 1), export(tmp_path / "still-failing.json", 2)]
    output = tmp_path / "results"
    if already_exists:
        output.mkdir()
    ready = Barrier(2, timeout=10)
    render = comparison_report._html

    def render_together(data):
        ready.wait()
        return render(data)

    def compare(after):
        return main(["compare", before, after, "--expect-failure", "refund-limit", "--out", str(output)])

    monkeypatch.setattr(comparison_report, "_html", render_together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(compare, afters))
    assert sorted(codes) == [0, 2]
    winner = "passed" if codes[0] == 0 else "failed"
    assert json.loads((output / "comparison.json").read_text(encoding="utf-8"))["status"] == winner
    assert f"<strong>{winner.capitalize()}." in (output / "report.html").read_text(encoding="utf-8")
    assert ET.parse(output / "junit.xml").getroot().get("failures") == str(int(winner == "failed"))
