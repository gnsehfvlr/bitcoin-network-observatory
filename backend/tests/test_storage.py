import json

from bno.storage import Store


def block(height, hash_, previous):
    return {"height": height, "id": hash_, "previousblockhash": previous,
            "timestamp": 1_700_000_000 + height * 600, "bits": 0x1D00FFFF,
            "tx_count": 1, "extras": {"coinbaseSignatureAscii": "/Example/", "totalFees": 1000,
                                      "reward": 5_000_001_000}}


def test_atomic_checkpoint_dedup_and_local_reorg(tmp_path):
    store = Store(str(tmp_path / "index.sqlite3"))
    definitions = [{"name": "Example", "tags": ["/Example/"], "addresses": []}]
    first = block(10, "a" * 64, "0" * 64)
    second = block(11, "b" * 64, "a" * 64)
    assert store.ingest_blocks([first, second], definitions, "fixture")["inserted"] == 2
    assert store.ingest_blocks([first, second], definitions, "fixture")["inserted"] == 0
    assert store.one("SELECT value FROM checkpoints WHERE key='last_height'")["value"] == "11"
    assert store.one("SELECT pool FROM blocks WHERE height=10")["pool"] == "Example"
    replacement = block(11, "c" * 64, "a" * 64)
    assert store.ingest_blocks([replacement], definitions, "fixture")["reorged"] == 1
    assert store.one("SELECT hash FROM blocks WHERE height=11")["hash"] == "c" * 64
    assert store.one("SELECT status FROM events WHERE id=?", ("block:" + "b" * 64,))["status"] == "reorged"


def test_aggregated_nodes_and_pool_snapshot_without_raw_ips(tmp_path):
    store = Store(str(tmp_path / "index.sqlite3"))
    store.ingest_pool_snapshot("1m", {"blockCount": 2,
                                      "pools": [{"name": "A", "blockCount": 1, "slug": "a"}]}, "fixture")
    snapshot = {"timestamp": 1_700_000_000, "total_nodes": 1, "latest_height": 800_000}
    aggregate = {"observed_reachable": 1, "countries": {"US": 1}, "asns": {"AS1": 1}}
    store.ingest_node_snapshot(snapshot, aggregate, "fixture")
    row = store.one("SELECT aggregate_json FROM node_snapshots")
    assert json.loads(row["aggregate_json"])["countries"] == {"US": 1}
    assert "1.2.3.4" not in row["aggregate_json"]
