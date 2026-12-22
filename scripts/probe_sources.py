"""Manual, read-only probe of public Bitcoin network data response shapes."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

URLS = {
    "blocks": "https://mempool.space/api/v1/blocks",
    "pools": "https://mempool.space/api/v1/mining/pools/1m",
    "hashrate": "https://mempool.space/api/v1/mining/hashrate/3m",
    "nodes": "https://btcnodes.io/api/v1/snapshots/latest/",
    "esplora_tip": "https://blockstream.info/api/blocks/tip/height",
}


def describe(value: object) -> dict:
    if isinstance(value, dict):
        return {"kind": "object", "keys": list(value)[:30],
                "samples": {key: describe(item) for key, item in list(value.items())[:5]}}
    if isinstance(value, list):
        return {"kind": "array", "length": len(value),
                "first": describe(value[0]) if value else None}
    return {"kind": type(value).__name__, "example": str(value)[:80]}


def main() -> None:
    for name, url in URLS.items():
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "bitcoin-network-observatory/0.1"})
            with urllib.request.urlopen(request, timeout=25) as response:
                content = response.read(30_000_000)
                data = json.loads(content)
                if name == "nodes":
                    values = list(data["nodes"].values())
                    lengths = {str(length): sum(len(row) == length for row in values)
                               for length in sorted({len(row) for row in values})}
                    sample = values[0] if values else []
                    print(json.dumps({"name": name, "status": response.status,
                                      "timestamp": data["timestamp"], "total_nodes": data["total_nodes"],
                                      "record_lengths": lengths, "sample_fields_without_ip": sample},
                                     ensure_ascii=True))
                    continue
                if name == "blocks":
                    print(json.dumps({"name": name, "status": response.status,
                                      "first_block_extras": data[0]["extras"]}, ensure_ascii=True))
                    continue
                print(json.dumps({"name": name, "status": response.status,
                                  "bytes": len(content), "shape": describe(data)}, ensure_ascii=True))
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            print(json.dumps({"name": name, "error": str(error)[:150]}))


if __name__ == "__main__":
    main()
