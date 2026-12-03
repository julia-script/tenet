# Tenet

Tenet is a proof language for EVM contracts. The Silk compiler builds Cancun contracts with typed views and entries, packed storage, records, nested mappings, events, external calls, invariants and transitions. A plain build checks the project’s proofs and bytecode refinement with the native Silk kernel. A release build also checks them with the pinned Lean-built BendTT executable. The original vault’s four human-written laws cover the generated ABI entry and its payment continuations. Independent tests compare 16 executions of the deployed runtime to that entry, including the account visible during a payment.

## Try the compiler

Build Tenet with Silk `0.1.0-dev.109+17bfab96ada9`. The resulting executable builds the original four-law vault offline on its own. The same native frontend builds stateless Bool, I256 and Bytes32 views and the stateful examples below. Register checks storage updates, calldata dispatch and a payable entry. The frame-context example also exercises the receive entry, account balance and block context. The records example checks storage writes through nested constructors and proves that the previous record is preserved. Allowances verifies updates to a two-level address mapping using checked trie definitions. Deposits verifies checked arithmetic, error replies, events and a withdrawal payment. The executable elaborates the frame trace and ABI libraries from their source. It checks the staged source hashes for the remaining kernel library dependencies before linking them. [Register](examples/register) · [Frame context](examples/frame-context) · [Records](examples/records) · [Allowances](examples/allowances) · [Deposits](examples/deposits) · [Typed events](examples/typed-events)

The native frontend checks curried functions and local bindings, imported methods, dependent functions, existential and refined laws, tuples, and equality rewrites. Datatypes can have quantity parameters, strictly positive continuation fields, or no constructors. Functions can match several arguments exhaustively and recurse on constructor fields. Contract features beyond that subset use Bun `1.4.5` and the pinned Bend source frontend to elaborate the whole project. The native Silk kernel checks the resulting book in both cases. The Linux CI workflow includes the Silk download and archive digest. [Linux CI](.github/workflows/check.yml)

On x86-64 Linux, build and run the vault with

```sh
silk build
export PATH="$PWD/build/x86_64-unknown-linux-gnu/dev:$PATH"

tenet build examples/vault/PROOF.tenet -o /tmp/vault.json
```

Run the additional release verification or export a checked proof with

```sh
tenet build --release examples/vault/PROOF.tenet -o /tmp/vault-release.json
tenet laws examples/word-views/math.tenet
tenet prove examples/word-views/PROOF.tenet -o /tmp/math.bendtt
tenet build examples/word-views/PROOF.tenet -o /tmp/math.json
```

From a project directory, `tenet build` defaults to `PROOF.tenet` and writes `tenet-artifact.json`. The JSON includes the Solidity ABI, storage layout, creation and runtime bytecode, fork, law-file and bytecode hashes, and verification status.

| Command | Kernels checking source proofs and bytecode comparisons | Artifact `manifest.kernels` |
| --- | --- | --- |
| `tenet build` | Native Silk | `["silk"]` |
| `tenet build --release` | Native Silk and the independent Lean-built BendTT verifier | `["silk", "lean-bendtt"]` |

