import ipaddress

from bno.geo import RangeIndex, aggregate_geography


def test_range_lookup_and_privacy_aggregation():
    country = RangeIndex([(4, int(ipaddress.ip_address("8.8.8.0")),
                           int(ipaddress.ip_address("8.8.8.255")), "US")])
    asn = RangeIndex([(4, int(ipaddress.ip_address("8.8.8.0")),
                       int(ipaddress.ip_address("8.8.8.255")), "AS15169 Google")])
    nodes = {"8.8.8.8:8333": [70016], "x.onion:8333": [70016], "127.0.0.1:8333": [70016]}
    result = aggregate_geography(nodes, country, asn)
    assert result["countries"] == {"US": 1}
    assert result["asns"] == {"AS15169 Google": 1}
    assert result["country_unknown_or_private"] == 2
    assert "8.8.8.8" not in str(result)

\n