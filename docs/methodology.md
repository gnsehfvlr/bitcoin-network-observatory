# Measurement methodology

All computations use the explicitly indexed or provider-reported observation set. Missing values remain unavailable rather than becoming zero. A block header timestamp is a miner-provided consensus field; it is not the time our service first saw the block.

## Block work and hashrate

For compact `nBits`, decode target `T` using Bitcoin's compact exponent and mantissa. Reject negative, zero or above-network-limit targets. Approximate proof-of-work for a block as `floor(2^256 / (T + 1))`. For a contiguous set of indexed blocks `B_0 … B_n`, with every parent hash verified:

```text
Observed-window hashrate = sum(work(B_1) … work(B_n))
                           / (header_time(B_n) - header_time(B_0))
```

The first block contributes the starting timestamp but no included work. An elapsed time of zero or less returns `N/A`. This estimates hashes per second; hash computations cannot be directly counted. Short windows are especially noisy because mining is stochastic and header timestamps are imperfect. The daily Mempool.space series is a separate provider estimate with a different window and should not be compared as if definitions match exactly. The UI converts H/s to EH/s by division by `10^18`.

When at least 30 intervals in the indexed window have the same compact difficulty, the API also reports an **approximate** 95% interval: estimate × `(1 ± 1.96 / sqrt(interval_count))`, floored at zero. This is a normal approximation to Poisson block-count uncertainty under constant difficulty and hashrate; it does not include header-timestamp manipulation, difficulty changes or source errors. Otherwise the interval is `N/A`. The 7-day and 30-day chart lines are arithmetic moving means of the provider's daily points and remain unavailable until their full window exists.

## Difficulty and retarget

Difficulty is `mainnet_pow_limit / target`. For a historical Mainnet period ending at adjustment height `H`, the prior period begins at `H - 2016` and ends at `H - 1`. Mainnet's target timespan is `2016 × 600` seconds. The observed difference is the two endpoint header timestamps, clamped to one quarter through four times the target timespan. The new target is the prior target multiplied by this clamped difference and divided by the target timespan, limited to Mainnet's proof-of-work maximum and encoded back to compact form. Integer truncation and compact encoding matter. This path was validated at three historical adjustment boundaries; the exact bits and hashes are recorded in [validation-live.json](validation-live.json).

The *next adjustment* view is a separate scenario. `blocks_remaining` counts blocks until the adjustment height, including the boundary block. The retarget timespan ends at the preceding block, so the projection adds `(blocks_remaining - 1) × user_assumed_spacing` to the observed elapsed time. Future blocks and timestamp choices are unknown, so this is not a consensus result. Regtest has a different proof-of-work limit and halving interval; the isolated regtest test uses those values and does not claim Mainnet difficulty equivalence.

## Mining pool attribution

The checked-in [mempool/mining-pools registry](../data/mining-pools/pools-v2.json) supplies literal coinbase tags and exact payout addresses. A block can have a local tag match, a third-party provider label, both, or neither. Multiple competing matches and disagreement with the provider label become `Unknown` with a conflict state. Coinbase tags can be imitated, and pool membership does not prove ownership of hardware. The provider's trailing period pool counts are kept separate from the locally indexed block window.

For `N` blocks and pool `i` with `b_i` attributed blocks, observed share is `p_i = b_i / N`. Unknown remains a category. Top-k concentration ratios sum the `k` largest shares. HHI uses fraction-scale shares: `Σ p_i²`, ranging from `1/n` for `n` equal categories toward 1 for one category. Because Unknown may represent several pools, the API also shows two bounds: all Unknown blocks as one category and every Unknown block as a separate category. These are sensitivity assumptions, not discovered pools.

The observed-pool Nakamoto coefficient at threshold `q` is the smallest `k` for which the sum of the `k` largest `p_i` is **strictly greater** than `q`. Equality does not pass. The current public UI shows `q = 0.5`. This is about attributed block shares; it does not establish who owns or controls miners. Shannon entropy is `-Σ p_i ln(p_i)`, normalized by `ln(n)` when `n>1`; effective category count is `exp(entropy)`. The Gini coefficient uses sorted block counts. Unknown is a category in each direct result.
The API also returns coefficients at 25% and 33.3% using the same strict inequality.

## Public node observations

The btcnodes.io snapshot is a set of publicly reachable endpoints, not all validating nodes. One endpoint need not be one physical machine or unique operator. Network types are parsed from endpoint strings. User agent and protocol are self-reported. DB-IP Lite country and ASN mappings are IP-based estimates. Tor, I2P, private and unmapped addresses remain without a physical country. Only aggregate country, ASN, network type and agent counts are stored. Country and ASN concentration calculations describe the mapped crawler sample, not consensus or hashrate control.

## Block production screen

The exploratory screen requires at least 120 consecutive interval observations and rejects a window with more than 10% nonpositive header gaps. It compares the latest 24 positive intervals with up to 96 prior positive intervals. Its standardized deviation is `(recent_mean / baseline_mean - 1) × sqrt(recent_sample)`, an exponential-process standard-error approximation. The default threshold is 3.5, configurable from 2 to 8. A signal says only that this sample's spacing differs from the baseline under the stated approximation; it is not evidence of an attack or outage. Header timestamps, short samples and changing hashpower can invalidate the model's assumptions.

## Mining economics

The indexed-window reward is block subsidy plus recorded transaction fees. Satoshi amounts are summed as integers and converted to BTC with `Decimal`. If any indexed block lacks fee data, total reward and fee share are `N/A`. Applying the latest BTC/USD spot price to that BTC total yields a current-price translation, not historical realized USD revenue. Electricity, hardware, cooling, labor and capital costs are not measured; profitability is not computed.
