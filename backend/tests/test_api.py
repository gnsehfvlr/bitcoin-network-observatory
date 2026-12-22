from decimal import Decimal
import time

import bno.app as application
import pytest
from bno.storage import Store
from fastapi.testclient import TestClient


def fixture_block(height: int, hash_: str, previous: str, fee: int | None):
    return {"height": height, "id": hash_, "previousblockhash": previous,
            "timestamp": 1_700_000_000 + height * 600, "bits": 0x1D00FFFF,
            "tx_count": 1, "extras": {"totalFees": fee}}


def test_economics_uses_integer_satoshis_and_spot_price(tmp_path):
    store = Store(str(tmp_path / "index.sqlite3"))
    store.ingest_blocks([fixture_block(1, "a" * 64, "0" * 64, 1500)], [], "fixture")
    store.ingest_market_price({"time": 1_700_000_000, "USD": 45000}, "fixture")
    result = application.economics_data(store)
    assert result["status"] == "observed_window"
    assert Decimal(result["total_btc"]) == Decimal("50.000015")
    assert Decimal(result["usd_at_latest_spot"]) == Decimal("50.000015") * 45000
    store.ingest_blocks([fixture_block(2, "b" * 64, "a" * 64, None)], [], "fixture")
    partial = application.economics_data(store)
    assert partial["status"] == "partial_fee_data"
    assert partial["total_btc"] is None
    with pytest.raises(ValueError):
        store.ingest_market_price({"time": 1, "USD": -1}, "fixture")
    store.close()


def test_read_only_routes_and_reports_with_seeded_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DB_PATH", str(tmp_path / "api.sqlite3"))
    monkeypatch.setenv("BNO_DISABLE_WORKER", "1")
    with TestClient(application.app) as client:
        store = client.app.state.store
        store.ingest_blocks([fixture_block(1, "a" * 64, "0" * 64, 1000)], [], "fixture")
        assert client.get("/api/status").json()["indexed_block_count"] == 1
        assert client.get("/api/overview").json()["estimated_hashrate"] is None
        assert client.get("/api/blocks/1").json()["block"]["hash"] == "a" * 64
        assert client.get("/api/blocks/2").status_code == 404
        assert client.get("/api/economics").json()["fee_data_block_count"] == 1
        base = int(time.time()) - 29 * 86400
        store.ingest_hashrate({"hashrates": [{"timestamp": base + day * 86400,
                                              "avgHashrate": day + 1} for day in range(30)]}, "fixture")
        history = client.get("/api/hashrate?days=365").json()["points"]
        assert len(history) == 30
        assert history[5]["ma7_hs"] is None
        assert Decimal(history[6]["ma7_hs"]) == 4
        assert Decimal(history[29]["ma30_hs"]) == Decimal("15.5")
        assert client.get("/api/local-node").json()["snapshot"] is None
        assert client.get("/api/anomalies").json()["block_interval_screen"]["status"] == "insufficient_data"
        assert client.get("/api/reports/network?format=csv").status_code == 200
        assert client.get("/api/reports/network?format=html&download=false").status_code == 200
        assert client.get("/api/reports/network?format=pdf").content.startswith(b"%PDF")
        assert b"<rss" in client.get("/api/events.rss").content


def test_report_escapes_untrusted_pool_text_and_spreadsheet_formula(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DB_PATH", str(tmp_path / "api.sqlite3"))
    monkeypatch.setenv("BNO_DISABLE_WORKER", "1")
    with TestClient(application.app) as client:
        block = fixture_block(1, "a" * 64, "0" * 64, 1000)
        block["extras"]["pool"] = {"name": '=HYPERLINK("<script>")'}
        client.app.state.store.ingest_blocks([block], [], "fixture")
        html = client.get("/api/reports/network?format=html&download=false").text
        csv = client.get("/api/reports/network?format=csv").text
        assert "<script>" not in html
        assert "&lt;script&gt;" in html
        assert "'=HYPERLINK" in csv
