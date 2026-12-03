# Uniswap v2 Pair LP source replay

The recorder deploys the published `@uniswap/v2-core@1.0.1` Pair in py-evm Cancun. Its creation code has Keccak-256 `96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f`. The genuine factory-only initializer sets the token addresses. An initial mint reads the fixture's two underlying balances of 200,000 and 50,000, producing 100,000 LP shares, including the 1,000 shares locked at the zero address.

The 24 subsequent frames cover all 14 LP and metadata views plus transfers, self-transfers, approvals, finite and unlimited delegated transfers, insufficient balance and allowance, and static write protection. The replay projects all 13 persistent fields, checks the reference domain separator, accounts for every nonzero storage slot, and compares return or revert bytes, successful post-state, and ordered logs in both kernels. A source mutation exchanges the reserves returned by the getter and must fail the corresponding receipt. The direct-constructor adapter, guarded liquidity operations, and swap and flash paths are outside this LP slice.

Use the Python dependencies and Tenet toolchain from CI.

```sh
git worktree add --detach ../pair-input bb0d788b2402e8b897af1c9642175b66493ea89c
python tools/pair/check.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-input/spike/s2/contracts/pair/pair.tenet
```

The recorder consumes the upstream release artifact and the same frame recorder used by the S2 controls. To regenerate and compare the compressed snapshots, run the following from the compiler checkout.

```sh
curl -fsSL https://registry.npmjs.org/@uniswap/v2-core/-/v2-core-1.0.1.tgz -o /tmp/v2-core.tgz
tar -xOf /tmp/v2-core.tgz package/build/UniswapV2Pair.json > /tmp/UniswapV2Pair.json
python tools/pair/record.py --artifact /tmp/UniswapV2Pair.json \
  --anchor-tools ../pair-input/tools --output /tmp/uniswap-lp.json.gz
cmp /tmp/uniswap-lp.json.gz tools/pair/uniswap-lp.json.gz
```

## Safe token transfers

The source's private `sendToken` action binds a raw bounded reply to a mutable call. Ten additional cases run the deployed original Pair's `skim` entry against a token with a controlled `transfer` reply. They compare the exact request from that call and the terminal bytes against the source action, including empty successful replies, short and trailing data, noncanonical nonzero words, and callee reverts. The private action omits the enclosing skim operations; the reference's second token always succeeds.

```sh
git worktree add --detach ../pair-transfer-input 4ab38a3acc4d4c3b9008ea18d20e5e79393dbd21
python tools/pair/check-transfer.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-transfer-input/spike/s2/contracts/pair/pair.tenet
```

## Guarded skim

Eleven complete executions start from the original mint's persisted account, including both nonzero LP balances and distinct packed reserves. Each run holds the reserve lock across the balance queries and token transfers. The 28 child frames expose the request kind, target, value, bytes and state at every handoff. The two-kernel replay covers zero and nonzero surpluses, each subtraction failure, both transfers refusing, malformed token replies, a locked pair and a static parent. The successful frames restore the lock to one. The failed frames keep the original state.

```sh
git worktree add --detach ../pair-skim-input b1dc55eac1c630754ee14cdd629734af686f25fe
python tools/pair/skim.py check --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-skim-input/spike/s2/contracts/pair/pair.tenet
python tools/pair/skim.py record --anchor-tools ../pair-skim-input/tools --output /tmp/uniswap-skim.json.gz
cmp /tmp/uniswap-skim.json.gz tools/pair/uniswap-skim.json.gz
```

## Reserve synchronization

Thirteen executions check the original `sync` entry, 20 real static balance queries, the packed storage, and the `Sync(uint112,uint112)` log. They include maximum reserves, both reserve overflows, both query failure positions, a zero prior reserve, a wrapped 32-bit timestamp, and cumulative prices wrapping at 256 bits. The checked source reads both balances under the reserve lock. Six further checks independently remove its explicit copyable quantities and require a live-check refusal.

```sh
git worktree add --detach ../pair-sync-input 7e24f5837e1eac6619aeee419d040461fbc39623
python tools/pair/sync.py check --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-sync-input/spike/s2/contracts/pair/pair.tenet
python tools/pair/sync.py record --anchor-tools ../pair-sync-input/tools --output /tmp/uniswap-sync.json.gz
cmp /tmp/uniswap-sync.json.gz tools/pair/uniswap-sync.json.gz
```

## Solidity v1 external returns

The reviewed Asset and Factory interfaces use the Solidity 0.5.x ABI v1 rule for `balanceOf` and `feeTo` replies. A complete first word is required. The decoder ignores trailing bytes and masks addresses to 160 bits. Nine bounded-reply comparisons exercise the original Pair's sync and protocol fee mint. The address oracle reads the fee recipient from the LP Transfer emitted during mint. An additional complete sync case compares both handoffs, state, and its log when a balance response has trailing bytes. Removing the interface annotation makes the canonical decoder fail that original query receipt.

```sh
git worktree add --detach ../pair-v1-input 087a645a02dd06a482da3538a9f62b8f69132231
python tools/pair/check-v1-queries.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-v1-input/spike/s2/contracts/pair/pair.tenet --anchor-tools ../pair-v1-input/tools
```

## Bounded square root

The pure helper used by mint compiles to a structural recursion on its source iteration limit. Each iteration reads registers in assignment order. The sourced checker compares 19 closed results against the published Uniswap Math library running on Cancun and Python's integer square root. Inputs include adjacent square boundaries, the initial liquidity product of ten billion, and the maximum 112-bit reserve. The 224-bit and 256-bit maxima are independently checked in Solidity and Python. Normalizing a closed source square-root equality for either of those inputs currently exceeds the native kernel's reduction budget.

