# WETH9 source-entry replay

The corpus preserves the raw py-evm Cancun frames of ds-weth at revision `72355fbac1755331aeab354b3e4a92ca47d06b35`, compiled with solc `0.4.26+commit.4563c3fc`. It includes 30 top-level calls or deployments and four child calls. The source pin identifies the reviewed, quantity-annotated S2 WETH9 contract at revision `ee169859efc9a476e4e8fa3e45ea4022d0246993`.

Run the following commands from the compiler checkout with the pinned Silk, Bun, and BendTT tools and a Python installation with `py-evm==0.12.1b1` and `eth-hash[pycryptodome]`.

```sh
git worktree add --detach ../weth-input ee169859efc9a476e4e8fa3e45ea4022d0246993
silk build
python tools/weth/check.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../weth-input/spike/s2/contracts/weth/weth.tenet
python tools/weth/check_laws.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../weth-input/spike/s2/contracts/weth/weth.tenet
```

Both kernels evaluate the exported source entry against the recorded inputs, outputs, storage, logs and handoffs. The receiver cases include a successful payment, a reverting recipient that returns four bytes and a storage-writing recipient whose zero-value call exhausts the stipend. Separate tests change finite-allowance handling and the withdrawal debit in the source and check the affected receipt equations fail.

The comparison verifies the reference metadata in physical slots 0, 1 and 2. It recovers balance and allowance entries from Keccak-derived physical slots rooted at 3 and 4, projecting them into the Tenet state’s two map fields. The stored reference snapshots retain their original slot indices and values. Frozen input hashes protect the source, bytecode, calldata, outputs and raw account snapshots.

The withdrawal proofs import the frozen contract and use its actual `observed_entry`, typed selector, state and reply handler. For every raw input decoding to a withdrawal in a writable zero-value frame, sufficient token credit and the authored map-sum solvency invariant imply the exact debited handoff with a 2300 stipend. The arithmetic proof bounds the caller’s credit by the whole map sum and derives the ETH affordability check. The amount, caller, source state, environment metadata and funded balance are arbitrary. Its resumption theorem quantifies over every returned logical state, balance and raw success or failure payload. The funded one-token witness also checks the concrete selector and outgoing state. Accepted success emits one Withdrawal and preserves the resumed state. Accepted failure propagates its exact bytes. Either oversized reply reverts empty. The original decoded entry rejects any nonpayable value, static withdrawal or insufficient book credit. A separate insolvent-state witness checks insufficient physical funds and proves that such a state cannot satisfy the invariant, and the supply view returns the frame’s live ether balance. Two well-typed variants change the stipend to available gas or credit the sender during withdrawal. For each, both kernels prove that the original handoff claim implies `Empty`.

The source-level `guarded.withdrawal` theorem combines these cases into the shared `Stretch.Local` predicate for every calling environment, decoded withdrawal, entered balance and solvent source state. It proves the map-sum invariant for the debited handoff and preserves ordered logs and reply bytes through reentry. The `guarded.total_supply` theorem checks the live ETH balance and the nonpayable refusal on both writable and static frames. Each mutant also yields a checked proof that a local witness requiring the correct debit and stipend implies `Empty`.

To reproduce the corpus, use an isolated checkout of the reference repository and the same suite patch and compiler settings as the upstream test runner.

```sh
git clone https://github.com/dapphub/ds-weth.git ../weth-reference
git -C ../weth-reference checkout 72355fbac1755331aeab354b3e4a92ca47d06b35
git -C ../weth-reference submodule update --init --recursive
suite="$(realpath ../weth-input/spike/s2/suites/weth)"
git -C ../weth-reference apply "$suite/suite.patch"
npm install --prefix ../weth-solc solc@0.4.26
solc="$(realpath ../weth-solc/node_modules/solc)"
(cd ../weth-reference && SOLC_JS="$solc" node "$suite/compile.cjs")
python tools/weth/record.py --ds-weth-artifact ../weth-reference/WETH9_.json \
  --anchor-tools ../weth-input/tools --output /tmp/ds-weth9.json.gz
cmp tools/weth/ds-weth9.json.gz /tmp/ds-weth9.json.gz
```

The complete frozen receipt check reads the original WETH law file byte for byte, adds the source witnesses, and checks all 28 generated typed or raw propositions in both kernels. Withdrawal binds the actual initial CALL and its exact request. The resumption proof checks the captured continuation on success and failure, including every return-data length, the retained failed-call state and every solvent successful callback state. Fifteen changed law clauses exercise storage, events, returns, gas and reply handling. Run `python tools/weth/check-receipts.py --tenet /absolute/path/to/tenet` after building.

The deployed WETH9 project uses the original `weth.tenet` and `LAWS.tenet` together with its authored `PROOF.tenet`. The `execution.stretches` theorem covers every selected frame in a valid execution from creation, including entries reached while withdrawal is suspended. Its opening observation records the debited state and exact request. After a matching payment the same predicate records the actual child reply, state, balance, ordered logs and terminal result. The `execution.observations` theorem proves the authored sum-of-balances bound at the reachable observations. The constructor, gift and step rules cover gifts, wraparound credits, self-transfers, reentry and failure.

```sh
python tools/weth/check-receipts.py --deployed /absolute/path/to/tenet
python tools/weth/check-receipts.py --project /tmp/weth-project
```

The first command runs the native and pinned kernels, removes the global witness, and changes the authored historical payment amount and Withdrawal log in separate copies. Each mutation must fail and leave the prior checked book intact. The second command writes the project so it can be built or inspected directly.

The full Cancun runtime is built from the frozen source and law file with the deployed WETH9 proof described above. The gate compares the native-only and two-kernel release artifacts, checks the published source hashes, validates both theorem definitions and their original clause spans against the checked book, and runs the pinned ds-weth test bodies on the emitted runtime. Its image validator checks both outcomes of the allowance test, including the shared token-transfer continuation, against arbitrary account state under the reported storage and gas assumptions. The runtime gate compares every recorded result, storage image, nested account, event and stipend. Two alternate images change the allowance conjunction to a disjunction and fail validation. Independent Cancun execution distinguishes each altered branch.

After compiling the pinned upstream harness as above, run the complete release check from the compiler checkout.

```sh
python tools/weth/check_runtime.py --tenet build/x86_64-unknown-linux-gnu/dev/tenet \
  --source ../weth-input/spike/s2/contracts/weth/weth.tenet \
  --upstream-harness ../weth-reference/WETH9Test.json
```

The constructor gate also deploys the original and emitted WETH9 with suffix bytes and nonzero ETH. Separate two-word constructors run against solc 0.4.26 and 0.8.30 to check missing words, address cleanup, trailing words and nonpayable reverts. Canonical Tenet constructors require the exact declared argument length. The self-transfer cases independently compare both runtimes on direct and delegated transfers back to the owner, including insufficient credit, insufficient allowance, unlimited allowance and zero amounts.
