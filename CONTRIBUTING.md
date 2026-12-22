# Contributing

Thank you for improving the observatory. Open an issue describing the observed behavior, the expected result and a reproducible data range before a large architectural change.

Run `ruff check backend scripts`, `python -m pytest -q -m 'not regtest'`, `npm run lint`, `npm run typecheck`, `npm run build`, and the Playwright tests for affected areas. Regtest work should run the separate `-m regtest` test against an official Bitcoin Core binary. Live external-provider tests must remain separate from deterministic CI tests and must respect rate limits.

Every new metric should define its source, observation window, formula, units, missing-data behavior, attribution confidence and failure mode in `docs/methodology.md`. Do not insert synthetic values into the production UI or treat pool tags, IP geolocation or user agents as verified ownership or identity. Keep private keys and production RPC credentials out of issues, logs and commits.

Use focused commits. Include a test that checks the failure mode when changing consensus-adjacent mathematics, reorganization logic, source parsing or security boundaries. Screenshots in README must come from the implemented app with real data and should be regenerated after material UI changes.
