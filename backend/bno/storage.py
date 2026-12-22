"""Atomic observed-network index with explicit source and coverage metadata."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from .metrics import (
    POW_LIMIT,
    REGTEST_POW_LIMIT,
    block_work,
    difficulty,
    identify_pool,
    subsidy_sats,
)

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS blocks (
 height INTEGER PRIMARY KEY, hash TEXT NOT NULL UNIQUE, previous_hash TEXT,
 timestamp INTEGER NOT NULL, median_time INTEGER, version INTEGER, bits INTEGER NOT NULL,
 difficulty TEXT NOT NULL, work TEXT NOT NULL, chainwork TEXT,
 size INTEGER, weight INTEGER, tx_count INTEGER,
 pool TEXT NOT NULL, pool_confidence TEXT NOT NULL, pool_evidence TEXT NOT NULL,
 provider_pool TEXT, subsidy_sats INTEGER NOT NULL, fee_sats INTEGER, reward_sats INTEGER,
 source TEXT NOT NULL, collected_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_blocks_time ON blocks(timestamp);
CREATE INDEX IF NOT EXISTS idx_blocks_pool ON blocks(pool);
CREATE TABLE IF NOT EXISTS pool_snapshots (
 period TEXT PRIMARY KEY, observed_at INTEGER NOT NULL, block_count INTEGER NOT NULL,
 source TEXT NOT NULL, data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hashrate_points (
 timestamp INTEGER PRIMARY KEY, hashrate_hs TEXT NOT NULL, source TEXT NOT NULL, observed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS difficulty_points (
 height INTEGER PRIMARY KEY, timestamp INTEGER NOT NULL, difficulty TEXT NOT NULL,
 adjustment REAL, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_prices (
 timestamp INTEGER PRIMARY KEY, btc_usd TEXT NOT NULL, source TEXT NOT NULL, collected_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS period_boundaries (
 height INTEGER PRIMARY KEY, timestamp INTEGER NOT NULL, bits INTEGER NOT NULL,
 hash TEXT NOT NULL, source TEXT NOT NULL, observed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS node_snapshots (
 timestamp INTEGER PRIMARY KEY, total_nodes INTEGER NOT NULL, source_height INTEGER,
 source TEXT NOT NULL, aggregate_json TEXT NOT NULL, collected_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS local_node_snapshots (
 timestamp INTEGER PRIMARY KEY, aggregate_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, event_type TEXT NOT NULL, observed_at INTEGER NOT NULL,
 block_height INTEGER, severity TEXT NOT NULL, status TEXT NOT NULL, detail_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_observed ON events(observed_at DESC);
CREATE TABLE IF NOT EXISTS sources (
 name TEXT PRIMARY KEY, last_success INTEGER, last_error TEXT, last_attempt INTEGER,
 source_url TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checkpoints (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: str, network: str = "mainnet"):
        if network not in ("mainnet", "regtest"):
            raise ValueError("Unsupported store network")
        self.pow_limit = REGTEST_POW_LIMIT if network == "regtest" else POW_LIMIT
        self.halving_interval = 150 if network == "regtest" else 210_000
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def source_status(self, name: str, url: str, error: str | None = None):
        now = int(time.time())
        with self.lock, self.db:
            if error is None:
                self.db.execute("""INSERT INTO sources VALUES (?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET
                                  last_success=excluded.last_success,last_error=NULL,
                                  last_attempt=excluded.last_attempt,source_url=excluded.source_url""",
                                (name, now, None, now, url))
            else:
                self.db.execute("""INSERT INTO sources VALUES (?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET
                                  last_error=excluded.last_error,last_attempt=excluded.last_attempt,
                                  source_url=excluded.source_url""", (name, None, error[:160], now, url))

    def ingest_blocks(self, blocks: list[dict], definitions: list[dict], source: str) -> dict:
        now = int(time.time())
        inserted = 0
        reorged = 0
        with self.lock, self.db:
            for raw in sorted(blocks, key=lambda item: int(item["height"])):
                height = int(raw["height"])
                block_hash = raw.get("id") or raw.get("hash")
                previous_hash = raw.get("previousblockhash")
                if not isinstance(block_hash, str) or len(block_hash) != 64:
                    raise ValueError("Block hash is missing or malformed")
                existing = self.one("SELECT hash FROM blocks WHERE height=?", (height,))
                if existing and existing["hash"] == block_hash:
                    continue
                if existing:
                    reorged += self.db.execute("SELECT COUNT(*) FROM blocks WHERE height>=?", (height,)).fetchone()[0]
                    self.db.execute("DELETE FROM blocks WHERE height>=?", (height,))
                    self.db.execute("UPDATE events SET status='reorged' WHERE block_height>=?", (height,))
                    self.db.execute("INSERT OR REPLACE INTO checkpoints VALUES ('last_height',?)", (str(height - 1),))
                    self.db.execute("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?)",
                                    (f"reorg:{height}:{block_hash}", "local_chain_reorganization", now,
                                     height, "monitoring", "observed",
                                     json.dumps({"height": height, "old_hash": existing["hash"],
                                                 "new_hash": block_hash, "scope": "one observed source"})))
                prior = self.one("SELECT hash FROM blocks WHERE height=?", (height - 1,))
                if prior and prior["hash"] != previous_hash:
                    raise ValueError("Previous hash differs from indexed chain; retry from common ancestor")
                bits_raw = raw["bits"]
                bits = int(bits_raw, 16) if isinstance(bits_raw, str) else int(bits_raw)
                extras = raw.get("extras") or {}
                provider = extras.get("pool") or {}
                coinbase_ascii = extras.get("coinbaseSignatureAscii") or ""
                if not coinbase_ascii and extras.get("coinbaseRaw"):
                    try:
                        coinbase_ascii = bytes.fromhex(extras["coinbaseRaw"]).decode("latin1")
                    except ValueError:
                        coinbase_ascii = ""
                pool = identify_pool(coinbase_ascii, extras.get("coinbaseAddresses") or [],
                                     definitions, provider.get("name"))
                subsidy = subsidy_sats(height, self.halving_interval)
                fees = extras.get("totalFees")
                fees = int(fees) if fees is not None else None
                reward = extras.get("reward")
                reward = int(reward) if reward is not None else subsidy + fees if fees is not None else None
                self.db.execute("""INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                (height, block_hash, previous_hash, int(raw.get("timestamp", raw.get("time"))),
                                 raw.get("mediantime"), raw.get("version"), bits, str(difficulty(bits, self.pow_limit)),
                                 str(block_work(bits, self.pow_limit)), raw.get("chainwork"), raw.get("size"), raw.get("weight"),
                                 raw.get("tx_count", raw.get("nTx")), pool["name"], pool["confidence"],
                                 json.dumps(pool["evidence"]), pool["provider_name"], subsidy, fees, reward,
                                 source, now))
                self.db.execute("INSERT OR REPLACE INTO checkpoints VALUES ('last_height',?)", (str(height),))
                self.db.execute("INSERT OR REPLACE INTO checkpoints VALUES ('last_hash',?)", (block_hash,))
                self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?)",
                                (f"block:{block_hash}", "new_block", now, height, "information", "observed",
                                 json.dumps({"hash": block_hash, "pool": pool["name"], "source": source})))
                inserted += 1
        return {"inserted": inserted, "reorged": reorged}

    def ingest_pool_snapshot(self, period: str, data: dict, source: str):
        total = int(data["blockCount"])
        if total <= 0 or not isinstance(data.get("pools"), list):
            raise ValueError("Pool snapshot is empty")
        observed = int(time.time())
        reduced = [{"name": item["name"], "slug": item.get("slug"),
                    "block_count": int(item["blockCount"]), "link": item.get("link")}
                   for item in data["pools"]]
        if sum(row["block_count"] for row in reduced) > total:
            raise ValueError("Pool counts exceed reported block count")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO pool_snapshots VALUES (?,?,?,?,?)",
                            (period, observed, total, source, json.dumps(reduced)))

    def ingest_hashrate(self, data: dict, source: str):
        observed = int(time.time())
        with self.lock, self.db:
            for point in data.get("hashrates", []):
                if int(point.get("avgHashrate") or 0) > 0:
                    self.db.execute("INSERT OR REPLACE INTO hashrate_points VALUES (?,?,?,?)",
                                    (int(point["timestamp"]), str(point["avgHashrate"]), source, observed))
            for point in data.get("difficulty", []):
                self.db.execute("INSERT OR REPLACE INTO difficulty_points VALUES (?,?,?,?,?)",
                                (int(point["height"]), int(point["time"]), str(point["difficulty"]),
                                 point.get("adjustment"), source))

    def ingest_market_price(self, data: dict, source: str):
        from decimal import Decimal

        price = Decimal(str(data["USD"]))
        if price <= 0:
            raise ValueError("BTC/USD price must be positive")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO market_prices VALUES (?,?,?,?)",
                            (int(data["time"]), str(price), source, int(time.time())))

    def ingest_boundary(self, raw: dict, source: str):
        bits_raw = raw["bits"]
        bits = int(bits_raw, 16) if isinstance(bits_raw, str) else int(bits_raw)
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO period_boundaries VALUES (?,?,?,?,?,?)",
                            (int(raw["height"]), int(raw.get("timestamp", raw.get("time"))), bits,
                             raw.get("id") or raw.get("hash"), source, int(time.time())))

    def ingest_node_snapshot(self, snapshot: dict, aggregate: dict, source: str):
        timestamp = int(snapshot["timestamp"])
        observed = int(snapshot["total_nodes"])
        if observed != aggregate["observed_reachable"]:
            raise ValueError("Node count differs from snapshot records")
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO node_snapshots VALUES (?,?,?,?,?,?)",
                            (timestamp, observed, snapshot.get("latest_height"), source,
                             json.dumps(aggregate), int(time.time())))

    def ingest_local_node(self, aggregate: dict):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO local_node_snapshots VALUES (?,?)",
                            (int(time.time()), json.dumps(aggregate)))

    def close(self):
        self.db.close()
