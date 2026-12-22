# Validation record

This record separates executed checks from unverified claims. The machine-readable results are in [validation-live.json](validation-live.json), produced by `scripts/validate_mainnet.py` on 2026-12-22 UTC (2026-12-23 Korea time).

| Check | Observation | Reference | Result | Scope |
| --- | --- | --- | --- | --- |
| Continuous Mainnet headers | 2016 blocks, heights **979193–981208** | Mempool.space public block API | Every adjacent parent hash and height matched | One source, not an independent node |
| Retarget at 979776 | Computed `17021709` | Block's `nBits` `17021709` | Match | Prior period's first/last timestamp |
| Retarget at 977760 | Computed `1701f0a3` | Block's `nBits` `1701f0a3` | Match | Same calculation and source |
| Retarget at 975744 | Computed `17021673` | Block's `nBits` `17021673` | Match | Same calculation and source |
| Monthly pool count | Sum of named/Unknown categories equals provider-reported block count | Mempool.space mining pool response | Match | Provider attribution, not independent miner ownership |
| Node snapshot count | Number of parsed endpoint records equals reported total | btcnodes.io latest snapshot | Match at ingestion | Reachable endpoints only; geography separately estimated |
| Regtest indexer | Real Bitcoin Core 32.1 mined blocks, duplicate replay, invalidation and replacement chain | Isolated local Regtest RPC | 1 integration test passed | Not a Mainnet consensus-equivalence test |

The first regtest test failed because `generatetoaddress` recreated a previously invalidated candidate block using the same coinbase destination. It was corrected to mine the replacement branch to a new wallet address, then rerun successfully. The data source, checks and correction are traceable in the test code.

The 2016-block backfill inserted 1870 new rows because 146 heights already existed. It did not trigger a reorganization during that run. Subsequent normal polling can add more blocks; the JSON record is a frozen observation, not a current tip claim.

## Mainnet RPC and independent-source gaps

No operator-owned, fully synchronized Bitcoin Core Mainnet node was available on the development host. The Core adapter and read-only RPC calls are implemented, and a real Core instance was tested in Regtest, but a **Mainnet Core comparison has not been performed**. A public Blockstream Esplora request returned HTTP 429 during investigation; it was not used to claim independent validation. Hashrate and pool attribution have not been independently reconciled against a second provider over an identical window. A 30-day pool summary is displayed from the provider; it is not 30 days of locally indexed block metadata.

Historical fee revenue, node country/ASN accuracy, user-agent truthfulness, miner equipment ownership, and hidden-node counts are not independently verifiable from the available public observations. No adjustment is applied to make sources agree.

## Executed commands

```text
PYTHONPATH=backend python scripts/validate_mainnet.py
python -m pytest -q -m 'not regtest'
BITCOIND_BIN=<verified Bitcoin Core 32.1 executable> python -m pytest -q -m regtest
cd frontend && npm run test:e2e
```

The test-only synthetic CI fixture has an explicit `test-fixture` network marker and is never used to produce the screenshots or live validation file. It is kept separate from the Mainnet database.
