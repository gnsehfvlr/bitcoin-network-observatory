"""Record reproducible live Mainnet header and retarget checks."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from bno.metrics import concentration, difficulty, next_mainnet_bits
from bno.sources import MempoolSource
from bno.storage import Store


async def main():
    source = MempoolSource()
    store = Store(os.getenv("BNO_DB_PATH", "data/observatory.sqlite3"))
    try:
        blocks = await source.recent_blocks(2016)
        continuity = all(
            blocks[index]["height"] == blocks[index - 1]["height"] + 1
            and blocks[index]["previousblockhash"] == blocks[index - 1]["id"]
            for index in range(1, len(blocks))
        )
        if len(blocks) != 2016 or not continuity:
            raise ValueError(f"Mainnet backfill is incomplete: {len(blocks)} headers, continuity={continuity}")
        definitions = json.loads(Path("data/mining-pools/pools-v2.json").read_text(encoding="utf-8"))
        inserted = store.ingest_blocks(blocks, definitions, "mempool.space public API")
        latest_boundary = blocks[-1]["height"] // 2016 * 2016
        boundaries = []
        for height in (latest_boundary, latest_boundary - 2016, latest_boundary - 4032):
            first, last, adjusted = await asyncio.gather(
                source.block_at_height(height - 2016), source.block_at_height(height - 1),
                source.block_at_height(height),
            )
            expected_bits = next_mainnet_bits(last["bits"], first["timestamp"], last["timestamp"])
            observed_bits = adjusted["bits"]
            boundaries.append({
                "height": height,
                "period_first_hash": first["id"],
                "period_last_hash": last["id"],
                "adjusted_hash": adjusted["id"],
                "expected_bits": f"{expected_bits:08x}",
                "observed_bits": f"{observed_bits:08x}",
                "match": expected_bits == observed_bits,
                "derived_difficulty": str(difficulty(observed_bits)),
                "source": "mempool.space block metadata",
            })
        pool_row = store.one("SELECT * FROM pool_snapshots WHERE period='1m'")
        pool_counts = {row["name"]: row["block_count"] for row in json.loads(pool_row["data_json"])}
        pool_counts["Unknown"] = pool_counts.get("Unknown", 0) + pool_row["block_count"] - sum(pool_counts.values())
        pool_check = concentration(pool_counts)
        result = {
            "recorded_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "network": "bitcoin-mainnet",
            "source": "https://mempool.space/api/v1/blocks",
            "continuous_headers": {"count": len(blocks), "first_height": blocks[0]["height"],
                                   "last_height": blocks[-1]["height"], "all_parent_links_match": continuity,
                                   "first_hash": blocks[0]["id"], "last_hash": blocks[-1]["id"]},
            "ingestion": inserted,
            "retarget_boundaries": boundaries,
            "pool_snapshot": {"period": "1m", "blocks": pool_row["block_count"],
                              "sum_matches": sum(pool_counts.values()) == pool_row["block_count"],
                              "cr1": pool_check["cr1"], "hhi_fraction": pool_check["hhi_fraction"]},
            "independent_explorer_crosscheck": "not performed; source data and boundary checks use Mempool.space",
            "bitcoin_core_rpc_validation": "not performed; no operator Mainnet node available",
        }
        output = Path("docs/validation-live.json")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"headers": len(blocks), "range": [blocks[0]["height"], blocks[-1]["height"]],
                          "retarget_matches": [point["match"] for point in boundaries],
                          "output": str(output)}, indent=2))
    finally:
        await source.close()
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
