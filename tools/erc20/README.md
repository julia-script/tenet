# OpenZeppelin ERC-20 source entry replay

The 40 recorded Cancun frames cover deployment, all twelve public views and operations, finite and infinite allowances, self-transfers, static calls, ABI decoding and ordered Solidity custom errors. The recorder compiled the unchanged reference adapter and original OpenZeppelin ERC20 implementation at `c64a1edb67b6e3f4a15cca8909c9482ad33a02b0`, using solc 0.8.30 with 200 optimizer runs. The deployed owner comes from the immutable locations reported by solc. The state comparison separately checks the two short metadata strings and reconstructs supply, balances and allowances from the reference account's raw storage. Every nonzero slot must be accounted for.

Both kernels check the complete Tenet entry's return or revert bytes, successful post-state, and ordered committed logs. The corpus preserves exceptional static write protection, which the source observer represents as empty failure. A changed output and three independently compiled source mutations must fail their named receipt equations. These comparisons cover the source-level execution model and finite reference frames. Tenet bytecode refinement and the full upstream OpenZeppelin suite have separate gates.

With the pinned Tenet toolchain and Python dependencies from CI, run:

```sh
git worktree add --detach ../erc20-input 1b19747479243647cd04c78b4347e7f397249502
python tools/erc20/check.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../erc20-input/spike/s2/contracts/erc20/token.tenet
```

To regenerate the raw snapshots and compare them byte for byte:

```sh
git clone https://github.com/OpenZeppelin/openzeppelin-contracts.git ../erc20-reference
git -C ../erc20-reference checkout c64a1edb67b6e3f4a15cca8909c9482ad33a02b0
npm install --prefix ../erc20-solc solc@0.8.30
python tools/erc20/record.py --solc ../erc20-solc/node_modules/.bin/solcjs \
  --oz ../erc20-reference --reference ../erc20-input/spike/s2/suites/erc20/reference.sol \
  --anchor-tools ../erc20-input/tools --output /tmp/openzeppelin.json.gz
cmp tools/erc20/openzeppelin.json.gz /tmp/openzeppelin.json.gz
```

## Release bytecode

The runtime gate builds the complete frozen contract on an empty executable path with both kernels. The artifact is 3,938 bytes of creation code and 3,815 bytes of runtime at the first verified revision. Its source storage layout is admin at slot 0, supply at 1, balances at 2 and nested allowances at 3. The independent OpenZeppelin adapter stores its owner immutably in code, keeps supply at slot 2 and stores its two short metadata strings. The comparison checks those values and both mappings under the respective layouts at every recorded state boundary.

All 40 frozen Cancun receipts and all 30 pinned OpenZeppelin behavior tests passed locally. Exchanging the equal-typed balance and needed amount in the checked custom error changes a recorded receipt and fails symbolic validation against the original book. The additional solc address-slot test preloads high padding bits, then checks both complete storage words after reads, successful writes, dirty ABI inputs and static failures. Stored addresses can be read, written and compared within this domain. The current map-key projection accepts arguments and the caller. The release gate uses an empty law module to isolate execution and refinement. The complete frozen inventory of ERC-20 laws has its own proof gate.

```sh
python tools/erc20/check_runtime.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../erc20-input/spike/s2/contracts/erc20/token.tenet --output /tmp/erc20-release.json
tools/test-s2-contracts --suite erc20 --artifact /tmp/erc20-release.json
```
