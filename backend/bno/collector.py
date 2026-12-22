"""Bounded incremental collection with separate source failure states."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from .geo import RangeIndex, aggregate_geography, ensure_dbip_files
from .metrics import ADJUSTMENT_INTERVAL, node_snapshot_counts
from .sources import BitcoinCore, MempoolSource
from .storage import Store

logger = logging.getLogger(__name__)


class Collector:
    def __init__(self, store: Store):
        self.store = store
        self.mode = os.getenv("BNO_MODE", "lightweight")
        if self.mode not in ("lightweight", "fullnode"):
            raise ValueError("BNO_MODE must be lightweight or fullnode")
        self.public = MempoolSource()
        self.core = BitcoinCore() if self.mode == "fullnode" else None
        labels_path = Path(os.getenv("BNO_POOL_LABELS", "data/mining-pools/pools-v2.json"))
        self.definitions = json.loads(labels_path.read_text(encoding="utf-8"))
        self.next_due: dict[str, float] = {}
        self.geo_indices: tuple[RangeIndex, RangeIndex] | None = None

    async def _geo(self) -> tuple[RangeIndex, RangeIndex]:
        if self.geo_indices is None:
            directory = Path(os.getenv("BNO_GEO_DIR", "data/geo"))
            paths = await asyncio.to_thread(ensure_dbip_files, directory)
            self.geo_indices = await asyncio.to_thread(
                lambda: (RangeIndex.from_gzip(paths[0], (2,)), RangeIndex.from_gzip(paths[1], (2, 3)))
            )
        return self.geo_indices

    async def collect_blocks(self):
        if self.core:
            tip = await self.core.tip()
            height = int(tip["blocks"])
            checkpoint = self.store.one("SELECT value FROM checkpoints WHERE key='last_height'")
            desired = max(0, height - min(int(os.getenv("BNO_BACKFILL_BLOCKS", "144")), 2016) + 1)
            start = int(checkpoint["value"]) + 1 if checkpoint else desired
            if checkpoint:
                checkpoint_height = int(checkpoint["value"])
                known = self.store.one("SELECT hash FROM blocks WHERE height=?", (checkpoint_height,))
                if checkpoint_height > height or (known and await self.core.call("getblockhash", checkpoint_height) != known["hash"]):
                    floor = max(0, min(checkpoint_height, height) - 2016)
                    for candidate in range(min(checkpoint_height, height), floor - 1, -1):
                        indexed = self.store.one("SELECT hash FROM blocks WHERE height=?", (candidate,))
                        if indexed and await self.core.call("getblockhash", candidate) == indexed["hash"]:
                            start = candidate + 1
                            break
                    else:
                        raise ValueError("No common indexed ancestor within the 2016-block reorg recovery limit")
            if start > height:
                self.store.source_status("blocks", "operator-owned Bitcoin Core RPC")
                return {"inserted": 0, "reorged": 0}
            blocks = [await self.core.block(current) for current in range(start, min(height, start + 15) + 1)]
            source = "local Bitcoin Core mainnet RPC"
            source_url = "operator-owned Bitcoin Core RPC"
        else:
            checkpoint = self.store.one("SELECT value FROM checkpoints WHERE key='last_height'")
            if checkpoint:
                blocks = await self.public.recent_blocks(15)
                gap = int(blocks[-1]["height"]) - int(checkpoint["value"])
                if gap > 14:
                    if gap > 2000:
                        raise ValueError("Lightweight checkpoint exceeds 2016-block catch-up limit")
                    blocks = await self.public.recent_blocks(gap + 15)
            else:
                blocks = await self.public.recent_blocks(int(os.getenv("BNO_BACKFILL_BLOCKS", "144")))
            source = "mempool.space public API"
            source_url = self.public.base_url
        if blocks:
            result = self.store.ingest_blocks(blocks, self.definitions, source)
            tip_height = max(int(block["height"]) for block in blocks)
            boundary_height = tip_height // ADJUSTMENT_INTERVAL * ADJUSTMENT_INTERVAL
            boundary = self.store.one("SELECT height FROM period_boundaries WHERE height=?", (boundary_height,))
            if not boundary:
                raw = (await self.core.block(boundary_height) if self.core else
                       await self.public.block_at_height(boundary_height))
                self.store.ingest_boundary(raw, source)
            self.store.source_status("blocks", source_url)
            return result
        self.store.source_status("blocks", source_url, "No blocks returned")
        return {"inserted": 0, "reorged": 0}

    async def collect_pools(self):
        for period in ("1w", "1m", "3m"):
            data = await self.public.pool_distribution(period)
            self.store.ingest_pool_snapshot(period, data, "mempool.space mining pool API")
        self.store.source_status("pools", self.public.base_url)

    async def collect_hashrate(self):
        data = await self.public.hashrate_history("3m")
        self.store.ingest_hashrate(data, "mempool.space hashrate API")
        self.store.source_status("hashrate", self.public.base_url)

    async def collect_market(self):
        data = await self.public.get("/v1/prices")
        self.store.ingest_market_price(data, "mempool.space spot BTC/USD")
        self.store.source_status("market", self.public.base_url)

    async def collect_nodes(self):
        snapshot = await self.public.node_snapshot()
        aggregate = node_snapshot_counts(snapshot["nodes"])
        try:
            country, asn = await self._geo()
            aggregate.update(await asyncio.to_thread(aggregate_geography, snapshot["nodes"], country, asn))
            self.store.source_status("geolocation", "DB-IP Lite CC BY 4.0")
        except (OSError, ValueError, KeyError) as error:  # retain counts without geography
            logger.warning("DB-IP geography unavailable: %s", error)
            aggregate.update({"countries": {}, "asns": {}, "country_mapped": 0,
                              "country_unknown_or_private": aggregate["observed_reachable"],
                              "asn_mapped": 0, "geolocation_source": "unavailable"})
            self.store.source_status("geolocation", "DB-IP Lite CC BY 4.0", type(error).__name__)
        self.store.ingest_node_snapshot(snapshot, aggregate, "btcnodes.io reachable node snapshot")
        self.store.source_status("nodes", self.public.node_url)

    async def collect_local_peers(self):
        if not self.core:
            return
        # Only aggregate information is returned. Peer addresses are never persisted.
        chain = await self.core.tip()
        peers = await self.core.local_peers()
        peers.update({"local_blocks": chain.get("blocks"), "known_headers": chain.get("headers"),
                      "verification_progress": chain.get("verificationprogress"),
                      "initial_block_download": chain.get("initialblockdownload"),
                      "observed_at": int(time.time())})
        self.store.ingest_local_node(peers)
        self.store.source_status("local_peers", "operator-owned Bitcoin Core RPC")
        return peers

    async def collect_once(self):
        now = time.time()
        jobs = [("blocks", self.collect_blocks, int(os.getenv("BNO_POLL_SECONDS", "120"))),
                ("pools", self.collect_pools, 900),
                ("hashrate", self.collect_hashrate, 3600),
                ("market", self.collect_market, 3600),
                ("nodes", self.collect_nodes, 3600)]
        if self.core:
            jobs.append(("local_peers", self.collect_local_peers, 120))
        for name, function, interval in jobs:
            if now < self.next_due.get(name, 0):
                continue
            try:
                await function()
                self.next_due[name] = time.time() + interval
            except Exception as error:
                logger.exception("Collection failed for %s", name)
                url = self.public.node_url if name == "nodes" else self.public.base_url
                if name == "blocks" and self.core:
                    url = "operator-owned Bitcoin Core RPC"
                if name == "local_peers":
                    url = "operator-owned Bitcoin Core RPC"
                self.store.source_status(name, url, type(error).__name__)
                self.next_due[name] = time.time() + min(interval, 120)

    async def run(self):
        while True:
            await self.collect_once()
            await asyncio.sleep(10)

    async def close(self):
        await self.public.close()
        if self.core:
            await self.core.close()
