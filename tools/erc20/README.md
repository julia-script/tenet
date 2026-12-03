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
