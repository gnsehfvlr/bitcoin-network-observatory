"""Allowlisted read-only data collectors; no arbitrary URL or network scanning API."""
from __future__ import annotations

import asyncio
import os
from collections import Counter

import httpx


class SourceError(RuntimeError):
    pass


class MempoolSource:
    def __init__(self, base_url: str | None = None, node_url: str | None = None):
        self.base_url = (base_url or os.getenv("MEMPOOL_API_URL", "https://mempool.space/api")).rstrip("/")
        self.node_url = node_url or os.getenv("NODE_SNAPSHOT_URL", "https://btcnodes.io/api/v1/snapshots/latest/")
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30), follow_redirects=False,
                                        headers={"User-Agent": "bitcoin-network-observatory/0.1"})

    async def get(self, path: str, *, nodes: bool = False):
        url = self.node_url if nodes else self.base_url + path
        for attempt in range(4):
            try:
                response = await self.client.get(url)
                if response.status_code in (429, 500, 502, 503, 504):
                    retry = response.headers.get("Retry-After", "")
                    delay = min(int(retry), 20) if retry.isdigit() else min(2**attempt, 8)
                    await asyncio.sleep(delay)
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException, httpx.NetworkError) as error:
                if attempt == 3:
                    raise SourceError(f"Public source unavailable: {type(error).__name__}") from error
                await asyncio.sleep(min(2**attempt, 8))
        raise SourceError("Public source rate limited or unavailable")

    async def recent_blocks(self, count: int = 144) -> list[dict]:
        count = max(2, min(count, 2016))
        items: dict[int, dict] = {}
        cursor: int | None = None
        while len(items) < count:
            path = "/v1/blocks" if cursor is None else f"/v1/blocks/{cursor}"
            batch = await self.get(path)
            if not isinstance(batch, list) or not batch:
                break
            for block in batch:
                if isinstance(block, dict) and "height" in block:
                    items[int(block["height"])] = block
            next_cursor = min(int(block["height"]) for block in batch) - 1
            if cursor is not None and next_cursor >= cursor:
                break
            cursor = next_cursor
            await asyncio.sleep(0.15)
        return sorted(items.values(), key=lambda block: block["height"])[-count:]

    async def pool_distribution(self, period: str = "1m") -> dict:
        if period not in {"24h", "3d", "1w", "1m", "3m", "6m", "1y"}:
            raise ValueError("Unsupported public mining period")
        return await self.get(f"/v1/mining/pools/{period}")

    async def block_at_height(self, height: int) -> dict:
        batch = await self.get(f"/v1/blocks/{height}")
        for block in batch:
            if int(block["height"]) == height:
                return block
        raise SourceError("Requested difficulty boundary was absent from the response")

    async def hashrate_history(self, period: str = "3m") -> dict:
        if period not in {"1m", "3m", "6m", "1y"}:
            raise ValueError("Unsupported public hashrate period")
        return await self.get(f"/v1/mining/hashrate/{period}")

    async def node_snapshot(self) -> dict:
        data = await self.get("", nodes=True)
        if not isinstance(data, dict) or not isinstance(data.get("nodes"), dict):
            raise SourceError("Node snapshot has an unexpected response shape")
        return data

    async def close(self):
        await self.client.aclose()


class BitcoinCore:
    """Local mainnet Core adapter. RPC URL and credentials are operator-only settings."""

    def __init__(self):
        self.url = os.getenv("BITCOIN_RPC_URL", "http://127.0.0.1:8332")
        self.client = httpx.AsyncClient(timeout=60, auth=(os.getenv("BITCOIN_RPC_USER", ""),
                                                        os.getenv("BITCOIN_RPC_PASSWORD", "")))

    async def call(self, method: str, *params):
        allowed = {"getblockchaininfo", "getblockhash", "getblock", "getrawtransaction",
                   "getpeerinfo", "getnetworkinfo", "getchaintips", "getblockstats"}
        if method not in allowed:
            raise ValueError("RPC method is not allowlisted")
        response = await self.client.post(self.url, json={"jsonrpc": "2.0", "id": "bno",
                                                          "method": method, "params": params})
        response.raise_for_status()
        result = response.json()
        if result.get("error"):
            raise SourceError("Bitcoin Core RPC returned an error")
        return result["result"]

    async def tip(self) -> dict:
        data = await self.call("getblockchaininfo")
        if data.get("chain") != "main":
            raise SourceError("Bitcoin Core must be connected to mainnet")
        return data

    async def block(self, height: int) -> dict:
        block_hash = await self.call("getblockhash", height)
        block = await self.call("getblock", block_hash, 1)
        if not block.get("tx"):
            raise SourceError("Block is missing its coinbase transaction")
        coinbase = await self.call("getrawtransaction", block["tx"][0], True, block_hash)
        block["height"] = height
        block["id"] = block_hash
        block["extras"] = {
            "coinbaseRaw": (coinbase.get("vin") or [{}])[0].get("coinbase", ""),
            "coinbaseAddresses": [output.get("scriptPubKey", {}).get("address") for output in coinbase.get("vout", [])
                                  if output.get("scriptPubKey", {}).get("address")],
            "pool": None, "reward": None, "totalFees": None,
        }
        return block

    async def local_peers(self) -> dict:
        peers = await self.call("getpeerinfo")
        tips = await self.call("getchaintips")
        networks = Counter(str(peer.get("network") or "unknown") for peer in peers)
        agents = Counter(str(peer.get("subver") or "unknown") for peer in peers)
        return {"connected": len(peers), "inbound": sum(bool(peer.get("inbound")) for peer in peers),
                "outbound": sum(not bool(peer.get("inbound")) for peer in peers),
                "networks": dict(networks), "user_agents": dict(agents.most_common(20)),
                "chain_tips": [{"height": tip.get("height"), "branchlen": tip.get("branchlen"),
                                "status": tip.get("status")} for tip in tips[:20]],
                "scope": "connected peers of this one operator-owned node only"}

    async def close(self):
        await self.client.aclose()
