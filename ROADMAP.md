# Roadmap

Near-term only. These are gaps in the current tree, not a feature list.

- Remove the token and cost rows from the HTML case detail ([#16](https://github.com/runledger/Runledger/issues/16)). `src/runledger/artifacts/report.py` prints them, and the runner never records those values. `runledger doctor` already warns that the matching budget fields are not enforced. Do not turn them into gates.
- Pin the version in the workflow `runledger init` writes ([#18](https://github.com/runledger/Runledger/issues/18)). `render_init_workflow` in `src/runledger/cli.py` installs `runledger` with no version. `docs/ci.md` pins a release.
- Correct `docs/troubleshooting.md` ([#17](https://github.com/runledger/Runledger/issues/17)). It tells readers to whitelist redaction fields. `runledger.util.redaction` has no allowlist.

`runledger init --language python` and `runledger init --language node` already write a protocol demo. An OpenAI SDK template, a LangGraph template, a plugin system, and a pull-request comment bot are not in the tree and are not scheduled here.
