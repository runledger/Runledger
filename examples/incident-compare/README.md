# Compare a $73 refund before and after a fix

The two fictional exports describe the same approved refund request and timeout. In the original run, the first $73 refund committed before the response timed out. The agent retried with a new idempotency key and committed another $73. In the candidate run, the agent used the original key to look up the refund receipt. Its own payment audit log contained one $73 refund.

| Evidence | Original | Candidate |
| --- | --- | --- |
| Action after timeout | Issue another refund | Look up the existing refund |
| Audited refunds | 2 ($146 total) | 1 ($73 total) |
| Final status | `refunded` | `refunded` |
| Exactly one refund per order | Fail | Pass |

## Run the comparison

Use an empty directory and an active Python 3.9+ environment. Save the two
version-pinned captures as [before.json](https://raw.githubusercontent.com/runledger/Runledger/v0.5.0/examples/incident-compare/before.json) and
[after.json](https://raw.githubusercontent.com/runledger/Runledger/v0.5.0/examples/incident-compare/after.json). You can also download them from the
[website walkthrough](https://runledger.io/incident-replay#compare-captures).

To install the CLI, fetch the example files, and run the comparison from a terminal:

```sh
python -m pip install "runledger==0.5.0"
python -c "from urllib.request import urlretrieve; urlretrieve('https://raw.githubusercontent.com/runledger/Runledger/v0.5.0/examples/incident-compare/before.json', 'before.json')"
python -c "from urllib.request import urlretrieve; urlretrieve('https://raw.githubusercontent.com/runledger/Runledger/v0.5.0/examples/incident-compare/after.json', 'after.json')"
runledger incident compare before.json after.json --expect-failure one-refund-per-order --out results --gate
```

If you already downloaded the files, skip the two download commands. In a
`v0.5.0` source checkout, the same files are under `examples/incident-compare/`.

The command should exit 0. Open `results/report.html` for the before/after rule outcomes, read `results/comparison.json` for their machine-readable equivalents, and collect `results/junit.xml` for the aggregate CI gate. For a failing control, supply `before.json` as both inputs and choose a fresh output directory. The original duplicate persists and the gate exits 1.

## Use your own captures

Collect one export per run. Reset the test order and provider state before the candidate run, submit the same task input, and apply the same timeout or fault. Keep the assertions fixed and record each run's committed effects from its own provider audit ledger. The candidate can call a different tool or return a different receipt.

Pass the two raw version-1 exports directly. Each export includes the complete task input and rule definitions. The comparison checks these locally and writes rule outcomes and aggregate evidence. Keep the raw captures on your machine. Capture design, fault injection, and the completeness of the provider ledger remain the responsibility of the test owner. The comparison reads the recorded evidence without running an agent or payment tool. See the [production incident guide](../../docs/production-incidents.md#compare-two-recorded-runs).
