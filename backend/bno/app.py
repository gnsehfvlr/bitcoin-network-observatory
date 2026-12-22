"""Read-only Bitcoin network observatory API with explicit data provenance."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from decimal import Decimal
from email.utils import formatdate
from html import escape

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .collector import Collector
from .logging_config import configure_logging
from .metrics import (
    ADJUSTMENT_INTERVAL,
    HALVING_INTERVAL,
    block_intervals,
    concentration,
    difficulty_projection,
    estimated_hashrate,
    interval_anomaly,
    subsidy_sats,
)
from .storage import Store

configure_logging()
MODE = os.getenv("BNO_MODE", "lightweight")
DB_PATH = os.getenv("BNO_DB_PATH", "data/observatory.sqlite3")
NETWORK = "test-fixture" if os.getenv("BNO_FIXTURE_MODE") == "1" else "bitcoin-mainnet"
_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()
_stream_limit = asyncio.Semaphore(20)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = Store(DB_PATH)
    app.state.collector = Collector(app.state.store)
    task = None
    if os.getenv("BNO_DISABLE_WORKER") != "1":
        task = asyncio.create_task(app.state.collector.run())
    yield
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    await app.state.collector.close()
    app.state.store.close()


app = FastAPI(title="Bitcoin Network Observatory API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def request_guard(request: Request, call_next):
    try:
        size = int(request.headers.get("content-length", "0"))
    except ValueError:
        return JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)
    if size > 65_536:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _rate_lock:
        bucket = _buckets[client]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= 180:
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429,
                                headers={"Retry-After": "60"})
        bucket.append(now)
        if len(_buckets) > 1000:
            for key in list(_buckets):
                if not _buckets[key] or now - _buckets[key][-1] > 60:
                    del _buckets[key]
    return await call_next(request)


def status_data(store: Store) -> dict:
    bounds = store.one("SELECT MIN(height) AS first,MAX(height) AS last,COUNT(*) AS count FROM blocks")
    latest = store.one("SELECT height,hash,timestamp,collected_at FROM blocks ORDER BY height DESC LIMIT 1")
    sources = store.query("SELECT * FROM sources ORDER BY name")
    for source in sources:
        source["state"] = ("error" if source["last_error"] else
                           "stale" if not source["last_success"] or
                           time.time() - source["last_success"] > (4500 if source["name"] in ("nodes", "hashrate")
                                                                   else 2400) else "observed")
    block_source = next((source for source in sources if source["name"] == "blocks"), None)
    return {"mode": MODE, "network": NETWORK, "indexed_start_height": bounds["first"],
            "indexed_end_height": bounds["last"], "indexed_block_count": bounds["count"],
            "latest_block": latest, "sources": sources,
            "collection_state": block_source["state"] if block_source else "not_started",
            "coverage_note": "Indexed block window only; public node census is crawler-reachable endpoints, not all nodes"}


def blocks_data(store: Store, limit: int = 144) -> list[dict]:
    return list(reversed(store.query("SELECT * FROM blocks ORDER BY height DESC LIMIT ?", (limit,))))


def pool_data(store: Store, period: str) -> dict | None:
    snapshot = store.one("SELECT * FROM pool_snapshots WHERE period=?", (period,))
    if not snapshot:
        return None
    rows = json.loads(snapshot["data_json"])
    counts = {row["name"]: row["block_count"] for row in rows}
    remainder = snapshot["block_count"] - sum(counts.values())
    if remainder:
        counts["Unknown"] = counts.get("Unknown", 0) + remainder
    result = concentration(counts)
    return {"period": period, "source": snapshot["source"], "observed_at": snapshot["observed_at"],
            "block_count": snapshot["block_count"], "pools": rows,
            "concentration": result,
            "scope": "Provider-attributed block shares over the named trailing period, not miner equipment ownership"}


def nodes_data(store: Store) -> dict | None:
    snapshot = store.one("SELECT * FROM node_snapshots ORDER BY timestamp DESC LIMIT 1")
    if not snapshot:
        return None
    data = json.loads(snapshot["aggregate_json"])
    return {**data, "source": snapshot["source"], "source_height": snapshot["source_height"],
            "snapshot_at": snapshot["timestamp"], "collected_at": snapshot["collected_at"],
            "total_nodes": snapshot["total_nodes"],
            "scope": "Public crawler-reachable endpoints only; Tor/I2P have unknown physical country"}


def difficulty_data(store: Store) -> dict:
    latest = store.one("SELECT height,hash,bits,difficulty,timestamp FROM blocks ORDER BY height DESC LIMIT 1")
    if not latest:
        return {"status": "insufficient_data"}
    period_start = latest["height"] // ADJUSTMENT_INTERVAL * ADJUSTMENT_INTERVAL
    boundary = store.one("SELECT * FROM period_boundaries WHERE height=?", (period_start,))
    projection = None
    if boundary:
        projection = difficulty_projection(latest["bits"], boundary["timestamp"],
                                           latest["timestamp"], latest["height"])
    history = store.query("SELECT * FROM difficulty_points ORDER BY height DESC LIMIT 24")
    return {"status": "observed_with_projection" if projection else "boundary_unavailable",
            "current": latest, "period_start": boundary, "projection": projection,
            "history": list(reversed(history)),
            "halving": {"next_height": (latest["height"] // HALVING_INTERVAL + 1) * HALVING_INTERVAL,
                        "blocks_remaining": HALVING_INTERVAL - latest["height"] % HALVING_INTERVAL,
                        "current_subsidy_sats": subsidy_sats(latest["height"])},
            "source": "indexed mainnet block headers; future timing is a scenario, not consensus output"}


def economics_data(store: Store, limit: int = 144) -> dict:
    recent = blocks_data(store, limit)
    price = store.one("SELECT * FROM market_prices ORDER BY timestamp DESC LIMIT 1")
    if not recent:
        return {"status": "insufficient_data", "block_count": 0, "source": "indexed mainnet blocks"}
    fee_blocks = [block for block in recent if block["fee_sats"] is not None]
    subsidy_sats_total = sum(block["subsidy_sats"] for block in recent)
    fees_sats_total = sum(block["fee_sats"] for block in fee_blocks)
    complete = len(fee_blocks) == len(recent)
    total_btc = (Decimal(subsidy_sats_total + fees_sats_total) / Decimal(100_000_000)) if complete else None
    current_spot_usd = (total_btc * Decimal(price["btc_usd"])) if total_btc is not None and price else None
    return {"status": "observed_window" if complete else "partial_fee_data",
            "block_count": len(recent), "fee_data_block_count": len(fee_blocks),
            "start_height": recent[0]["height"], "end_height": recent[-1]["height"],
            "start_header_time": recent[0]["timestamp"], "end_header_time": recent[-1]["timestamp"],
            "subsidy_btc": str(Decimal(subsidy_sats_total) / Decimal(100_000_000)),
            "fees_btc": str(Decimal(fees_sats_total) / Decimal(100_000_000)) if complete else None,
            "total_btc": str(total_btc) if total_btc is not None else None,
            "fee_revenue_fraction": str(Decimal(fees_sats_total) / Decimal(subsidy_sats_total + fees_sats_total))
                                    if complete and subsidy_sats_total + fees_sats_total else None,
            "usd_at_latest_spot": str(current_spot_usd) if current_spot_usd is not None else None,
            "spot_btc_usd": price["btc_usd"] if price else None,
            "spot_price_at": price["timestamp"] if price else None,
            "source": "indexed mainnet block rewards and mempool.space spot BTC/USD",
            "interpretation": "Observed blocks only; spot USD conversion is not historical realized revenue or mining profit"}


@app.get("/api/status")
def status(request: Request):
    return status_data(request.app.state.store)


@app.get("/api/overview")
def overview(request: Request):
    store = request.app.state.store
    blocks = blocks_data(store)
    latest = blocks[-1] if blocks else None
    intervals = block_intervals(blocks)
    hashrate = estimated_hashrate(blocks)
    pools = pool_data(store, "1m")
    nodes = nodes_data(store)
    return {"coverage": status_data(store), "latest_block": latest,
            "estimated_hashrate": hashrate, "block_intervals": {k: v for k, v in intervals.items()
                                                            if k != "intervals_seconds"},
            "current_difficulty": latest["difficulty"] if latest else None,
            "nodes_reachable": nodes["total_nodes"] if nodes else None,
            "node_snapshot_at": nodes["snapshot_at"] if nodes else None,
            "largest_pool_share": pools["concentration"].get("cr1") if pools else None,
            "nakamoto_pools": pools["concentration"].get("nakamoto_pools") if pools else None,
            "pool_period": pools["period"] if pools else None,
            "difficulty": difficulty_data(store),
            "interpretation": "Hashes per second are inferred from work and header time; reachable nodes are a crawler sample"}


@app.get("/api/blocks")
def blocks(request: Request, limit: int = Query(30, ge=1, le=200)):
    return {"items": list(reversed(blocks_data(request.app.state.store, limit))),
            "coverage": status_data(request.app.state.store)}


@app.get("/api/blocks/{height}")
def block_detail(height: int, request: Request):
    item = request.app.state.store.one("SELECT * FROM blocks WHERE height=?", (height,))
    if not item:
        raise HTTPException(404, "Block outside indexed range")
    item["pool_evidence"] = json.loads(item["pool_evidence"])
    return {"block": item, "coverage": status_data(request.app.state.store),
            "source_url": f"https://mempool.space/block/{item['hash']}"}


@app.get("/api/hashrate")
def hashrate(request: Request, days: int = Query(90, ge=1, le=365)):
    store = request.app.state.store
    cutoff = int(time.time()) - days * 86400
    points = store.query("SELECT * FROM hashrate_points WHERE timestamp>=? ORDER BY timestamp", (cutoff,))
    for index, point in enumerate(points):
        for window in (7, 30):
            point[f"ma{window}_hs"] = (str(sum(Decimal(item["hashrate_hs"]) for item in
                                            points[index - window + 1:index + 1]) / window)
                                       if index + 1 >= window else None)
    return {"points": points, "window_estimate": estimated_hashrate(blocks_data(store)),
            "source": "mempool.space daily series; local window estimate from compact target work",
            "observation_period_days": days, "coverage": status_data(store)}


@app.get("/api/pools")
def pools(request: Request, period: str = Query("1m", pattern="^(1w|1m|3m)$")):
    store = request.app.state.store
    snapshot = pool_data(store, period)
    observed = store.query("SELECT pool,COUNT(*) AS blocks FROM blocks GROUP BY pool ORDER BY blocks DESC")
    own_counts = {row["pool"]: row["blocks"] for row in observed}
    return {"provider_period": snapshot, "indexed_window": {"pools": observed,
            "concentration": concentration(own_counts), "source": "locally indexed coinbase tags and labels"},
            "coverage": status_data(store)}


@app.get("/api/pools/compare")
def pool_compare(request: Request, first: str = Query(max_length=80), second: str = Query(max_length=80),
                 period: str = Query("1m", pattern="^(1w|1m|3m)$")):
    snapshot = pool_data(request.app.state.store, period)
    if not snapshot:
        raise HTTPException(404, "Pool period has not been collected")
    by_name = {pool["name"]: pool for pool in snapshot["pools"]}
    if first not in by_name or second not in by_name or first == second:
        raise HTTPException(400, "Choose two distinct pools in the same observed period")
    return {"period": period, "observed_at": snapshot["observed_at"], "block_count": snapshot["block_count"],
            "items": [{**by_name[name], "share": by_name[name]["block_count"] / snapshot["block_count"]}
                      for name in (first, second)], "source": snapshot["source"]}


@app.get("/api/nodes")
def nodes(request: Request):
    return {"snapshot": nodes_data(request.app.state.store), "coverage": status_data(request.app.state.store)}


@app.get("/api/local-node")
def local_node(request: Request):
    row = request.app.state.store.one("SELECT * FROM local_node_snapshots ORDER BY timestamp DESC LIMIT 1")
    return {"mode": MODE, "snapshot": json.loads(row["aggregate_json"]) if row else None,
            "scope": "Operator-owned Bitcoin Core peer and synchronization data; no peer IPs retained"}


@app.get("/api/decentralization")
def decentralization(request: Request, period: str = Query("1m", pattern="^(1w|1m|3m)$")):
    store = request.app.state.store
    pool = pool_data(store, period)
    node = nodes_data(store)
    country = concentration(node["countries"]) if node and node["countries"] else None
    asn = concentration(node["asns"]) if node and node["asns"] else None
    return {"mining": pool["concentration"] if pool else None,
            "mining_period": period, "node_country": country, "node_asn": asn,
            "node_location_unknown": node["country_unknown_or_private"] if node else None,
            "status": "observed_metrics_only" if pool and node else "insufficient_data",
            "assessment": "No composite security or ownership score is inferred from these proxies",
            "sources": ["mempool.space mining pool API", "btcnodes.io reachable-node snapshot",
                        "DB-IP Lite CC BY 4.0 country/ASN ranges"], "coverage": status_data(store)}


@app.get("/api/difficulty")
def difficulty_endpoint(request: Request):
    return {**difficulty_data(request.app.state.store), "coverage": status_data(request.app.state.store)}


@app.get("/api/difficulty/simulate")
def difficulty_simulate(request: Request, expected_spacing_seconds: int = Query(600, ge=60, le=3600)):
    data = difficulty_data(request.app.state.store)
    if not data.get("period_start"):
        raise HTTPException(409, "Difficulty period boundary is not indexed")
    tip, start = data["current"], data["period_start"]
    return {"scenario": difficulty_projection(tip["bits"], start["timestamp"], tip["timestamp"],
                                               tip["height"], expected_spacing_seconds),
            "observed_tip": tip["height"], "source": data["source"]}


@app.get("/api/health")
def health(request: Request):
    store = request.app.state.store
    coverage = status_data(store)
    recent = blocks_data(store)
    interval = block_intervals(recent)
    pool = pool_data(store, "1m")
    node = nodes_data(store)
    anomaly = interval_anomaly(recent)
    return {"data_collection": coverage["collection_state"],
            "network_assessment": "insufficient_data" if len(recent) < 144 or not pool or not node else "monitoring",
            "evidence": {"indexed_blocks": len(recent), "positive_interval_mean_seconds": interval["mean_seconds"],
                         "pool_blocks": pool["block_count"] if pool else None,
                         "reachable_node_snapshot_at": node["snapshot_at"] if node else None},
            "block_interval_screen": anomaly,
            "interpretation": "A source outage is not a Bitcoin network outage; block intervals are stochastic",
            "coverage": coverage}


@app.get("/api/anomalies")
def anomalies(request: Request, threshold: float = Query(3.5, ge=2, le=8)):
    store = request.app.state.store
    recent = blocks_data(store, 145)
    screen = interval_anomaly(recent, threshold)
    return {"block_interval_screen": screen, "source": "indexed mainnet header timestamps",
            "interpretation": "A statistical spacing signal does not establish a network outage or attack",
            "coverage": status_data(store)}


@app.get("/api/economics")
def economics(request: Request, blocks: int = Query(144, ge=1, le=2016)):
    return {**economics_data(request.app.state.store, blocks), "coverage": status_data(request.app.state.store)}


@app.get("/api/events")
def events(request: Request, limit: int = Query(30, ge=1, le=100)):
    rows = request.app.state.store.query("SELECT * FROM events ORDER BY observed_at DESC LIMIT ?", (limit,))
    for row in rows:
        row["detail"] = json.loads(row.pop("detail_json"))
    return {"items": rows, "coverage": status_data(request.app.state.store)}


@app.get("/api/events.rss")
def events_rss(request: Request):
    rows = request.app.state.store.query("SELECT * FROM events ORDER BY observed_at DESC LIMIT 50")
    items = []
    for row in rows:
        title = escape(row["event_type"].replace("_", " ").title())
        description = escape(f"Observed block {row['block_height']}; status {row['status']}. "
                             "This is a local indexer observation, not a network-wide incident.")
        items.append(f"<item><title>{title}</title><guid isPermaLink='false'>{escape(row['id'])}</guid>"
                     f"<pubDate>{formatdate(row['observed_at'], usegmt=True)}</pubDate>"
                     f"<description>{description}</description></item>")
    xml = ("<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel>"
           "<title>Bitcoin Network Observatory</title>"
           "<description>Observed indexer events from Bitcoin Mainnet</description>"
           "<link>https://github.com/gnsehfvlr/bitcoin-network-observatory</link>"
           + "".join(items) + "</channel></rss>")
    return Response(xml, media_type="application/rss+xml")


@app.get("/api/briefing")
def briefing(request: Request):
    data = overview(request)
    latest = data["latest_block"]
    facts = []
    if latest:
        facts.append({"text": f"The indexed mainnet tip is block {latest['height']}.",
                      "evidence": f"/api/blocks/{latest['height']}"})
    if data["estimated_hashrate"]:
        facts.append({"text": "An observed-window hashrate estimate is available from block work and header time.",
                      "evidence": "/api/hashrate"})
    if data["nodes_reachable"] is not None:
        facts.append({"text": f"The latest public crawler snapshot contains {data['nodes_reachable']} reachable endpoints.",
                      "evidence": "/api/nodes"})
    return {"kind": "deterministic_rule_based", "facts": facts,
            "interpretation": "These observations do not establish network security, ownership, or future price",
            "coverage": data["coverage"]}


@app.get("/api/stream")
async def stream(request: Request):
    async def iterator():
        if _stream_limit.locked():
            yield "event: error\ndata: {\"detail\":\"SSE capacity reached\"}\n\n"
            return
        async with _stream_limit:
            previous = None
            for _ in range(720):
                if await request.is_disconnected():
                    break
                current = status_data(request.app.state.store)
                marker = (current["indexed_end_height"], current["collection_state"])
                if marker != previous:
                    yield f"event: status\ndata: {json.dumps(current)}\n\n"
                    previous = marker
                else:
                    yield ": keepalive\n\n"
                await asyncio.sleep(5)
    return StreamingResponse(iterator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/reports/network")
def network_report(request: Request, format: str = Query("pdf", pattern="^(pdf|html|csv|json)$"),
                   download: bool = True):
    store = request.app.state.store
    data = overview(request)
    recent = list(reversed(blocks_data(store, 20)))
    created = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    if format == "json":
        return {"generated_at": created, "overview": data, "recent_blocks": recent,
                "methodology": "Observed headers and source-attributed estimates; see /api/status"}
    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["height", "hash", "timestamp", "pool", "difficulty", "fee_sats", "source"])
        for block in recent:
            writer.writerow(["'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
                             else value for value in (block[key] for key in
                                                      ("height", "hash", "timestamp", "pool", "difficulty",
                                                       "fee_sats", "source"))])
        return Response(output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="network-blocks.csv"'})
    if format == "html":
        pool = pool_data(store, "1m")
        indexed = data["coverage"]
        estimate = data["estimated_hashrate"]
        cards = (("INDEXED TIP", str(indexed["indexed_end_height"] or "N/A"), "Observed block height"),
                 ("ESTIMATED HASHRATE", f"{float(estimate['hashrate_hs']) / 1e18:,.1f} EH/s" if estimate else "N/A",
                  "Indexed work / header time"),
                 ("REACHABLE NODES", str(data["nodes_reachable"] or "N/A"), "Public crawler sample"),
                 ("LARGEST POOL SHARE", f"{data['largest_pool_share'] * 100:.1f}%"
                  if data["largest_pool_share"] is not None else "N/A", "Trailing 1-month block share"))
        card_html = "".join(f"<div class='metric'><small>{escape(label)}</small><strong>{escape(value)}</strong>"
                            f"<span>{escape(detail)}</span></div>" for label, value, detail in cards)
        pool_rows = pool["pools"][:7] if pool else []
        pool_html = "".join(
            f"<div class='poolrow'><span>{escape(row['name'])}</span><div><i style='width:"
            f"{100 * row['block_count'] / max(pool_rows[0]['block_count'], 1):.1f}%'></i></div>"
            f"<strong>{100 * row['block_count'] / pool['block_count']:.1f}%</strong></div>"
            for row in pool_rows
        ) or "<p class='muted'>Pool observation unavailable.</p>"
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(str(block[key] if block[key] is not None else 'N/A'))}</td>"
                               for key in ("height", "pool", "tx_count", "fee_sats")) + "</tr>"
            for block in recent
        )
        html = ("<!doctype html><html lang='en'><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Bitcoin Network Observatory — Network Briefing</title>"
                "<style>"
                "*{box-sizing:border-box}body{margin:0;background:#e8eef1;color:#142b39;font:14px/1.5 Arial,sans-serif}"
                "main{max-width:1050px;margin:30px auto;background:#fff;box-shadow:0 18px 45px #24405526}"
                "header{background:#0b1d2b;color:#eaf2f5;padding:39px 48px 34px;position:relative;overflow:hidden}"
                "header:after{content:'₿';font:bold 170px Arial;color:#f7a72c25;position:absolute;right:35px;top:-48px}"
                "header small,.eyebrow{letter-spacing:.19em;font:bold 10px Arial;color:#35bfc3}"
                "header h1{font-size:36px;line-height:1.12;margin:17px 0 8px;letter-spacing:-.04em}"
                "header h1 em{color:#f7a72c;font-style:normal}header p{color:#a5bcc6;margin:0}"
                ".body{padding:35px 48px 47px}h2{font-size:18px;letter-spacing:-.02em;margin:8px 0 18px}"
                ".meta{display:flex;gap:25px;flex-wrap:wrap;color:#607886;font-size:11px;border-bottom:1px solid #d5e0e5;padding-bottom:17px}"
                ".metrics{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid #d6e1e6;margin:28px 0 36px}"
                ".metric{padding:18px;border-right:1px solid #d6e1e6}.metric:last-child{border:0}"
                ".metric small{display:block;color:#728d9a;font-size:9px;letter-spacing:.12em;font-weight:bold}"
                ".metric strong{display:block;font-size:25px;letter-spacing:-.04em;margin:7px 0}.metric span{color:#76909b;font-size:10px}"
                ".cols{display:grid;grid-template-columns:1.2fr .8fr;gap:35px;margin-bottom:35px}"
                ".poolrow{display:grid;grid-template-columns:110px 1fr 44px;gap:12px;align-items:center;padding:7px 0;font-size:11px}"
                ".poolrow div{background:#dfe9ed;height:7px}.poolrow i{display:block;background:#f7a72c;height:7px}"
                ".poolrow strong{text-align:right}.note{background:#eff5f5;border-left:3px solid #37bfc3;padding:19px;color:#4f6c79;font-size:12px}"
                ".note p{margin:0 0 10px}.note p:last-child{margin:0}table{width:100%;border-collapse:collapse;font-size:11px}"
                "th{text-align:left;color:#6a8491;background:#edf3f5;font-size:9px;letter-spacing:.1em}"
                "td,th{padding:10px;border-bottom:1px solid #dce7eb}td:first-child{font-weight:bold}"
                "footer{border-top:1px solid #d5e0e5;margin-top:33px;padding-top:18px;font-size:10px;color:#6d8692}"
                "@media(max-width:650px){main{margin:0}.body,header{padding:24px}.metrics{grid-template-columns:1fr 1fr}"
                ".metric:nth-child(2){border:0}.cols{grid-template-columns:1fr}header h1{font-size:27px}}"
                "@media print{body{background:#fff}main{margin:0;box-shadow:none}}"
                "</style><main><header><small>BITCOIN NETWORK OBSERVATORY / RESEARCH NOTE</small>"
                "<h1>Observed network<br><em>briefing.</em></h1>"
                "<p>Evidence-linked measurements from the local indexed Mainnet window.</p></header>"
                f"<div class='body'><div class='meta'><span>GENERATED {escape(created)}</span>"
                f"<span>INDEXED HEIGHTS {indexed['indexed_start_height']}–{indexed['indexed_end_height']}</span>"
                f"<span>MODE {escape(indexed['mode'].upper())}</span></div>"
                f"<div class='metrics'>{card_html}</div><div class='cols'><section>"
                "<div class='eyebrow'>01 / ATTRIBUTED BLOCKS</div><h2>Mining pool distribution</h2>"
                f"{pool_html}<p class='muted'>Source: Mempool.space trailing 1-month attributed blocks. "
                "Bars scaled to largest category.</p></section><section><div class='eyebrow'>02 / INTERPRETATION</div>"
                "<h2>What these figures mean</h2><div class='note'>"
                "<p>Hashrate is inferred from block work and header time; it is not directly measured.</p>"
                "<p>Pool share is attributed block production, not mining equipment ownership.</p>"
                "<p>Reachable nodes are a public crawler sample, not every Bitcoin node.</p>"
                "</div></section></div><section><div class='eyebrow'>03 / SUPPORTING RECORDS</div>"
                "<h2>Latest indexed blocks</h2><table><thead><tr><th>HEIGHT</th><th>POOL</th>"
                f"<th>TX COUNT</th><th>FEES (SATS)</th></tr></thead><tbody>{rows}</tbody></table></section>"
                "<footer>Sources: locally indexed Mempool.space or operator Core blocks; Mempool.space mining "
                "pool API; btcnodes.io reachable-node snapshot. See project methodology for formulas, attribution "
                "limits and validation. This is research software, not a security guarantee or investment advice."
                "</footer></div></main></html>")
        headers = {"Content-Disposition": 'attachment; filename="network-report.html"'} if download else {}
        return Response(html, media_type="text/html", headers=headers)
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=A4)
    document.setTitle("Bitcoin Network Observatory")
    document.setFillColorRGB(0.04, 0.08, 0.13)
    document.rect(0, 0, A4[0], A4[1], fill=1, stroke=0)
    document.setFillColorRGB(1, 0.60, 0.10)
    document.setFont("Helvetica-Bold", 20)
    document.drawString(42, 790, "BITCOIN NETWORK OBSERVATORY")
    document.setFillColorRGB(0.83, 0.90, 0.95)
    document.setFont("Helvetica", 10)
    document.drawString(42, 766, f"Generated {created}  |  Observed mainnet blocks only")
    document.drawString(42, 746, f"Indexed range: {data['coverage']['indexed_start_height']} - "
                                 f"{data['coverage']['indexed_end_height']}")
    document.drawString(42, 725, "Hashrate is inferred. Pool labels do not prove equipment ownership.")
    y = 690
    for block in recent[:18]:
        document.drawString(42, y, f"{block['height']}   {block['pool'][:23]:23}  "
                                   f"difficulty {float(block['difficulty']):,.0f}  "
                                   f"fees {block['fee_sats'] if block['fee_sats'] is not None else 'N/A'} sats")
        y -= 27
    document.save()
    return Response(buffer.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="network-report.pdf"'})
