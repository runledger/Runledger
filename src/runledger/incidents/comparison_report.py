"""Standalone reports for aggregate evidence from two incident captures."""
from __future__ import annotations

import json
import os
import tempfile
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET


def _html(comparison: dict) -> str:
    def cell(value: object) -> str:
        if isinstance(value, bool):
            return "Yes" if value else "No"
        return escape(str(value))

    def outcome(rule: dict, side: str) -> str:
        status = cell(rule[side])
        count = rule.get(f"{side}_effects")
        if count is None:
            return status
        noun = "effect" if count == 1 else "effects"
        return f"{status} ({cell(count)} {noun})"

    metrics = [
        ("Completed with final output", "completed"),
        ("Tool calls", "tool_calls"),
        ("Tool errors", "tool_errors"),
        ("Recorded business effects", "effects"),
        ("Exporter declares the effect ledger complete", "effects_complete"),
    ]
    totals = "".join(
        f'<tr><th scope="row">{label}</th><td>{cell(comparison["before"][key])}</td>'
        f'<td>{cell(comparison["after"][key])}</td></tr>'
        for label, key in metrics
    )
    rules = "".join(
        f'<tr><th scope="row">{cell(rule["id"])}</th><td>{cell(rule["type"])}</td>'
        f'<td>{outcome(rule, "before")}</td><td>{outcome(rule, "after")}</td></tr>'
        for rule in comparison["rules"]
    )
    rule_table = (
        '<table><caption>Rule outcomes</caption><thead><tr><th scope="col">Rule</th>'
        '<th scope="col">Type</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>'
        f'<tbody>{rules}</tbody></table>'
    ) if rules else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RunLedger incident comparison</title>
<style>
body {{ margin: 2rem auto; max-width: 55rem; padding: 0 1rem; font: 1rem/1.5 system-ui, sans-serif; color: #172536; }}
table {{ width: 100%; border-collapse: collapse; margin: 1.5rem 0; }}
caption {{ text-align: left; font-weight: bold; font-size: 1.2rem; }}
th, td {{ padding: .5rem; text-align: left; border-bottom: 1px solid #adbac7; overflow-wrap: anywhere; }}
code {{ overflow-wrap: anywhere; }}
</style></head><body><main>
<h1>Incident comparison</h1>
<p><strong>{cell(comparison["status"].capitalize())}.</strong> {cell(comparison["reason"])}</p>
<p>Expected failure in the original capture: <code>{cell(comparison["expected_failure"])}</code></p>
{rule_table}
<table><caption>Recorded activity</caption><thead><tr><th scope="col">Measure</th>
<th scope="col">Before</th><th scope="col">After</th></tr></thead><tbody>{totals}</tbody></table>
<p>The results describe the two supplied captures. Confirm that the inputs, fault conditions,
and provider records are comparable before attributing the outcome to a repair.</p>
</main></body></html>
"""


def _write_reports(directory: Path, comparison: dict) -> None:
    passed = comparison["status"] == "passed"
    suite = ET.Element("testsuite", name="incident-comparison", tests="1", failures="0" if passed else "1")
    case = ET.SubElement(suite, "testcase", name="captured-rule-transition")
    if not passed:
        ET.SubElement(case, "failure", message=comparison["reason"], type=comparison["status"])
    reports = {
        "comparison.json": (json.dumps(comparison, indent=2, allow_nan=False) + "\n").encode("utf-8"),
        "report.html": _html(comparison).encode("utf-8"),
        "junit.xml": ET.tostring(suite, encoding="utf-8", xml_declaration=True),
    }

    # Writers claim comparison.json first and release it last on rollback.
    # Exclusive creation also protects an unrelated file added during the run.
    created = {}
    try:
        for name, content in reports.items():
            path = directory / name
            with path.open("xb") as stream:
                created[path] = os.fstat(stream.fileno())
                stream.write(content)
    except BaseException:
        for path, identity in reversed(created.items()):
            try:
                if os.path.samestat(identity, path.lstat()):
                    path.unlink()
            except FileNotFoundError:
                pass
        raise


def write_comparison(directory: Path, comparison: dict) -> None:
    """Preserve existing directories and publish new destinations by rename."""
    directory = directory.absolute()
    if directory.is_symlink():
        raise FileExistsError
    if directory.exists():
        if not directory.is_dir() or any(directory.iterdir()):
            raise FileExistsError
        _write_reports(directory, comparison)
        return

    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".runledger-compare-", dir=directory.parent) as temp:
        staged = Path(temp) / "reports"
        staged.mkdir(mode=0o700)
        _write_reports(staged, comparison)
        if directory.exists() or directory.is_symlink():
            raise FileExistsError
        staged.rename(directory)
