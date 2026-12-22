"""Run one complete live collection cycle and print source coverage."""
import asyncio
import json
import os

from bno.collector import Collector
from bno.storage import Store


async def main():
    store = Store(os.getenv("BNO_DB_PATH", "data/observatory.sqlite3"))
    collector = Collector(store)
    try:
        await collector.collect_once()
        print(json.dumps({
            "block_count": store.one("SELECT COUNT(*) AS n FROM blocks")["n"],
            "node_snapshots": store.one("SELECT COUNT(*) AS n FROM node_snapshots")["n"],
            "sources": store.query("SELECT name,last_error,last_success FROM sources ORDER BY name"),
        }, indent=2))
    finally:
        await collector.close()
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
