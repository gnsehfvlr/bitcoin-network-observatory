"""Deterministic synthetic fixture exclusively for isolated CI browser tests."""
from __future__ import annotations

import os
import time
from pathlib import Path

from bno.storage import Store


def main():
    if os.getenv("BNO_FIXTURE_MODE") != "1":
        raise RuntimeError("Set BNO_FIXTURE_MODE=1; this is not Mainnet data")
    path = Path(os.environ["BNO_DB_PATH"])
    if path.exists():
        raise RuntimeError("Refusing to overwrite an existing database")
    store = Store(str(path))
    try:
        now = int(time.time())
        blocks = []
        for height in range(145):
            blocks.append({"height": height, "id": f"{height+1:064x}",
                           "previousblockhash": f"{height:064x}",
                           "timestamp": now - (144 - height) * 600,
                           "bits": 0x1D00FFFF, "tx_count": 100,
                           "extras": {"pool": {"name": "Fixture A" if height % 2 else "Fixture B"},
                                      "totalFees": 100_000, "reward": None}})
        store.ingest_blocks(blocks, [], "synthetic CI fixture")
        store.ingest_boundary(blocks[0], "synthetic CI fixture")
        store.ingest_pool_snapshot("1m", {"blockCount": 145,
                                           "pools": [{"name": "Fixture A", "blockCount": 72},
                                                     {"name": "Fixture B", "blockCount": 60},
                                                     {"name": "Unknown", "blockCount": 13}]},
                                   "synthetic CI fixture")
        store.ingest_node_snapshot({"timestamp": now, "total_nodes": 100, "latest_height": 144},
                                   {"observed_reachable": 100, "countries": {"US": 50, "DE": 30},
                                    "asns": {"AS1 Fixture": 60, "AS2 Fixture": 20},
                                    "networks": {"IPv4": 80, "Tor": 20},
                                    "user_agents": {"FixtureClient:1": 100}, "protocols": {"70016": 100},
                                    "country_mapped": 80, "country_unknown_or_private": 20},
                                   "synthetic CI fixture")
        store.ingest_hashrate({"hashrates": [{"timestamp": now - (19 - day) * 86400,
                                              "avgHashrate": 100_000_000_000_000_000_000 + day * 10**17}
                                             for day in range(20)],
                               "difficulty": [{"height": 0, "time": now - 144 * 600, "difficulty": 1}]},
                              "synthetic CI fixture")
        store.ingest_market_price({"time": now, "USD": 45000}, "synthetic CI fixture")
        for name in ("blocks", "nodes", "pools", "hashrate", "market"):
            store.source_status(name, "synthetic CI fixture")
    finally:
        store.close()


if __name__ == "__main__":
    main()
