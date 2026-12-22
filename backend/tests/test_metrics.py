from decimal import Decimal

import pytest
from bno.metrics import (
    block_intervals,
    block_work,
    compact_target,
    concentration,
    difficulty,
    difficulty_projection,
    encode_compact_target,
    estimated_hashrate,
    identify_pool,
    interval_anomaly,
    next_mainnet_bits,
    node_network,
    node_snapshot_counts,
    subsidy_sats,
)


def chain():
    return [
        {"height": 1, "hash": "a" * 64, "previous_hash": "0" * 64,
         "bits": 0x1D00FFFF, "timestamp": 1000},
        {"height": 2, "hash": "b" * 64, "previous_hash": "a" * 64,
         "bits": 0x1D00FFFF, "timestamp": 1600},
        {"height": 3, "hash": "c" * 64, "previous_hash": "b" * 64,
         "bits": 0x1D00FFFF, "timestamp": 2200},
    ]


def test_compact_target_work_and_hashrate():
    assert compact_target(0x1D00FFFF) == 0xFFFF << 208
    assert difficulty(0x1D00FFFF) == Decimal(1)
    assert block_work(0x1D00FFFF) > 0
    estimate = estimated_hashrate(chain())
    assert Decimal(estimate["hashrate_hs"]) == Decimal(2 * block_work(0x1D00FFFF)) / 1200
    assert estimate["block_intervals"] == 2
    assert estimate["approximate_confidence_interval"] is None
    assert estimated_hashrate(chain()[::2]) is None
    with pytest.raises(ValueError):
        compact_target(0x1D80FFFF)

    longer = [{"height": height, "hash": f"{height+1:064x}",
               "previous_hash": f"{height:064x}", "bits": 0x1D00FFFF,
               "timestamp": 1000 + height * 600} for height in range(32)]
    assert estimated_hashrate(longer)["approximate_confidence_interval"]["lower_hs"]


def test_subsidy_and_difficulty_scenario():
    assert subsidy_sats(0) == 5_000_000_000
    assert subsidy_sats(210_000) == 2_500_000_000
    assert subsidy_sats(840_000) == 312_500_000
    projection = difficulty_projection(0x1D00FFFF, 0, 600 * 1000, 1000)
    assert projection["next_adjustment_height"] == 2016
    assert projection["blocks_remaining"] == 1016
    assert difficulty_projection(0x1D00FFFF, 0, 600 * 2015, 2015)["blocks_remaining"] == 1
    assert projection["kind"] == "scenario_projection_not_consensus_result"
    with pytest.raises(ValueError):
        difficulty_projection(0x1D00FFFF, 100, 99, 1000)


def test_mainnet_compact_retarget_boundaries():
    assert encode_compact_target(compact_target(0x1D00FFFF)) == 0x1D00FFFF
    assert next_mainnet_bits(0x1D00FFFF, 1_000, 1_000 + 2016 * 600) == 0x1D00FFFF
    assert next_mainnet_bits(0x1D00FFFF, 1_000, 1_000 + 2016 * 300) == 0x1C7FFF80
    assert next_mainnet_bits(0x1D00FFFF, 1_000, 1_000 + 2016 * 1200) == 0x1D00FFFF


def test_concentration_unknown_and_strict_threshold():
    result = concentration({"A": 4, "B": 3, "Unknown": 3})
    assert result["sample_blocks"] == 10
    assert result["cr1"] == 0.4
    assert result["cr3"] == 1.0
    assert result["hhi_fraction"] == pytest.approx(0.34)
    assert result["nakamoto_pools"] == 2
    assert result["nakamoto_25"] == 1
    assert result["nakamoto_33_3"] == 1
    assert result["nakamoto_50"] == 2
    assert result["hhi_unknown_as_one"] > result["hhi_unknown_each_block_separate"]
    assert concentration({"A": 5, "B": 5})["nakamoto_pools"] == 2
    assert concentration({})["status"] == "insufficient_data"


def test_block_interval_clock_anomalies_and_pool_evidence():
    blocks = chain()
    blocks[2]["timestamp"] = 1500
    result = block_intervals(blocks)
    assert result["sample"] == 2
    assert result["nonpositive_header_intervals"] == 1
    definitions = [{"name": "Example", "tags": ["/Example/"], "addresses": ["address"]}]
    assert identify_pool("miner /Example/", [], definitions)["name"] == "Example"
    assert identify_pool("miner", ["address"], definitions)["name"] == "Example"
    conflict = identify_pool("/Example/", [], definitions, "Different")
    assert conflict["confidence"] == "provider_conflict"
    assert identify_pool("", [], definitions)["name"] == "Unknown"


def test_node_counts_do_not_claim_all_nodes():
    nodes = {"x.onion:8333": [70016, "/Satoshi:32.0/", 1, 1, 1],
             "1.1.1.1:8333": [70016, "/Satoshi:32.0/", 1, 1, 1],
             "a.b32.i2p:8333": [70017, "/Knots:1/", 1, 1, 1]}
    result = node_snapshot_counts(nodes)
    assert result["observed_reachable"] == 3
    assert result["networks"] == {"Tor": 1, "IPv4": 1, "I2P": 1}
    assert node_network("[2001:4860::1]:8333") == "IPv6"


def test_sustained_interval_screen_requires_sample_and_reports_direction():
    blocks = []
    stamp = 1_000
    for height in range(145):
        if height:
            stamp += 1200 if height > 120 else 600
        blocks.append({"height": height, "hash": f"{height:064x}",
                       "previous_hash": f"{height-1:064x}", "timestamp": stamp})
    result = interval_anomaly(blocks)
    assert result["status"] == "screening_signal"
    assert result["direction"] == "slower"
    assert result["baseline_seconds"] == 600
    assert result["recent_seconds"] == 1200
    assert interval_anomaly(blocks[:90])["status"] == "insufficient_data"
    with pytest.raises(ValueError):
        interval_anomaly(blocks, 0.1)

\n