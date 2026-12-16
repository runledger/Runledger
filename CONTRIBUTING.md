# Contributing

Thanks for contributing to RunLedger.

## Development setup

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
runledger --help
```

On Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
runledger --help
```

## Tests

CI runs the test suite and the checked-in demo:

```bash
pytest
runledger run examples/evals/demo --mode replay --baseline baselines/demo.json
```

`ruff` and `mypy` are installed with the `dev` extra. The GitHub Actions workflow runs `pytest` and the demo replay, not the linters. Run `pytest` before opening a pull request.

Run `npm ci` with Node.js installed to include the HTML report DOM security test in local `pytest` runs. That test is skipped when Node.js or its test-only `jsdom` dependency is unavailable. CI installs both. Node.js is not required to use the Python CLI.

## Docs and claims

Describe gates the runner enforces:

- output schema (`json_schema`, `required_fields`)
- tool order (`call_order`, `must_call`, `must_not_call`)
- `max_tool_calls`, `max_wall_ms`, and `max_tool_errors`

`tests/docs/test_public_claims.py` checks the public docs. Replay returns recorded results only for requests sent through the JSONL tool protocol. Independent model or network calls inside the agent remain live, so do not promise offline execution without an adapter that also captures or replaces those calls. The included demo needs no live model or API keys. `record` and `live` execute the configured tools.

## Good first issues

Near-term work is in `ROADMAP.md`. Open tasks that fit a first change:

- [#16](https://github.com/runledger/Runledger/issues/16) — remove unused token and cost rows from the HTML report
- [#17](https://github.com/runledger/Runledger/issues/17) — correct the redaction troubleshooting text
- [#18](https://github.com/runledger/Runledger/issues/18) — pin the version in the workflow `runledger init` writes

The repository already has a [good first issue](https://github.com/runledger/Runledger/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) label for these.

## Pull requests

- Keep the change focused.
- Add or update tests when behavior changes.
- Do not bump the version in `pyproject.toml` or `src/runledger/__init__.py` unless you are publishing a release.

## Security

Report security issues using `SECURITY.md`.

## Code of conduct

See `CODE_OF_CONDUCT.md`.
