# CI Setup (GitHub Actions)

## Using the CLI directly

```yaml
name: runledger-evals
on:
  pull_request:

jobs:
  evals:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Install RunLedger
        run: |
          python -m pip install --upgrade pip
          python -m pip install "runledger==0.5.0"
      - name: Run deterministic evals
        run: runledger run ./evals/demo --mode replay --baseline baselines/demo.json
      - name: Upload artifacts
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: runledger-artifacts
          path: runledger_out/**
```

## Gate a refund adapter on pull requests

Commit your Python JSONL adapter, then save the following as
`.github/workflows/refund-check.yml`. Replace `refund_agent.py` with its path.
If the adapter imports your application, install its dependencies in the same
environment before running the check.

```yaml
name: Refund regression
on: pull_request

jobs:
  refund-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: python -m pip install "runledger==0.5.0"
      - run: runledger incident verify-fix --agent-script refund_agent.py --out results
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: refund-evidence
          path: results/
```

The command exits nonzero when the adapter fails the check. Configure
`refund-check` as a required status check to block merges on failure. In a JUnit
publisher, select `results/junit.xml` to read the overall result. The nested
JUnit files include the deliberately reproduced failures.

## Using the composite action

```yaml
name: runledger-evals
on:
  pull_request:

jobs:
  evals:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - id: evals
        uses: runledger/Runledger@v0.5.0
        with:
          path: ./evals/demo
          mode: replay
          package: runledger==0.5.0
      - name: Read action outputs
        run: |
          echo "result=${{ steps.evals.outputs.result }}"
          echo "exit-code=${{ steps.evals.outputs.exit-code }}"
          echo "artifacts-path=${{ steps.evals.outputs.artifacts-path }}"
```

`result` is `pass` when the process exits 0 and `fail` otherwise. `exit-code` is that process status. `artifacts-path` is the upload path with a trailing `/**` removed (`runledger_out` by default). The action uploads `runledger_out/**` on success and on failure.

Pin both the action tag and `package` for a repeatable installation. Without `package`, the action installs the latest RunLedger version available on PyPI.

`runledger init` writes `.github/workflows/runledger.yml` for the CLI path above. This repo's `.github/workflows/action-self-test.yml` runs the action with `uses: ./`.

If `suite.yaml` includes `baseline_path` and you omit `baseline`, RunLedger compares against that file. `runledger/Runledger@v0.5.0` also accepts `baseline` when you want to override the suite file. That tag sets `result`, `exit-code`, and `artifacts-path`, and a failing run fails the job.

## Verify setup and deliberate regressions

The 0.5.0 CLI also provides `runledger doctor` and `runledger verify`. See [setup and regression verification](setup-verification.md) for the versioned example checkout and plan format. The package installs the CLI; it does not install repository examples.

For a plan committed with your own suite, run `runledger verify ./evals/my-suite`. Collect `**/verification.junit.xml` as the verification gate and upload the entire evidence directory for diagnostics. Raw `probe.junit.xml` files intentionally include the failures being tested and should not be counted as separate CI failures. The composite action above invokes `runledger run`; invoke `runledger verify` directly when you want planned negative tests and recovery checks.
