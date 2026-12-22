# Operations

## Local and Docker operation

Copy `.env.example` to `.env` and run `docker compose up --build`. Default lightweight mode polls public sources and requires no paid key or Core node. The API is bound to host loopback on port 8000 in Compose; the frontend is on port 3000. The SQLite database and DB-IP Lite archives live in the `bno_data` Docker volume. The first startup downloads monthly country and ASN ranges and can take longer than later restarts.

If Docker is unavailable, create a Python 3.12 environment, install `backend/requirements.txt`, set `PYTHONPATH=backend`, run `uvicorn bno.app:app --host 127.0.0.1 --port 8120`, and run `npm ci && npm run dev` in `frontend` with `API_INTERNAL_URL=http://127.0.0.1:8120`. Do not expose the development server directly to the Internet.

## Full-node mode

Set `BNO_MODE=fullnode` and `BITCOIN_RPC_URL`, `BITCOIN_RPC_USER`, and `BITCOIN_RPC_PASSWORD` for a synced Mainnet Bitcoin Core. Use a private network path reachable by the API container. Do not bind Core RPC to public interfaces. The adapter rejects a non-Mainnet chain. Its block sync reads at most 16 blocks per polling cycle after the initial position and can take time to catch up. The public pool/hashrate/node data still comes from public providers; Core alone cannot supply those external censuses. The local peer endpoint returns only counts and software/network aggregates for **one** Core node.

If Core is pruned, historical block bodies may be unavailable. Increase `BNO_BACKFILL_BLOCKS` only if the node or API can serve the requested range; broad history has storage and rate implications. Core RPC is not an arbitrary address transaction-history index.

## State and failure recovery

`/api/status` shows each source's last success, last error, indexed height range and collection state. Source failure retains previous snapshots, which become stale after their expected poll interval. A source error is a collection problem, not evidence of a Bitcoin outage. Mempool.space HTTP 429 requests use bounded retry/backoff. The service resumes from a stored height/hash checkpoint. Full-node mode searches up to 2016 heights for a common indexed ancestor on mismatch. If no ancestor is found, it reports an error rather than silently continuing with an inconsistent chain.

To back up a running SQLite database without losing committed WAL transactions:

```bash
PYTHONPATH=backend python scripts/backup_db.py
```

Set `BNO_DB_PATH` and `BNO_BACKUP_DIR` for other locations. The script uses SQLite's online backup API and `PRAGMA quick_check`; backup files are excluded from Git. Restore only after stopping the API process, and keep a separate copy of the old database until the restored service has passed health checks.

## Rate and privacy controls

Keep polling intervals respectful of provider limits. The in-process API guard limits request body size and request count; it is a basic small-instance defense, not a substitute for a production reverse proxy. The Next route streams SSE through a dedicated proxy handler. Raw crawler IPs are used transiently for country/ASN lookup, then discarded. The service does not use public node scanning or private credentials to infer personal identity.
