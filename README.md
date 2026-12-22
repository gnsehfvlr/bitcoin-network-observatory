<p align="center"><img src="docs/banner.svg" alt="Bitcoin Network Observatory" width="100%"></p>

# Bitcoin Network Observatory

**Observe the network. Understand the distribution.**

[![MIT License](https://img.shields.io/badge/license-MIT-f7a72c.svg)](LICENSE)
[![CI](https://github.com/gnsehfvlr/bitcoin-network-observatory/actions/workflows/ci.yml/badge.svg)](https://github.com/gnsehfvlr/bitcoin-network-observatory/actions/workflows/ci.yml)

Bitcoin Network Observatory is a read-only, self-hostable Bitcoin network analysis service. It joins indexed Mainnet blocks, mining pool attribution, public node observations, and transparent statistical methods in one interface. Its default mode needs no Bitcoin Core node or paid API key.

This is an **early release**. It provides a working core with live data, not every feature in the long-term roadmap. The [supported scope and unimplemented work](docs/limitations.md) are explicit.

## Why this project?

Network charts often mix directly observed facts with estimates. This project makes the boundary visible: a block hash is observed; network hashrate is inferred; pool share is attributed block production; reachable nodes are a crawler sample. Every API response carries a source, observed window or coverage status, and the UI keeps unavailable values as `N/A`.

## Actual interface

These screenshots were captured from the running service with actual Bitcoin Mainnet and public node observations. The data was observed in December 2026 and is not a live promise about the current network.

| Network overview | Hashrate |
| --- | --- |
| ![Network overview](docs/screenshots/network-overview.png) | ![Hashrate](docs/screenshots/hashrate.png) |
| Mining pools | Pool comparison |
| ![Mining pools](docs/screenshots/mining-pools.png) | ![Pool comparison](docs/screenshots/pool-comparison.png) |
| Reachable nodes | Decentralization |
| ![Country-level reachable node map](docs/screenshots/node-map.png) | ![Concentration metrics](docs/screenshots/decentralization.png) |
| Difficulty | Block production |
| ![Difficulty simulator](docs/screenshots/difficulty.png) | ![Block production](docs/screenshots/blocks.png) |
| Network health | Research exports |
| ![Network health](docs/screenshots/health.png) | ![Network intelligence report](docs/screenshots/network-report.png) |

Additional captures: [report exports](docs/screenshots/reports.png), [mining economics](docs/screenshots/mining-economics.png), [methodology](docs/screenshots/methodology.png), and [mobile layout](docs/screenshots/mobile-mining-pools.png). The screenshots are UI evidence only; source records and reproducible calculations are in [validation data](docs/validation-live.json).

## Implemented features

- **Mainnet block index:** compact target, difficulty, block work, block interval, coinbase evidence, subsidy, fees when the source provides them, checkpoint, duplicate suppression, and bounded reorganization rollback.
- **Hashrate:** local work-over-time estimate from a contiguous indexed window plus a separate Mempool.space daily estimate series. These methods and windows are kept separate.
- **Mining pools:** public coinbase-tag and payout-address registry, provider label comparison, unknown and conflicting attribution, trailing 1-week/1-month/3-month block-share views, and two-pool comparison.
- **Decentralization measurements:** CR1/3/5/10, fraction-scale HHI, strict >50% observed-pool Nakamoto coefficient, entropy, effective pool count, Gini, and unknown-pool sensitivity bounds. No equipment ownership or attack probability is inferred.
- **Public nodes:** hourly crawler snapshots, network type and self-reported client counts, country and ASN aggregates from DB-IP Lite. Raw node IPs are processed transiently and never stored in the application database.
- **Difficulty:** compact-target conversion, exact historical Mainnet retarget calculation, forward timing scenario, and halving block count. A scenario is clearly labelled as an estimate.
- **Economics:** observed subsidy and fee totals for the indexed window; spot-USD translation labelled as such. No operating-cost or miner-profit claim.
- **Monitoring:** server-sent indexer status, source freshness, source failure state, unique block events, RSS, and an exploratory block-spacing screen. Source downtime is never shown as a Bitcoin network outage.
- **Research exports:** PDF, HTML, CSV, and JSON summaries of the current indexed window.
- **Interactive UI:** charts, country choropleth, drill-down block panel, pool comparison, difficulty simulator, source telemetry, desktop and mobile navigation.

## Architecture

```mermaid
flowchart LR
    A[Mempool.space public API] --> C[Bounded collector]
    B[btcnodes.io snapshot] --> C
    D[Optional local Bitcoin Core RPC] --> C
    E[DB-IP Lite ranges] --> G[Transient country and ASN aggregation]
    C --> I[(SQLite block and snapshot index)]
    G --> I
    I --> M[Analytical functions]
    M --> F[FastAPI / OpenAPI / SSE / reports]
    F --> W[Next.js terminal and MapLibre]
```

SQLite keeps the basic installation small. It uses WAL and indexes for block height, time, pool and event time. The collector performs incremental polling and stores successful checkpoints. The optional Core mode reads only allowlisted RPC methods from an operator-owned Mainnet node. See [architecture](docs/architecture.md).

## Quick start

```bash
git clone https://github.com/gnsehfvlr/bitcoin-network-observatory.git
cd bitcoin-network-observatory
cp .env.example .env
docker compose up --build
```

Open `http://localhost:3000`. The API and OpenAPI UI are at `http://127.0.0.1:8000/api/status` and `http://127.0.0.1:8000/docs`. Initial collection may take a minute, and the first page can show a partial state. **Docker execution has not yet been verified on the development host; the CI workflow defines image builds, which must be checked after publication.**

For local development without Docker:

```bash
python -m venv .venv
# Activate the virtual environment for your shell, then:
pip install -r backend/requirements-dev.txt
PYTHONPATH=backend python -m uvicorn bno.app:app --host 127.0.0.1 --port 8120
# In a second shell:
cd frontend
npm ci
API_INTERNAL_URL=http://127.0.0.1:8120 npm run dev
```

On PowerShell, use `$env:PYTHONPATH='backend'` and `$env:API_INTERNAL_URL='http://127.0.0.1:8120'` instead of POSIX environment assignments.

### Lightweight and full-node modes

| Capability | Lightweight (default) | Operator-owned Bitcoin Core |
| --- | --- | --- |
| Block metadata and tip | Public API, polling | Local RPC, polling |
| Historical window | Default 144 blocks; manual 2016-header validation | Backfill configured by operator |
| Pool, hashrate, node snapshots | Public providers | Same providers, plus local block and peer context |
| Chain reorganizations | Only within fetched window | Checked against local checkpoint, up to 2016-block ancestor search |
| Local peers and sync state | Unavailable | Aggregated from one local node; no peer IPs retained |

Set `BNO_MODE=fullnode`, `BITCOIN_RPC_URL`, `BITCOIN_RPC_USER`, and `BITCOIN_RPC_PASSWORD` in `.env` to use Core. Keep RPC reachable only from the API container or host. The application requires a synced **Mainnet** Core instance and rejects other chains in production mode. It does not turn Core RPC into an arbitrary-address indexer. Bitcoin Core's chain data can require hundreds of GB; consult [Bitcoin Core's download page](https://bitcoincore.org/en/download/) for current storage estimates. See [operations](docs/operations.md).

### Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `BNO_MODE` | `lightweight` | `lightweight` or `fullnode` |
| `BNO_DB_PATH` | `data/observatory.sqlite3` | SQLite index location |
| `BNO_POLL_SECONDS` | `120` | Block polling interval |
| `BNO_BACKFILL_BLOCKS` | `144` | Initial recent-block window (maximum 2016 per request cycle) |
| `BNO_GEO_DIR` | `data/geo` | Downloaded DB-IP Lite files, excluded from Git |
| `MEMPOOL_API_URL` | `https://mempool.space/api` | Operator-configured Mempool-compatible endpoint |
| `NODE_SNAPSHOT_URL` | `https://btcnodes.io/api/v1/snapshots/latest/` | Public snapshot endpoint |
| `BITCOIN_RPC_*` | unset | Operator-only Core URL and credentials |

The first geolocation pass downloads the current monthly free DB-IP Lite country and ASN CSV archives. The UI visibly attributes [DB-IP](https://db-ip.com) as required by its CC BY 4.0 terms. Source usage and reuse constraints are detailed in [data sources](docs/data-sources.md).

## API and usage

OpenAPI is served at `/docs`. Typical calls:

```bash
curl http://127.0.0.1:8000/api/status
curl http://127.0.0.1:8000/api/overview
curl 'http://127.0.0.1:8000/api/pools?period=1m'
curl http://127.0.0.1:8000/api/decentralization
curl http://127.0.0.1:8000/api/nodes
curl http://127.0.0.1:8000/api/economics
curl 'http://127.0.0.1:8000/api/reports/network?format=pdf' -o network.pdf
```

Additional routes include `/api/hashrate`, `/api/blocks`, `/api/blocks/{height}`, `/api/difficulty`, `/api/difficulty/simulate`, `/api/anomalies`, `/api/health`, `/api/events`, `/api/events.rss`, `/api/briefing`, `/api/local-node`, and `/api/stream`. Rates and timeouts are bounded. Reports contain the present indexed slice, not complete historical network coverage.

## Methodology and validation

- Local estimated hashrate = sum of target-implied block work for contiguous blocks after the first / elapsed first-to-last header time.
- HHI uses fractional observed block shares. Unknown pool attribution is retained, with one-category and fully split sensitivity cases.
- The >50% coefficient is the minimum number of observed pool categories whose cumulative share is **strictly greater** than 0.5.
- The Mainnet retarget implementation uses the prior period's first and last block timestamps, 2016 × 600-second target, 4× adjustment clamp, and compact target encoding.

The [methodology](docs/methodology.md) has formulas and caveats. In a live validation run, **2016 contiguous Mainnet block headers (heights 979193–981208)** passed parent-hash continuity checks, and the independent calculation matched the observed `nBits` at **three historical adjustment heights**. The check uses one public block source, so it is not an independent-explorer cross-check. Full details and hashes are in [validation](docs/validation.md) and [machine-readable results](docs/validation-live.json).

## Tests and measured performance

```bash
python -m pytest -q -m 'not regtest'
BITCOIND_BIN=/path/to/bitcoind python -m pytest -q -m regtest
ruff check backend scripts
cd frontend && npm ci && npm run lint && npm run typecheck && npm run test:unit && npm run build && npm run test:e2e
```

The Regtest test starts an isolated Bitcoin Core, mines blocks, validates RPC parsing and chainwork, then invalidates a block and verifies rollback and checkpoint recovery. Browser tests run against a real local API and capture actual-data screenshots during manual validation. CI uses **clearly marked synthetic test fixtures** instead of presenting fixtures as Mainnet observations. Live provider validation is a separate script: `PYTHONPATH=backend python scripts/validate_mainnet.py`.

A local API benchmark on Windows/Python 3.12 with 2018 indexed blocks measured `/api/overview` at **7.89 ms median and 9.14 ms p95** over 20 requests; 10 concurrent overview requests all succeeded in 80.04 ms elapsed. This measures the local process only. See [complete measurements](docs/performance-live.json). No browser-render or deployed-service benchmark is claimed.

## Security and privacy

The service does not accept private keys, sign transactions, scan arbitrary nodes, or expose peer IPs. Core RPC credentials remain environment-only. API report and query sizes are bounded; WebSocket-like live delivery uses a connection-limited SSE stream. No user-submitted URL is fetched. A known unpatched transitive Pillow advisory affects an image-processing path this service does not expose; [SECURITY.md](SECURITY.md) documents the finding and mitigation scope.

## Limitations and roadmap

The public API has rate limits, and its historical coverage is bounded. The node snapshot describes **reachable endpoints**, excluding many private nodes. User agents self-report, IP location is approximate, and pool tags can be absent or imitated. Difficulty scenario results do not predict consensus output. Current code does not include a persistent user alert system, webhook delivery, AI API, complete historical node trends, consensus-level risk score, or a Mainnet Bitcoin Core cross-check. The [limitations and roadmap](docs/limitations.md) identify those missing areas without presenting them as complete.

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). This project is licensed under [MIT](LICENSE). It is research software, not investment advice or a claim about Bitcoin network security.
