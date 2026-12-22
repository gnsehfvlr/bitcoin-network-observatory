# Supported scope and roadmap

The project is a working early release. This list is intentionally candid; an item below is not presented as implemented elsewhere.

## Data limits

- Lightweight mode indexes a bounded recent block window. The manual 2016-header validation run does not constitute full blockchain indexing.
- The public Mempool.space API enforces rate limits; no numeric quota is assumed. Its pool labels and hashrate methods may differ from the local calculation.
- A public node crawler sees reachable endpoints, not every Bitcoin node. Tor, I2P, NAT, firewalls and outbound-only nodes leave gaps. One endpoint does not prove one independent operator.
- DB-IP Lite country and ASN attribution is an IP-based estimate. The free data has reduced precision. Tor/I2P physical locations are not inferred.
- Coinbase tags can be absent, shared or spoofed. Pool block share is not mining equipment ownership or sustained control.
- Mainnet chainwork from Core, Mainnet RPC cross-check, and a second independent public block source were unavailable in development. Regtest validates the adapter and reorganization logic, but not Mainnet node sync.
- The current difficulty simulator is a scenario, not an exact future consensus result. Future block timestamps and hashpower are unknown.
- USD mining revenue uses the latest spot price applied to an observed BTC total; it is not historical realized revenue, hashprice, or profitability.

## Feature limits

- No full historical node-churn, version-adoption or geographic timeline is reconstructed from a latest snapshot.
- No composite decentralization/security score or numeric 51% attack probability is issued. Raw dimensions are shown separately.
- The block-spacing anomaly screen is exploratory. Other requested anomaly families need longer history and source-change handling.
- The event feed and RSS support observed block events, but persistent per-user alert rules, webhooks, Telegram/Discord delivery, cooldown management and confirmation workflows are not implemented.
- The briefing is deterministic and rule-based; no external AI API is integrated.
- The report generator covers the current indexed window. Specialized weekly/monthly research reports and chart-embedded PDF design remain future work.
- No historical full-chain fee database, mempool monitoring or ZMQ stream is included. Polling provides near-real-time updates based on source cadence.
- No observed node IP or peer address is exposed to users. This intentionally limits individual-node drill-down.
- Docker image builds are defined, but a clean Docker runtime test was not possible on the development host without Docker installed. CI image builds and runtime behavior require verification after publication.
- GitHub Actions status and a v1.0.0 release must be checked after publication. The current early release should not be labelled v1.0.0 until the broader acceptance criteria are met.

## Planned work

1. Obtain a synced Mainnet Core node for exact chainwork and RPC cross-checks, and add a second independent reference source with appropriate rate rights.
2. Extend local history and implement period-aligned, uncertainty-aware mining pool trend comparisons.
3. Collect licensed historical node aggregates for churn, software adoption and infrastructure concentration trends.
4. Add authenticated user alert rules, webhook SSRF protection, deduplication and delivery status.
5. Add structured evidence input/output for an optional AI summary, with the existing rule-based path as fallback.
6. Expand research reports, visual benchmark coverage and multi-user deployment guidance.
