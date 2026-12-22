"""Deterministic Bitcoin network measurements and explicitly named estimates."""
from __future__ import annotations

import math
import statistics
from collections import Counter
from decimal import Decimal, getcontext
from itertools import pairwise

getcontext().prec = 60
POW_LIMIT = 0xFFFF * 2 ** (8 * (0x1D - 3))
REGTEST_POW_LIMIT = 0x7FFFFF * 2 ** (8 * (0x20 - 3))
SATOSHI = 100_000_000
HALVING_INTERVAL = 210_000
ADJUSTMENT_INTERVAL = 2016
TARGET_SPACING = 600


def compact_target(bits: int, pow_limit: int = POW_LIMIT) -> int:
    """Decode compact nBits, rejecting targets above the selected network limit."""
    exponent = bits >> 24
    mantissa = bits & 0x007FFFFF
    if bits & 0x00800000 or mantissa == 0 or exponent > 34:
        raise ValueError("Invalid compact target")
    target = mantissa >> (8 * (3 - exponent)) if exponent <= 3 else mantissa << (8 * (exponent - 3))
    if target <= 0 or target > pow_limit:
        raise ValueError("Target exceeds the configured network proof-of-work limit")
    return target


def block_work(bits: int, pow_limit: int = POW_LIMIT) -> int:
    return (1 << 256) // (compact_target(bits, pow_limit) + 1)


def difficulty(bits: int, pow_limit: int = POW_LIMIT) -> Decimal:
    return Decimal(pow_limit) / Decimal(compact_target(bits, pow_limit))


def encode_compact_target(target: int) -> int:
    """Encode a positive mainnet target using Bitcoin's compact nBits format."""
    if target <= 0 or target > POW_LIMIT:
        raise ValueError("Target outside mainnet proof-of-work range")
    size = (target.bit_length() + 7) // 8
    mantissa = target << (8 * (3 - size)) if size <= 3 else target >> (8 * (size - 3))
    if mantissa & 0x00800000:
        mantissa >>= 8
        size += 1
    return (size << 24) | (mantissa & 0x007FFFFF)


