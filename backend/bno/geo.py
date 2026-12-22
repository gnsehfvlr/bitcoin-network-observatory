"""Country/ASN aggregation of public clearnet endpoints; raw node IPs are discarded."""
from __future__ import annotations

import bisect
import csv
import gzip
import ipaddress
import shutil
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .metrics import node_network

DBIP_BASE = "https://download.db-ip.com/free"


class RangeIndex:
    def __init__(self, rows: list[tuple[int, int, int, str]]):
        by_family = {4: [], 6: []}
        for version, start, end, label in rows:
            by_family[version].append((start, end, label))
        self.starts: dict[int, list[int]] = {}
        self.ends: dict[int, list[int]] = {}
        self.labels: dict[int, list[str]] = {}
        for family, values in by_family.items():
            values.sort(key=lambda row: row[0])
            self.starts[family] = [row[0] for row in values]
            self.ends[family] = [row[1] for row in values]
            self.labels[family] = [row[2] for row in values]

    @classmethod
    def from_gzip(cls, path: Path, label_columns: tuple[int, ...]) -> RangeIndex:
        rows = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
            for fields in csv.reader(stream):
                if len(fields) <= max(label_columns):
                    continue
                try:
                    start, end = ipaddress.ip_address(fields[0]), ipaddress.ip_address(fields[1])
                except ValueError:
                    continue
                if start.version != end.version:
                    continue
                label = " ".join(fields[index].strip() for index in label_columns).strip()
                rows.append((start.version, int(start), int(end), label))
        return cls(rows)

    def lookup(self, address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
        family = address.version
        position = bisect.bisect_right(self.starts[family], int(address)) - 1
        if position < 0 or int(address) > self.ends[family][position]:
            return None
        return self.labels[family][position]


def ensure_dbip_files(directory: Path, month: str | None = None) -> tuple[Path, Path]:
    """Download current free CC BY 4.0 releases only from fixed DB-IP URLs."""
    directory.mkdir(parents=True, exist_ok=True)
    month = month or datetime.now(UTC).strftime("%Y-%m")
    paths = []
    for kind in ("country", "asn"):
        filename = f"dbip-{kind}-lite-{month}.csv.gz"
        target = directory / filename
        if not target.exists() or target.stat().st_size == 0:
            request = urllib.request.Request(f"{DBIP_BASE}/{filename}",
                                             headers={"User-Agent": "bitcoin-network-observatory/0.1"})
            temporary = target.with_suffix(".tmp")
            try:
                with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
                    shutil.copyfileobj(response, output)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        paths.append(target)
    return paths[0], paths[1]


def aggregate_geography(nodes: dict[str, list], country_index: RangeIndex,
                        asn_index: RangeIndex) -> dict:
    countries: Counter[str] = Counter()
    asns: Counter[str] = Counter()
    unknown = 0
    for endpoint in nodes:
        if node_network(endpoint) not in ("IPv4", "IPv6"):
            unknown += 1
            continue
        host = endpoint.rsplit(":", 1)[0].strip("[]")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            unknown += 1
            continue
        if not address.is_global:
            unknown += 1
            continue
        country = country_index.lookup(address)
        if country and country != "ZZ":
            countries[country] += 1
        else:
            unknown += 1
        asn = asn_index.lookup(address)
        if asn:
            asns[asn] += 1
    return {"countries": dict(countries.most_common()), "asns": dict(asns.most_common()),
            "country_mapped": sum(countries.values()), "country_unknown_or_private": unknown,
            "asn_mapped": sum(asns.values()), "geolocation_source": "DB-IP Lite CC BY 4.0",
            "geolocation_release": "monthly", "privacy": "aggregate counts only; no endpoint addresses stored"}
