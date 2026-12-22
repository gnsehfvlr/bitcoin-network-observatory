# Architecture

The default process has two containers: a FastAPI collector/API and a Next.js web client. The collector uses one SQLite WAL database in a persistent volume. The browser reads only application routes; the API never accepts private keys or arbitrary collector URLs.

```mermaid
sequenceDiagram
    participant Public as Public sources
    participant Core as Optional local Core
    participant Collector
    participant SQLite
    participant API
    participant Browser
    Public->>Collector: Recent blocks, pool history, hashrate, price, nodes
    Core-->>Collector: Mainnet block and local peer RPC (optional)
    Collector->>SQLite: Atomic block upsert and checkpoint
    Collector->>SQLite: Aggregate snapshots and source freshness
    Browser->>API: Bounded data queries and SSE
    API->>SQLite: Indexed window and source status
    API-->>Browser: Facts, estimates, provenance, N/A states
```

## Data ownership

`backend/bno/sources.py` contains allowlisted outbound source clients and a read-only Bitcoin Core RPC adapter. `collector.py` owns polling cadence, backoff and source failure state. `storage.py` owns schema and atomic checkpoint/reorganization transitions. `metrics.py` owns pure mathematical calculations. `geo.py` maps transient public clearnet IPs to country and ASN, then discards individual addresses. `app.py` exposes bounded read-only endpoints, reports and SSE.

The frontend never computes a claimed Bitcoin consensus value from unverified browser data. It formats and visualizes API results. The map's Natural Earth polygons are static public-domain shapes; live country counts are filled from the node snapshot API.

## Indexing and recovery

Rows are keyed by block height and hash. A same-hash replay is ignored. If a different hash appears at an indexed height, rows at that height and higher are deleted inside the same SQLite transaction, earlier block events are marked `reorged`, and new blocks and checkpoint are inserted. Parent hashes are checked against the preceding stored block. Full-node mode compares its last checkpoint hash with Core and searches back up to 2016 heights for a common indexed ancestor. Lightweight polling only observes reorganizations inside its fetched public-API window; deeper changes require operator intervention.

Initial lightweight sync defaults to 144 recent blocks. Subsequent cycles request 15 recent blocks; if the checkpoint lags, a bounded backfill fetches up to 2016. Source failures preserve last successful snapshots and set explicit freshness status. Backfill is intentionally bounded to respect public API limits.

## Storage scope

SQLite stores normalized block metadata, source state, market snapshots, hashrate and difficulty points, pool snapshots, aggregate node snapshots, local-node aggregates, event state, and checkpoints. It does not store raw public node IPs or raw Core peer addresses. The checked-in mining-pool registry is attributed to its upstream MIT-licensed source. The downloaded DB-IP Lite files are outside Git and are reloaded into memory on process startup.

## API boundaries

Queries have bounded result counts and validation constraints. An IP-based in-process rate limit and request-size limit protect the small default installation. SSE limits concurrent clients and emits a status event only on a changed height or state, with keepalives. For a public high-traffic deployment, put the API behind a reverse proxy with TLS, per-client rate limiting and operational monitoring. The default Compose file binds the API only to loopback and exposes the web UI on port 3000.

## Scaling path

SQLite is suitable for the intentionally bounded index. Sustained full-chain indexing or multi-instance API deployment needs a migration to a server database and an external job coordinator. Those configurations have not been implemented or performance-verified here.
