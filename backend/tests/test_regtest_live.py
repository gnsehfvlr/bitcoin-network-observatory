"""Isolated Bitcoin Core regtest verification; never used as Mainnet observations."""
from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import time

import httpx
import pytest
from bno.sources import BitcoinCore, SourceError
from bno.storage import Store


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def core_blocks(first: int, last: int):
    core = BitcoinCore()
    try:
        with pytest.raises(SourceError, match="mainnet"):
            await core.tip()
        blocks = [await core.block(height) for height in range(first, last + 1)]
        peers = await core.local_peers()
        return blocks, peers
    finally:
        await core.close()


@pytest.mark.regtest
@pytest.mark.skipif(not os.getenv("BITCOIND_BIN"), reason="Set BITCOIND_BIN to an official Bitcoin Core binary")
def test_real_bitcoin_core_regtest_ingest_and_reorganization(tmp_path, monkeypatch):
    port = free_port()
    user, password = "bno_regtest", "fixture_password_only"
    datadir = tmp_path / "core"
    datadir.mkdir()
    binary = os.environ["BITCOIND_BIN"]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        [binary, "-regtest", "-server=1", "-listen=0", "-dns=0", "-discover=0",
         f"-datadir={datadir}", f"-rpcport={port}", f"-rpcuser={user}",
         f"-rpcpassword={password}", "-txindex=1", "-fallbackfee=0.0002"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
    )
    base = f"http://127.0.0.1:{port}"
    monkeypatch.setenv("BITCOIN_RPC_URL", base)
    monkeypatch.setenv("BITCOIN_RPC_USER", user)
    monkeypatch.setenv("BITCOIN_RPC_PASSWORD", password)
    client = httpx.Client(auth=(user, password), timeout=10)

    def rpc(method: str, *params, wallet: bool = False):
        response = client.post(base + ("/wallet/bno-test" if wallet else ""),
                               json={"jsonrpc": "2.0", "id": "regtest", "method": method, "params": params})
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            raise RuntimeError(str(data["error"]))
        return data["result"]

    try:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                if rpc("getblockchaininfo")["chain"] == "regtest":
                    break
            except (httpx.HTTPError, RuntimeError):
                time.sleep(0.25)
        else:
            raise AssertionError("Regtest Bitcoin Core did not become ready")

        rpc("createwallet", "bno-test")
        address = rpc("getnewaddress", wallet=True)
        rpc("generatetoaddress", 5, address)
        initial, peers = asyncio.run(core_blocks(1, 5))
        assert peers["connected"] == 0
        assert all(int(initial[index]["chainwork"], 16) > int(initial[index - 1]["chainwork"], 16)
                   for index in range(1, len(initial)))

        store = Store(str(tmp_path / "index.sqlite3"), network="regtest")
        try:
            assert store.ingest_blocks(initial, [], "Bitcoin Core regtest")["inserted"] == 5
            assert store.ingest_blocks(initial, [], "Bitcoin Core regtest")["inserted"] == 0
            assert store.one("SELECT value FROM checkpoints WHERE key='last_height'")["value"] == "5"
            old_hash = initial[3]["id"]
            rpc("invalidateblock", old_hash)
            replacement_address = rpc("getnewaddress", wallet=True)
            rpc("generatetoaddress", 3, replacement_address)
            replacement, _ = asyncio.run(core_blocks(4, 6))
            assert replacement[0]["id"] != old_hash
            result = store.ingest_blocks(replacement, [], "Bitcoin Core regtest")
            assert result == {"inserted": 3, "reorged": 2}
            assert store.one("SELECT status FROM events WHERE id=?", (f"block:{old_hash}",))["status"] == "reorged"
            assert store.one("SELECT value FROM checkpoints WHERE key='last_height'")["value"] == "6"
        finally:
            store.close()
    finally:
        try:
            rpc("stop")
        except (httpx.HTTPError, RuntimeError):
            pass
        client.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=10)