def next_mainnet_bits(previous_bits: int, first_time: int, last_time: int) -> int:
    """Mainnet 2016-block retarget from the prior period's first and last headers."""
    if first_time <= 0 or last_time <= 0:
        raise ValueError("Block timestamps must be positive")
    target_timespan = ADJUSTMENT_INTERVAL * TARGET_SPACING
    observed = max(target_timespan // 4, min(target_timespan * 4, last_time - first_time))
    next_target = min(POW_LIMIT, compact_target(previous_bits) * observed // target_timespan)
    return encode_compact_target(next_target)


def subsidy_sats(height: int, halving_interval: int = HALVING_INTERVAL) -> int:
    if height < 0:
        raise ValueError("Negative block height")
    halvings = height // halving_interval
    return 0 if halvings >= 64 else 50 * SATOSHI >> halvings


def estimated_hashrate(blocks: list[dict]) -> dict | None:
    """Observed chainwork / header timestamp span; requires a contiguous window."""
    ordered = sorted(blocks, key=lambda block: block["height"])
    if len(ordered) < 2:
        return None
    if any(right["height"] != left["height"] + 1 or
           right["previous_hash"] != left["hash"] for left, right in pairwise(ordered)):
        return None
    elapsed = ordered[-1]["timestamp"] - ordered[0]["timestamp"]
    if elapsed <= 0:
        return None
    work = sum(block_work(int(block["bits"])) for block in ordered[1:])
    rate = Decimal(work) / Decimal(elapsed)
    interval_count = len(ordered) - 1
    approximate_ci = None
    if interval_count >= 30 and len({int(block["bits"]) for block in ordered}) == 1:
        relative = Decimal(str(1.96 / math.sqrt(interval_count)))
        approximate_ci = {"lower_hs": str(max(Decimal(0), rate * (1 - relative))),
                          "upper_hs": str(rate * (1 + relative)),
                          "method": "approximate 95% Poisson-count interval; constant difficulty/hashrate assumed"}
    return {"hashrate_hs": str(rate),
            "work": str(work), "elapsed_seconds": elapsed,
            "start_height": ordered[0]["height"], "end_height": ordered[-1]["height"],
            "block_intervals": len(ordered) - 1,
            "approximate_confidence_interval": approximate_ci,
            "method": "sum of compact-target block work / endpoint header timestamp difference"}


def block_intervals(blocks: list[dict]) -> dict:
    ordered = sorted(blocks, key=lambda block: block["height"])
    intervals = [right["timestamp"] - left["timestamp"] for left, right in pairwise(ordered)
                 if right["height"] == left["height"] + 1]
    positive = [value for value in intervals if value > 0]
    return {"sample": len(intervals), "nonpositive_header_intervals": len(intervals) - len(positive),
            "mean_seconds": statistics.mean(positive) if positive else None,
            "median_seconds": statistics.median(positive) if positive else None,
            "minimum_seconds": min(positive) if positive else None,
            "maximum_seconds": max(positive) if positive else None,
            "intervals_seconds": intervals}


def interval_anomaly(blocks: list[dict], threshold: float = 3.5) -> dict:
    """Screen sustained block spacing shifts against a prior rolling window."""
    if not 2.0 <= threshold <= 8.0:
        raise ValueError("Deviation threshold must be 2..8")
    intervals = block_intervals(blocks)["intervals_seconds"]
    if len(intervals) < 120 or sum(value <= 0 for value in intervals[-120:]) > 12:
        return {"status": "insufficient_data", "sample": len(intervals)}
    prior = [value for value in intervals[-120:-24] if value > 0]
    recent = [value for value in intervals[-24:] if value > 0]
    if len(prior) < 86 or len(recent) < 22:
        return {"status": "insufficient_data", "sample": len(intervals)}
    baseline = statistics.mean(prior)
    current = statistics.mean(recent)
    deviation = (current / baseline - 1) * math.sqrt(len(recent))
    return {"status": "screening_signal" if abs(deviation) >= threshold else "within_screening_band",
            "direction": "slower" if deviation > 0 else "faster",
            "baseline_seconds": baseline, "recent_seconds": current,
            "standardized_deviation": deviation, "threshold": threshold,
            "baseline_intervals": len(prior), "recent_intervals": len(recent),
            "method": "mean spacing difference / exponential-process standard error; exploratory screening only"}


def concentration(counts: dict[str, int], threshold: float = 0.5) -> dict:
    """Pool block-share statistics. Unknown is kept as an explicit category."""
    if not 0 < threshold < 1:
        raise ValueError("Threshold must be between zero and one")
    positive = {name: int(count) for name, count in counts.items() if int(count) > 0}
    total = sum(positive.values())
    if not total:
        return {"sample_blocks": 0, "status": "insufficient_data"}
    shares = sorted((count / total for count in positive.values()), reverse=True)
    entropy = -sum(share * math.log(share) for share in shares)
    n = len(shares)
    ordered_counts = sorted(positive.values())
    gini = (2 * sum((index + 1) * count for index, count in enumerate(ordered_counts)) /
            (n * total)) - (n + 1) / n
    def coefficient_at(cutoff: float) -> int | None:
        cumulative = 0.0
        for index, share in enumerate(shares, start=1):
            cumulative += share
            if cumulative > cutoff:
                return index
        return None

    nakamoto = coefficient_at(threshold)
    unknown = positive.get("Unknown", 0)
    known_shares = [count / total for name, count in positive.items() if name != "Unknown"]
    unknown_fraction = unknown / total
    hhi_unknown_one = sum(share * share for share in known_shares) + unknown_fraction**2
    hhi_unknown_split = sum(share * share for share in known_shares) + unknown / total**2
    return {"sample_blocks": total, "status": "observed_pool_share",
            "shares": dict(sorted(((name, count / total) for name, count in positive.items()),
                                  key=lambda item: item[1], reverse=True)),
            "cr1": sum(shares[:1]), "cr3": sum(shares[:3]), "cr5": sum(shares[:5]),
            "cr10": sum(shares[:10]), "hhi_fraction": sum(share * share for share in shares),
            "hhi_unknown_as_one": hhi_unknown_one,
            "hhi_unknown_each_block_separate": hhi_unknown_split,
            "nakamoto_threshold_strictly_exceeds": threshold, "nakamoto_pools": nakamoto,
            "nakamoto_25": coefficient_at(0.25),
            "nakamoto_33_3": coefficient_at(0.333),
            "nakamoto_50": coefficient_at(0.5),
            "entropy_nats": entropy, "normalized_entropy": entropy / math.log(n) if n > 1 else 0.0,
            "effective_pool_count": math.exp(entropy), "gini": gini,
            "unknown_blocks": unknown, "unknown_ratio": unknown_fraction}


def difficulty_projection(current_bits: int, period_start_time: int, tip_time: int,
                          tip_height: int, expected_spacing: int | None = None) -> dict:
    """Projection only: future block times are unknown and Bitcoin uses a boundary off-by-one."""
    if tip_height < 0 or tip_time < period_start_time:
        raise ValueError("Invalid difficulty period")
    spacing = expected_spacing or TARGET_SPACING
    if spacing <= 0 or spacing > 86_400:
        raise ValueError("Expected spacing must be 1..86400 seconds")
    completed = tip_height % ADJUSTMENT_INTERVAL
    blocks_until_adjustment = ADJUSTMENT_INTERVAL - completed
    # The retarget uses the final block of this period, immediately before
    # the boundary block. Only that many future timestamps enter the span.
    future_blocks_in_span = blocks_until_adjustment - 1
    projected_span = tip_time - period_start_time + future_blocks_in_span * spacing
    target_span = ADJUSTMENT_INTERVAL * TARGET_SPACING
    ratio = max(Decimal("0.25"), min(Decimal(4), Decimal(projected_span) / Decimal(target_span)))
    projected_target = min(POW_LIMIT, int(Decimal(compact_target(current_bits)) * ratio))
    return {"blocks_remaining": blocks_until_adjustment,
            "next_adjustment_height": tip_height + blocks_until_adjustment,
            "assumed_future_spacing_seconds": spacing, "projected_timespan_seconds": projected_span,
            "projected_difficulty": str(Decimal(POW_LIMIT) / Decimal(projected_target)),
            "projected_change_fraction": str(Decimal(compact_target(current_bits)) /
                                              Decimal(projected_target) - 1),
            "kind": "scenario_projection_not_consensus_result"}


def identify_pool(coinbase_ascii: str, addresses: list[str], definitions: list[dict],
                  provider_name: str | None = None) -> dict:
    """Literal tag or payout address matching; conflicting attributions stay ambiguous."""
    text = coinbase_ascii.lower()
    candidates: dict[str, list[str]] = {}
    for pool in definitions:
        matched = [f"tag:{tag}" for tag in pool.get("tags", [])
                   if len(tag) >= 4 and tag.lower() in text]
        matched += [f"address:{address}" for address in pool.get("addresses", []) if address in addresses]
        if matched:
            candidates.setdefault(pool["name"], []).extend(matched)
    if len(candidates) > 1:
        return {"name": "Unknown", "confidence": "conflicting_tags", "evidence": candidates,
                "provider_name": provider_name}
    if candidates:
        name = next(iter(candidates))
        if provider_name and provider_name.lower() != name.lower():
            return {"name": "Unknown", "confidence": "provider_conflict", "evidence": candidates,
                    "provider_name": provider_name}
        return {"name": name, "confidence": "third_party_coinbase_tag_or_payout",
                "evidence": candidates[name], "provider_name": provider_name}
    if provider_name and provider_name.lower() not in ("unknown", "unknown pool"):
        return {"name": provider_name, "confidence": "third_party_provider_label_only",
                "evidence": [], "provider_name": provider_name}
    return {"name": "Unknown", "confidence": "unknown", "evidence": [],
            "provider_name": provider_name}


def node_network(endpoint: str) -> str:
    host = endpoint.rsplit(":", 1)[0].strip("[]").lower()
    if host.endswith(".onion"):
        return "Tor"
    if host.endswith(".b32.i2p"):
        return "I2P"
    if ":" in host:
        return "IPv6"
    if host.count(".") == 3:
        return "IPv4"
    return "Other"


def node_snapshot_counts(nodes: dict[str, list]) -> dict:
    networks = Counter(node_network(address) for address in nodes)
    agents = Counter(str(values[1]).strip("/") for values in nodes.values() if len(values) > 1)
    protocols = Counter(str(values[0]) for values in nodes.values() if values)
    return {"observed_reachable": len(nodes), "networks": dict(networks),
            "user_agents": dict(agents.most_common(30)), "protocols": dict(protocols.most_common(20)),
            "note": "Crawler-reachable endpoints; user agents are self-reported, not all Bitcoin nodes"}
