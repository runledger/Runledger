# Troubleshooting

## Agent printed logs to stdout

Symptoms:

- JSON parse errors
- "Protocol message must be a JSON object"

Fix:

- Write logs to stderr, not stdout.

## Cassette mismatch

Symptoms:

- "Cassette mismatch" errors in run output

Fix:

- Ensure tool name and args match cassette exactly.
- Re-record the cassette in record mode if tool args changed.

## Baseline diff failing unexpectedly

Symptoms:

- Regression checks failing without code changes

Fix:

- Verify the baseline file matches the current suite config.
- Promote a new baseline if behavior change is intentional.

## Redaction removed expected values

Symptoms:

- `[REDACTED]` appears in artifacts or cassettes

Fix:

RunLedger replaces values under sensitive keys such as `password`, `access_token` and `api_key`. It also masks recognized credential patterns in strings. These rules are built in and have no field allowlist.

- Keep credentials out of fixtures and logs.
- If a non-sensitive field matches a rule, choose a more descriptive name. For example, use `tokens_used` for a model usage count instead of `token_count`.
- Regenerate the affected artifacts and check them before sharing.