The same gate checks 13 independent division/fallback values and three normal ABI calls that nest checked multiplication inside the loop helper, including its overflow revert. A second function with renamed registers checks the zero, one and two iteration limits. Removing any of the three copyable marks in the original helper must fail its live check.

```sh
git worktree add --detach ../pair-sqrt-input 3fbac6493b0295c72588d62bae3f9325251a4b27
npm install --prefix /tmp/uniswap-math --ignore-scripts solc@0.5.16 @uniswap/v2-core@1.0.1
python tools/pair/sqrt.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-sqrt-input/spike/s2/contracts/pair/pair.tenet \
  --solc /tmp/uniswap-math/node_modules/.bin/solcjs \
  --math /tmp/uniswap-math/node_modules/@uniswap/v2-core/contracts/libraries/Math.sol
```

## Protocol fee

The original private `mintFee` action returns its typed boolean to its caller through the active frame. The replay compiles the authenticated Solidity v1.0.1 Pair and its nine imports with a public wrapper that calls the original private function. Twelve Cancun executions compare returned bytes, balances, all 13 persistent fields, emitted LP transfers and the outbound fee-recipient query. Seven additional calls to the published Pair's normal mint entry independently compare its protocol transfer logs. Cases include disabling fees and clearing the invariant, zero and decreasing root growth, rounding down, fee minting, a numerator overflow, static write protection, malformed replies and Solidity ABI v1 trailing data. A wrong private-result binding and all five individual copyable-marker reversions fail verification.

```sh
git worktree add --detach ../pair-fee-input a08e1d9a7af265468a7151155ba4cfc81ee18c87
python tools/pair/fee.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-fee-input/spike/s2/contracts/pair/pair.tenet --anchor-tools ../pair-fee-input/tools \
  --solc /tmp/uniswap-math/node_modules/.bin/solcjs \
  --contracts /tmp/uniswap-math/node_modules/@uniswap/v2-core/contracts
```

## Liquidity minting

Eighteen complete messages exercise the published Pair's public `mint(address)` entry, from a first deposit and the minimum-liquidity lock to subsequent proportional and limited-side deposits, protocol share minting, zero shares, fee updates, arithmetic failures, malformed foreign replies, static protection and the reserve lock. The check compares the 13 persistent fields, all request and reply bytes, handoff states, ordered LP transfers and reserve/mint logs, and the final success or failure bytes. Each of the seven individual quantity reversions fails the native live check. A scope negative rejects a simultaneous assignment that tries to read its own newly introduced first name.

One further message starts with positive share supply and a zero reserve. The Solidity 0.5.16 runtime executes INVALID on the zero denominator and consumes all remaining gas. The Tenet source's checked quotient returns an empty failure. The gate verifies the public empty output, rollback and query sequence for that message. Its original VM halt kind and gas differ from a source revert. All nineteen messages make 47 child queries.

```sh
git worktree add --detach ../pair-mint-input 981b97575429429b2019b665b5320d5b9c77403c
python tools/pair/mint.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-mint-input/spike/s2/contracts/pair/pair.tenet --anchor-tools ../pair-mint-input/tools
```

## Liquidity burning

Fifteen complete public burns run against the published Pair. A normal LP transfer funds the Pair for each redemption. The two underlying token accounts execute the published ERC-20 balance and transfer methods, so returning assets updates their real balances and emits their own logs. Each source comparison checks the ordered requests, replies, all Pair state fields, Pair logs and exact output bytes. The ledger checks also verify the foreign balances and their rollback when the second transfer refuses.

The 64 child frames cover both transfer positions, the fee query and post-transfer balance reads. Cases include full and rounded redemptions, protocol fees, zero liquidity, raw empty and false token results, child failure, reserve lock and static protection. Removing any of nine copyable marks in the original entry fails its native live check.

```sh
git worktree add --detach ../pair-burn-input 902804e072cbe29342efde90274c94494e0294f4
python tools/pair/burn.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-burn-input/spike/s2/contracts/pair/pair.tenet --anchor-tools ../pair-burn-input/tools
```

## Swaps and flash callbacks

`swap.py` compares the complete Pair swap against its published Cancun runtime. The source checks `Tx.has_code(to)` at the flash boundary, after token transfers. The recorder observes the actual EXTCODESIZE operand and result at that point. An empty-code recipient reverts with no callback child. For a recipient with code, the 96-byte callback can repay, underpay or test the reentrancy lock before repaying. The legacy void interface accepts arbitrary bounded success bytes. Parent state, each immediate request, terminal bytes and ordered logs are included in the kernel comparisons. Py-evm separately checks all four nested calls during flash execution.

Independent review reran the full gate on the frozen guarded source. Both kernels checked all 21 complete swap receipts and py-evm confirmed the four nested callback frames. The oversized reply reproduced the documented disagreement.

The 4,097-byte void reply is a measured difference. The published Solidity contract continues when a void callback returns that payload. Tenet applies its specified 4,096-byte reply cap and reverts. The gate requires the candidate equality to fail. It also requires the code-guard removal, forged positive observation, callee policy removal and both public decoder substitutions to fail their respective receipts.

```sh
python tools/pair/swap.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../pair-input/spike/s2/contracts/pair/pair.tenet --anchor-tools ../pair-input/tools \
  --solc /path/to/solcjs
```