Projects using the Bend source frontend also build offline once Bun and the pinned sources are installed. Release builds and `tenet prove --verdict` fetch a standalone BendTT executable on first use and verify its SHA-256 against the platform digest embedded in Tenet. Tenet performs the HTTPS download, hash check, and launch itself. Run `tenet verifier --install` to populate the cache and print the executable path. Subsequent checks rehash the cached bytes before launch. For offline verification, set `TENET_BENDTT` to the absolute path of the matching release asset. The same digest check applies. Only maintainers rebuilding the verifier assets need a Lean installation. [Verifier binaries](https://github.com/julia-script/tenet/releases/tag/bendtt-6180be5-lean4.34.0) · [Pinned digests](runtime/verifiers.json)

On a failed uniform proof, Tenet can check a sibling `REFUTE.tenet` for a counterexample. The Vault example supplies a closed withdrawal, an inhabitant of `Vault.step -> Empty`, and evidence that the actual ABI entry reaches a payable call which breaks the named invariant. If the active kernels validate both proofs, the diagnostic identifies the contract action, invariant and source proof line. The withdrawal witness applies to the pay-before-debit mutation. [Vault witness](examples/vault/REFUTE.tenet) · [Handoff evidence](base/first_handoff.bend)

To use the supplemental pinned source frontend for other projects, set its checkout path in the shell.

```sh
git clone https://github.com/bendlang/bend ../tenet-bend
git -C ../tenet-bend checkout 6180be5b21c4af6895395b27ad3cde026909364e
export TENET_BEND="$(cd ../tenet-bend && pwd)"
```

The Register project uses four stateful receipt laws. Each successful receipt specifies the entire returned state and bytes, including the previous value, and each rejected case specifies the revert payload. The public clauses quantify over every calldata string that selects the declared call. Their deployed stretch theorem binds the checked initializer and raw entry. This terminal receipt form currently accepts U256 expressions, state field updates, empty logs, and explicit value and read-only rejection cases. A complete case table is needed to derive its aggregate theorem. [Register laws](examples/register/LAWS.tenet)

The Seed project declares a receipt on its payable initializer. The statement starts with fresh storage, decodes the raw creation arguments and proves the four returned fields for every writable creation with an admissible balance credit. To reproduce a dropped constructor write, remove `self.second := end` and run `tenet prove --refute init examples/constructor/PROOF.tenet`. The counterexample checks the original initializer on the encoded arguments 1 and 0. [Constructor laws](examples/constructor/LAWS.tenet)

## Current language support

At the PR #2 baseline, 10 of the 48 example projects built with an empty executable search path and a fresh home directory on Linux. The other 38 request the pinned Bend source frontend. All builds use the Silk kernel. Release builds additionally run the published BendTT kernel.

For a source-scoped U256 receipt law, `tenet prove --refute METHOD PROOF.tenet -o counterexample.bendtt` searches raw calls. For pure word views it tests 0, 1 and 2 for the first four arguments and zero for later arguments. For terminal receipts over U256 fields, it also tries the zero state and sets each of the first four fields to one in turn. It samples writable calls with value zero or one and read-only calls with value zero, up to 243 calls. A successful search prints the calldata, return or revert data, and any differing surviving field. Both kernels verify the exported proof that the authored statement at those arguments implies `Empty`. An exhausted search exits unsuccessfully and preserves any existing output file.

Run `tools/mutate-source --tenet /path/to/tenet --output results` for the seeded Word-views, Register and Seed source mutations. The report lists the source change, law, concrete calldata and observations for each checked counterexample. Each kill retains a replayable proof that the statement implies `Empty`. Mutants lacking a checked refutation count as survivors, and the report lists projects still awaiting seeds.

| Feature | Supported behavior | Example projects |
| --- | --- | --- |
| Scalars and ABI | U256, I256, Bool, Address and Bytes32. Narrow argument padding is checked. | [Word views](examples/word-views), [signed](examples/signed), [Bytes32](examples/bytes32) |
| Storage and records | Persistent and transient fields, packed Bool and Address fields, nested records and Solidity-compatible layout. | [Records](examples/records), [packed fields](examples/packed-fields), [transient](examples/transient) |
| Mappings | Nested maps with address, word, signed, Bool and Bytes32 keys. Leaves can hold scalars or records. | [Allowances](examples/allowances), [map records](examples/map-records), [signed keys](examples/signed-map-keys) |
| Arithmetic and branching | Wrapping and checked word arithmetic, evidence for subtraction, and conditional writes. | [Checked arithmetic](examples/checked-add), [conditional writes](examples/conditional-writes) |
| Events and errors | Typed topics and data, ordered emissions, custom errors and rollback. | [Typed events](examples/typed-events), [event history](examples/event-history), [guarded initialization](examples/guarded-init) |
| Creation | Payable constructors, ABI arguments, guarded writes and construction logs. | [Constructor](examples/constructor), [typed constructor](examples/typed-constructor), [constructor events](examples/constructor-events) |
| Environment and views | Payable entries, receive, frame context, pure and balance-dependent views and typed results. | [Frame context](examples/frame-context), [result view](examples/result-view), [entry results](examples/entry-results) |
| Dynamic bytes and hashing | Byte arguments and results, checked ABI offsets, Keccak and selected precompile calls. | [Bytes](examples/bytes), [byte returns](examples/entry-bytes), [precompiles](examples/precompiles) |
| Functions and proof data | Local and imported helpers, closed template specializations, tagged data, dependent proofs and equality rewriting. More general source forms require the supplemental frontend. | [Helpers](examples/helpers), [templates](examples/templates), [tagged data](examples/tagged) |
| External calls | Payments, typed calls and static queries, raw replies, callbacks, and sequential calls. Return and revert data are bounded to 4,096 bytes. | [Checked send](examples/checked-send), [interfaces](examples/interfaces), [raw replies](examples/raw-replies), [batches](examples/batch-payments) |
| Laws and proof export | Invariants, transitions and equational laws. The vault has a separately authored whole-trace proof. Strict builds check reachable dependencies. | [Vault](examples/vault), [indicator](examples/indicator), [guarded init](examples/guarded-init) |
| Backend | One contract per proof graph. The manifest identifies the ABI and instruction patterns validated for creation and runtime. | [Register](examples/register), [vault](examples/vault) |
| Planned contract features | The follow-up adds ABI strings, bounded loops, multi-value entry returns, narrower packed integers, dynamic callback inputs, and token calls that accept empty replies. | [Follow-up gates](FOLLOWUP.md) |

The ten standalone projects are `allowances`, `deposits`, `frame-context`, `records`, `register`, `tagged`, `templates`, `typed-events`, `vault`, and `word-views`. The follow-up plan tracks the wider native frontend and changes to laws, lowering, refinement and verification. [Compiler reference](BOOTSTRAP.md) · [Original design](DESIGN.md) · [Follow-up plan](FOLLOWUP.md)

| Law inspection | What it prints |
| --- | --- |
| `tenet laws CONTRACT.tenet` | Original declarations reachable through the contract and sibling law file’s imports, including helper bodies, records, interfaces, errors, events and annotations. Contract methods appear by signature. |
| `tenet laws --core CONTRACT.tenet` | Each obligation’s kernel statement and the transitive types and bodies it reaches outside the SHA-256-pinned Base book. The source map identifies the original files. Inspection works before a proof is written. Add `-o claims.bendtt` to export the checked book. Each open claim has a separate type definition ending in `_7e_statement` and receives no proof. Projects outside the native frontend use Bun and the pinned Bend checkout. |

A structured invariant binds one state parameter and the contract’s ETH balance, spelled `balance: U256`. Transition `from` and `to` bind their own state parameters, and `for` introduces a universal with its stated quantity. A state projection such as `s.owed` uses the type of `s`. Imported declarations retain their qualified names.

## Proofs and EVM coverage

| Implementation | Checked behavior |
| --- | --- |
| Base source elaboration | Silk reads the original definitions of Empty, Unit, Bool, Cmp, Nat, Boolean and natural arithmetic, List, Maybe, Sigma, Pair, Exists, the indexed Word family, word arithmetic including carry and borrow, bitwise operations, shifts and comparisons. Every source project starts with an empty kernel book. Silk reads the staged Tenet library import graph and elaborates its declarations. Both kernels compare 76 elaborated definitions, including the equality lemmas, U32 operations and polymorphic list length, to the pinned source frontend. They also compare all 388 open definitions from the numeric, Boolean ABI, mapping, storage, ABI decoding, accounting arithmetic, division, shifts, checked-word operations, sparse accounts, mapping-sum proofs, bounded reply delivery, chain, observation, segment, and runtime operations. Both kernels check every declaration of the original chain, observation, segment, affine segment, and runtime modules, including their recursive templates. The pinned Base source also supplies reserved public names for the rest of Bend Base. [Source declarations](base/foundation.tenet) · [Equivalence check](tools/check-base-source.py) |
| Build trust report | Silk follows the types and bodies of deployed declarations, law statements and proofs through imports and specialized templates. The native frontend supplies checked terms. Projects that need the pinned Bend frontend supply its resolved graph to the same Silk check. [Parity cases](tools/check-trust.py) |
| [Binary arithmetic](base/numbers.bend) and [algebra](base/algebra.bend) | Canonical binary naturals, checked U256 addition with live fit evidence, a word-to-number bridge, binary addition commutativity and associativity, and concrete max-word boundaries |
| [Storage trie](base/storage.bend) and [sum theorem](base/sums.bend) | Sparse depth-indexed lookup, replacement and deletion. For any update, the new sum plus the old value equals the old sum plus the new value |
| [Binary subtraction and order](base/debits.bend), [cancellation](base/cancel.bend), and [vault accounting](base/accounts.bend) | Live subtraction evidence relates the EVM word result to unbounded binary arithmetic. Exact deposit and withdrawal totals and unchanged balances for other keys follow from the trie update theorem |
| [ABI word reader](base/abi.bend) | Big-endian decoding of an exact 32-byte value, with truncation and trailing-byte rejection |
| [Frame proofs](base/trace.bend) | Generic `Keeps` and `Moves` over bounded balances, typed replies, logs, and affine invariant evidence. `Frame.sound` proves the successful return postcondition and `moves_trace` proves the transition at every observed stretch, given admissible callback replies |
| [Nested-call proofs](base/chain.bend) and [deployment example](base/deployment.bend) | Given local contract proofs, `sound` and `deployed` establish the invariant and transient-state restoration at every reachable committed account. The execution model allows bounded gifts, reverted transactions and nested calls. The example proves a constructor sets a persistent bit that stays set across every valid finite batch |
| [Whole-trace invariants](base/observations.bend) | After deployment, the invariant holds at every selectable account, return, read-only observation, and debited callback state in any finite nested execution prefix, including a frame that later reverts |
| [Vault method proofs](base/vault.bend) and [byte ABI](base/vault_abi.bend) | Both checkers verify solvency, total liabilities, protection of other callers’ deposits, and coverage of outgoing payments for the Bend model. Its strict ABI handles selectors, address padding, indexed logs, panic and custom error data, and static calls |
| [Nested transition theorem](base/segments.bend) and [vault instantiation](base/vault_segments.bend) | For a shareable invariant, both vault transition laws hold at any selected return, foreign call, or read-only call in any nested execution after deployment. Each frame uses its own caller and calldata. A callback that commits starts a new stretch at the returned account. The operational premises contain no transition law |
| [Guard rule](base/guard.bend) and [flash loan](base/flash.bend) | A caller retains an affine guard across valid nested transactions. The loan model locks before paying, refuses reentry while locked, and proves that a successful continuation unlocks with the same reserves and at least the starting balance. The full one-wei repayment path and an underpayment rejection are checked |
| [Silk backend](src/evm.silk) and [interpreter](src/machine.silk) | Four-limb words, Ethereum Keccak-256, fixed-point label layout, creation code, stack and memory, persistent and transient storage, logs, nested callbacks and self-calls, and revert restoration. Nested frames share an instruction budget, inherit static restrictions, and preserve call-time observations even when a payment rolls back. The interpreter distinguishes unsupported instructions and host limits from EVM outcomes |
| [Hand-assembled vault](src/vault.silk) | The native interpreter checks the state visible at a payment. An independent Cancun VM checks deployment, deposits, withdrawals, indexed logs, strict calldata, mapping slots, custom errors, overflow, and rollback |

The original Vault proof discharges the constructor, forced-ETH, entry and two transition rules. The checked proof also exports `Laws.execution.observations`, `Laws.execution.stretches.only_you_withdraw` and `Laws.execution.stretches.pays_its_caller`. These theorems quantify over the actual deployment, nested calls and their selected observations. Run `tenet prove --verdict examples/vault/PROOF.tenet` to check the proof with both kernels. [Vault laws](examples/vault/LAWS.tenet) · [Proof](examples/vault/PROOF.tenet) · [Source clients](tools/fixtures/uniform-vault-observers.tenet)

CI replays 20 MCOPY cases and 52 signed transient-storage cases from the published Ethereum Cancun state tests. The native block runner must reproduce the published state root and logs hash, and charge the same gas as the independent execution specification. The transient-storage fixtures cover nested calls, static restrictions, reverts, transaction boundaries and high-volume writes. MCOPY also checks the state root with Silk’s recipient storage inserted into an independent transaction replay.

The [revision 7 design](DESIGN.md) describes a broader contract language. An entry can make several ordered `Tx.send` payments with events between them. Batch recipients, amounts, and event arguments may use entry arguments and captured locals. The runtime continues with the balance and storage returned by each recipient. A later refusal rolls back the whole entry. The [distributor example](examples/batch-payments) proves the payment and event order. An entry can also sequence typed calls, static queries, sends and raw replies. Each call captures its own arguments, reply type, and continuation. The [router example](examples/composed-calls) obtains a quote, tries a payment, records the result through another contract, and resumes with the returned storage. Interface arguments support U256, I256, Bool, Bytes32, Address, and dynamic Bytes. Results support the same types and Unit. A typed call validates the return length and rejects a Bool whose ABI word is greater than one. Raw replies require an immediate word-valued match. The reference guard theorem and source-built flash-loan example cover the single-call lending pattern.

The native build-time case runner accepts projected storage and a sequence of frames with explicit callers, value, block inputs, and foreign replies. It carries persistent storage and balance forward, clears transient storage at transaction boundaries, and restores both stores and incoming ETH on revert. Each result includes return or revert bytes, committed logs, and the state, balances, and logs visible at each external handoff. Nested callbacks record their own return data and exit state. The compiler compares those observations even when a parent later reverts.

`tenet replay FILE.json` executes the Cancun cases in an Ethereum GeneralStateTests fixture through the pinned Ethereum execution specification. It checks post-state roots, logs hashes and transaction acceptance, and reports gas used. `tenet execute TRANSITION.json` runs a Cancun block transition from an initial account allocation (`alloc`), block environment (`env`), and transactions (`txs`) in the Ethereum `t8n` JSON format. An optional `chainId` defaults to 1. It writes the final allocation, receipts, rejected transaction indexes, roots, gas and encoded body to stdout. For signed legacy, access-list, fee-market and blob transactions, Silk checks nonce, intrinsic gas, upfront fees and available balance, executes the message, caps the refund and settles the sender and beneficiary balances. At the start of the block, Silk runs the EIP-4788 system call against the preloaded beacon-roots contract. After the transactions, it applies withdrawals in order using the Gwei amounts from the consensus layer. The pinned Ethereum specification handles transaction decoding, signer recovery and trie/receipt encoding. Top-level deployment executes the signed transaction’s initcode in Silk, checks the runtime and bills code deposit. Blob transactions check versioned hashes, reserve the maximum total cost and pay the current blob base fee. Messages exceeding host resource limits use the specification runner. `tenet execute --native TRANSITION.json` requires native execution for block operations and every parsed transaction. The native frame interpreter supports all ten Cancun precompiles. Running `tenet frame CODE.bin INPUT.bin --gas N` returns JSON with the frame status, remaining gas, uncapped refund counter, and return data. It meters arithmetic, memory expansion and copying, warm and cold storage, logs, calls to empty accounts, nested calls back into the code account, and precompiles. The frame starts with an empty allocation around its code account. Use the block runner for signed transactions and block transitions. SHA-256, RIPEMD-160 and identity run in Silk. The other seven use the pinned specification as their cryptographic implementation. Provider or host-resource failures propagate separately from EVM call failure. `tenet frame CODE.bin INPUT.bin --output` runs a zero-context native frame and emits its return bytes.

Use `tenet frame --world FRAME.json` to execute one Cancun message against preloaded accounts in Silk. For example, this frame calls an existing account, stores 1 in slot 0 and returns 31 bytes of zeroes followed by 1.

```json
{
  "to": "0x100",
  "caller": "0x123",
  "gas": 100000,
  "alloc": {
    "0x100": {"code": "0x60015f555f545f5260205ff3"},
    "0x123": {"balance": "0x10", "nonce": "0x01", "storage": {}}
  }
}
```

Accounts accept `balance`, `nonce`, `code` and `storage`. Optional message fields are `caller`, `value`, `data`, `static`, `number`, `timestamp` and `chainId`. Numeric fields accept hexadecimal strings or unsigned JSON integers through 64 bits. The optional `blockHashes` array lists recent hashes from oldest to newest and ends at the parent. Reading a missing hash inside the 256-block window reports an incomplete environment. The gas limit applies to message execution. The frame transfers the entry value from the caller. Nested calls can execute preloaded contracts and contracts deployed by CREATE or CREATE2 during the message. The receipt includes code, nonces, balances, persistent and transient storage, logs and return bytes after commit or rollback. SELFDESTRUCT transfers the balance and deletes the account at transaction end only if it was created during the message. Each invocation starts a fresh transaction context for access warmth, refunds and transient storage.

### Reproduce the checks

```sh
export BENDTT="$(tenet verifier --install)"
python3 tools/check-proofs.py --bend "$TENET_BEND"
silk check
silk test --root src/tests.silk
python3 -m pip install py-evm==0.12.1b1 eth-abi==5.2.0 'eth-hash[pycryptodome]'
python3 -m venv /tmp/tenet-cancun
/tmp/tenet-cancun/bin/pip install ethereum-execution==2.20.0
export TENET_PYTHON=/tmp/tenet-cancun/bin/python
python3 tools/check-precompiles.py
python3 tools/check-frame-gas.py
python3 tools/check-frame-world.py
python3 tools/check-creation-state-tests.py
python3 tools/check-signed-transactions.py
python3 tools/check-state-tests.py
python3 tools/check-state-tests.py --transient
python3 tools/check-vault.py --compare-model --release
python3 tools/check-cli.py
```

The standalone checker accepts the original chain, transition and monad spikes with an empty executable search path. CI checks all 44, 23 and 20 named declarations respectively in the native and upstream exports and runs the released BendTT binary directly on each complete book. The DAO and double-payment proofs reach their open goals under eight and three binders respectively.

The native frontend requests external elaboration for the contravariant recursive datatype in the erased-evidence spike. The pinned Bend frontend accepts the source, then omits `cheat` and `main` during export. Silk and BendTT accept those partial bytes. A faithful whole-source kernel verdict remains unresolved. [Recorded source and export hashes](tools/fixtures/erased-verdict.json)

Run `tools/fuzz-kernels --tenet /path/to/tenet --bend "$TENET_BEND" --bendtt "$TENET_BENDTT"` to reproduce these measurements and the differential kernel gate. The harness checks each generated parent book first, then mutates quantities, live recursion, cases, references and proof terms. It reports accepted, rejected and resource-limited mutants separately per family, and fails on disagreement, unexpected verdicts, malformed input or a verifier crash. `--seed` and `--cases` select a reproducible corpus. Both checkers receive the same bytes. `tenet kernel --native BOOK.bendtt` runs the Silk check independently.
