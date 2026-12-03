# Solidity controls for M2

These controls cover the S2 features that the PR #2 emitter could not compile. Each directory under `subjects` contains a proposed Tenet input and a Solidity reference with the same public behavior. The fixtures here were produced by solc 0.8.30+commit.73712a01 and py-evm 0.12.1b1 on Cancun. Native elaboration and evaluation of the Tenet inputs are a separate M2 gate.

| Subject | Observed behavior |
| --- | --- |
| error-string | A write commits below the limit. At the limit its write rolls back with the complete ABI `Error(string)` payload. |
| abi-string | Empty, embedded NUL and multiword UTF-8 results, invalid offsets, truncated data and nonpayability. |
| bounded-loop | Bounded byte accumulation and its limit. The pair’s bounded integer square root returns the floor, including at the largest uint256 input. |
| tuple-results | A stateful method returns both the old and new values in ABI order. A read-only attempt rolls back. |
| packed-reserves | Two uint112 reserves and one uint32 timestamp share a word. Deployment and each individual field update preserve the other bits. |
| bytes-callback | A callback sees the intermediate state, receives the original dynamic data and can refuse it. Subsequent rollback removes its log. |
| optional-token-reply | A token can return empty data, false, true, a noncanonical nonzero word, a short word or a revert. Distinct cases exercise exactly 4,096 and 4,097 returned bytes. |
| stipend-transfer | A successful receiver, a receiver that returns revert data and a receiver that writes storage each receive exactly 2,300 gas for zero and positive amounts. The payable constructor funds these calls. Static mode and insufficient funds have separate cases. |
| legacy-static-arguments | A 0.8.30 dispatch shim reproduces WETH9’s historical fixed-width argument reads, including right-padding, trailing data and the low 160 address bits. |

The files use the parent corpus’s `format: 1`. Each root has a parallel description in `labels`. The artifact’s ABI, Solidity storage layout and both source hashes are kept at the top level. The legacy project supplies its ABI separately because the Solidity shim implements its public selectors inside `fallback`. All nested frame inputs, results, logs and account snapshots have the same representation as the original 48-project corpus. Target creation code and deployed code are content-addressed. For conditional paths that call another contract, the test deploys the foreign implementation and executes its instructions.

Run the following from the repository root with Python 3.11, py-evm 0.12.1b1, eth-abi 5.2.0 and solc 0.8.30. The first command recompiles the sources, verifies the scenario-specific assertions including the forwarded stipend and compares the complete recorded JSON. The second restores each individual prestate and replays the published observations without invoking solc.

```sh
python tools/record-solidity-anchors --check --solc /absolute/path/to/solc
python tools/replay-anchors --suite tools/fixtures/anchors/solidity
```

Use `--output DIR` to write a fresh corpus for comparison. The compiler targets Cancun with the optimizer enabled at 200 runs and omits CBOR metadata. `index.json` hashes the uncompressed JSON.
