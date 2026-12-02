# Tenet

Tenet is a proof language for EVM contracts. The Silk compiler builds Cancun contracts with typed views and entries, packed storage, records, nested mappings, events, external calls, invariants and transitions. It checks the project’s proofs with BendTT and validates the emitted Cancun bytecode for this fragment before publishing an artifact. The original vault builds with its four human-written laws. Both checkers verify those laws against the generated ABI entry and its payment continuations. Independent tests compare 16 executions of the 509-byte runtime to that entry, including the account visible during a payment.

## Try the compiler

Build Tenet with Silk `0.1.0-dev.109+17bfab96ada9`. The resulting executable can build word-views and stateless Bool, I256 and Bytes32 views offline on its own. Its native frontend handles word functions, polymorphic helpers, curried functions, local bindings, imports, dependent functions, existential witnesses, tuple types and values, equality laws with dependent rewrites, and data declarations with erased parameters and direct recursive fields. Functions can match a parameter exhaustively and recur on the fields of each constructor. Contract features beyond that subset use Bun `1.4.5` and the pinned Bend source frontend to elaborate the whole project. The native Silk kernel checks the resulting book in both cases. The Linux CI workflow includes the Silk download and archive digest. [Linux CI](.github/workflows/check.yml)

```sh
git clone https://github.com/bendlang/bend ../tenet-bend
git -C ../tenet-bend checkout 6180be5b21c4af6895395b27ad3cde026909364e
export TENET_BEND="$(cd ../tenet-bend && pwd)"
silk build
export PATH="$PWD/build/x86_64-unknown-linux-gnu/dev:$PATH"

tenet build --release examples/vault/PROOF.tenet -o /tmp/vault.json
tenet laws examples/word-views/math.tenet
tenet prove examples/word-views/PROOF.tenet -o /tmp/math.bendtt
tenet build examples/word-views/PROOF.tenet -o /tmp/math.json
```

From a project directory, `tenet build` defaults to `PROOF.tenet` and writes `tenet-artifact.json`. The JSON includes the Solidity ABI, storage layout, creation and runtime bytecode, fork, law-file and bytecode hashes, and verification status.

| Command | Kernels checking source proofs and bytecode comparisons | Artifact `manifest.kernels` |
| --- | --- | --- |
| `tenet build` | Native Silk | `["silk"]` |
| `tenet build --release` | Native Silk and the independent Lean-built BendTT verifier | `["silk", "lean-bendtt"]` |

Projects using the Bend source frontend also build offline once Bun and the pinned sources are installed. Release builds and `tenet prove --verdict` fetch a standalone BendTT executable on first use and verify its SHA-256 against the platform digest embedded in Tenet. Subsequent checks reuse the verified cache. For offline verification, set `TENET_BENDTT` to the absolute path of the matching release asset. The same digest check applies. Only maintainers rebuilding the verifier assets need a Lean installation. [Verifier binaries](https://github.com/julia-script/tenet/releases/tag/bendtt-6180be5-lean4.34.0) · [Pinned digests](runtime/verifiers.json)

The [word-views example](examples/word-views) has two methods. Its law relates `double(x)` to the transparent word addition in Bend Base. Changing the body to `x` makes the proof fail. An open proof, omitted law-file import, unsupported contract body, failed backend comparison, or failed release check stops the build before artifact publication.

The [helper example](examples/helpers) calls local and imported pure definitions from views and a storage update. Imported helpers are included in the proof snapshot and source hashes. Scalar views over arguments, storage fields, and frame inputs go through the flat word IR and its Cancun instruction selector. The kernel lowerer specializes a named definition at symbolic word arguments and reduces higher-order calls and local bindings. It checks the argument and result types and produces the same flat word IR used for instruction selection. U256 expressions support bitwise `and`, `or`, `xor`, and `not`. Unsigned shifts use `U256.shl(value, count)` and `U256.shr(value, count)`. Counts of 256 or larger return zero. U256 expressions accept decimal and hexadecimal literals through 2²⁵⁶ − 1. Word-valued views also accept an indented `if U256.lt(x, y)` or `if U256.eq(x, y)` with an `else` branch. In release mode both proof kernels compare the emitted bytecode to the original definition.

The [constructor example](examples/constructor) accepts ABI-encoded word arguments and ETH, then initializes persistent fields. The creation validator checks the appended argument length, the runtime copy, each store, and a universally quantified equality to the source initializer. Structured invariant proofs use that same initializer.

The bytes example hashes an ABI `Bytes` argument with `Tx.keccak(data)` and returns a Solidity `bytes32`. Its checked model implements Ethereum’s Keccak-f[1600] permutation, 136-byte rate and 0x01 padding suffix. The artifact validator checks which calldata slice the bytecode copies and passes to `KECCAK256`. [Bytes example](examples/bytes) · [Keccak model](base/keccak.tenet)

The [register example](examples/register) stores two words in consecutive Solidity slots. Its entry binds the original value, writes the new value, and then copies the saved value into the previous slot. A payable entry adds the call value to the register. Three universally quantified laws check these updates. Run `tenet build examples/register/PROOF.tenet -o /tmp/register.json` to build it.

The [checked-add example](examples/checked-add) uses `Tx.need(U256.check_fits(a, b), error)` to obtain the evidence for `U256.add(a, b, fits)`. It proves the unbounded sum on success and the overflow condition and error arguments on rejection. Division accepts a live proof that the divisor is at least one. The alternative `Tx.fit(a /? b)` reverts with the handoff’s arithmetic panic code `0x11` when the divisor is zero.

Entries can use nested or sequential `if`/`else` blocks to write storage. A condition can read a Bool or compare U256 values. Each arm sees the writes that precede it and can update different fields. The symbolic validator follows both jump targets, checks their common destination, and joins the resulting states before checking the remainder of the entry. Arms can update storage, including map entries, and emit events. The event history keeps source order across nested branches and preserves indexed topics and data. One arm can issue `Tx.send(to, value)`, a typed `Tx.call`, or a typed `Tx.ask`. An arm may bind a U256 or Address reply and use it in later statements in the same arm. Unit calls require empty return data. Its recipient sees the state and logs produced before the call. Common code following the branch reads the state and balance returned by the callback, or the current local state if the call was skipped. A prefix `Tx.need` guard can supply an arithmetic witness to either arm. [Conditional writes example](examples/conditional-writes)

The packed-fields example stores an `Address` and two `Bool` fields in one persistent slot. Its getters extract each field by byte offset, and its setters preserve neighboring fields and padding. Persistent and transient storage have separate slot numbering. The Cancun tests deploy the example alongside a Solidity 0.8.30 reference and compare layout metadata, return data and raw storage after each call. [Packed-fields example](examples/packed-fields)

The [deposits example](examples/deposits) accumulates ETH per caller in a Solidity-compatible `Map<Address, U256>`. Its source law quantifies over the entire prior map, caller and payment. The release validator checks the actual 64-byte Keccak preimage and every storage access against the transparent trie operations. As in the Solidity layout, the projection assumes distinct mapping locations and declaration slots do not collide. The law covers `Panic(0x11)` on arithmetic overflow and fixes the order and payload of the emitted events on success. The independent Cancun test funds two callers, interleaves deposits, checks the log topics and data, and reads both balances through the ABI and by storage key.

The allowances example declares `Map<Address, Map<Address, U256>>` and reads or writes an ordered pair with `self.allowances[owner][spender]`. Each address contributes a separate Solidity-compatible Keccak calculation. The checked model removes a row when its last value becomes zero. [Allowances example](examples/allowances)

Mapping declarations accept `Address`, `U256`, and `Bytes32` keys at every level, and require matching key expressions. Word and fixed-byte keys retain all 256 bits. The checked model uses each declared key’s trie width, and storage follows Solidity’s typed mapping layout and Keccak rule. [Word-key example](examples/word-keys) · [Three-level registry](examples/deep-maps)

Persistent storage supports named records with `U256`, `Address`, `Bool`, `Bytes32`, and `I256` members. Declare a record before the contract, as in `record Position{credits: U256, owner: Address, live: Bool}`, then declare a state field of type `Position` and access its members with `self.current.owner`. Each record starts on a slot boundary and its members use Solidity packing. The artifact lists member slots and byte offsets. Proofs can name the record constructor and quantify over entire record values. [Records example](examples/records)

Standalone persistent and transient fields also support all five scalar types. A `Bytes32` or `I256` field occupies a full slot and retains its source type in assignments, getters, constructors and laws. Use `Bytes32.from_word` or `I256.from_word` to store unsigned bits as a nominal value. The inverse `to_word` conversions expose the 256 bits, including the two’s-complement representation of a negative signed value. [Storage and record example](examples/nominal-storage) · [Transient restoration example](examples/nominal-transient)

The [vault release](examples/vault) records the hashes of all four original declarations in its manifest. The CI artifact `tenet-vault-cancun` contains its ABI, layout, creation and runtime bytecode, and source maps.

The [guarded flash loan](examples/flash-loan) uses transient storage to lock before a transfer, then checks the returned balance before unlocking. Both kernels prove that a committed loan covers its starting balance in unbounded arithmetic, a held lock refuses entry, and every successful frame restores the incoming lock value. The Cancun test checks repayment, the custom underpayment error and rollback.

Constructor arguments accept `U256`, `Address`, `Bool`, `I256`, and `Bytes32` in any order. Deployment validates each encoded address and boolean before initializing storage, including unused arguments. Assign scalar constructor arguments directly to fields and record members of the same type. Use `Bytes32.to_word`, `I256.to_word`, or `Bool.to_word` when initializing a `U256` field from one of those types. [Constructor example and laws](examples/typed-constructor)

Events and custom errors accept `U256`, `Address`, `Bool`, `I256`, and `Bytes32` fields. Event fields may be indexed, up to three per event. The payload uses canonical Solidity ABI words, including zero or one for booleans and two’s-complement bits for signed values. [Typed events and custom errors](examples/typed-events)

Public methods accept Solidity `bool` parameters as `Bool`, and views can return `Bool`. The decoder accepts exactly 0 and 1, including in signatures with dynamic byte strings. Use `True{}`, `False{}`, `U256.lt`, and `U256.eq` in expressions, and use a boolean as the condition of a view's `if` expression. `Bool.to_word(flag)` produces its unsigned ABI word. [Boolean example and laws](examples/bool)

Use `Tx.fit(a *? b)` to multiply with a Solidity arithmetic panic on overflow. For a custom error, bind `U256.MulFits(a,b)` with `Tx.need(U256.check_mul_fits(a,b), error)`, then pass that evidence to `U256.mul(a,b,fits)`. `U256.mul_wrap(a,b)` returns the low 256 bits. [Checked multiplication example](examples/multiplication)

A checked pure helper can construct a user-defined tagged value, pass it to another function, and match its constructor to compute a word. Helpers accept runtime Boolean choices alongside symbolic word fields. A word-returning view can pass a comparison directly to such a helper. The compiler verifies the bytecode for both constructor cases. [Tagged operation example](examples/tagged)

A transparent helper can deconstruct a 256-bit input word, move input bits to new positions, and fill other positions with constants. The compiler groups bits by shift distance and emits EVM shifts, masks and ORs. A structural proof covers every input word, including permutations that use several shifts. [Bit layout example](examples/bit-layout)

Public methods accept `Bytes32` parameters, and views can return `Bytes32`. Convert explicitly with `Bytes32.from_word(value)` and `Bytes32.to_word(value)`. The ABI uses Solidity `bytes32` with all 32 bytes inline, including in mixed signatures with dynamic byte strings. Laws can import the distinct proof type from `Tenet.Bytes32`. [Fixed-size bytes example](examples/bytes32)

Public methods accept Solidity ABI `int256` as `I256`, and views can return it. `I256.from_word` and `I256.to_word` preserve all 256 two’s-complement bits. `I256.lt(x,y)` and `I256.gt(x,y)` return a `Bool` that a view can return or branch on. Laws can import the signed type and its comparison functions from `Tenet.I256`. [Signed ordering example](examples/signed)

The [byte-string example](examples/bytes) accepts multiple Solidity ABI `bytes` arguments alongside scalar fields and returns a dynamic byte string. The decoder checks offsets, declared lengths, zero padding, and the exact end of the last tail.

A view can return `Tx.sha256(data)` as `Bytes32` or `Tx.identity(data)` as `Bytes` for a `Bytes` argument. These actions invoke Cancun precompiles 2 and 4 with the exact unpadded payload. Translation validation checks the static call, failure branch, ABI and returned bytes. The SHA-256 proof model implements the FIPS 180-4 padding, schedule and compression function. See the [precompile example](examples/precompiles).

The [byte-string interface example](examples/bytes-interface) sends dynamic arguments to a static query, decodes a byte-string reply, forwards it to another query, and then sends both replies in one call. The proof checks the first query’s encoded input. The Cancun tests inspect the calldata at all three callees and check rollback on malformed replies.

The [raw reply example](examples/raw-replies) uses `Tx.try_call` and `Tx.try_send`. A word-valued match must handle both `Good{data}` and `Bad{reason}`. A successful call with malformed output stays in the good arm. `Bytes.word_or` decodes an exact ABI word or returns a supplied fallback, and `Bytes.length` measures either payload. An unaffordable payment takes the bad arm before any foreign code runs.

The [interface example](examples/interfaces) defines the external contract’s argument and reply types. `Tx.ask` uses a static call and accepts view signatures. `Tx.call` forwards the specified payment. The compiler checks the selector, canonical word and address arguments, exact reply length and address padding. An unsuccessful call propagates its revert bytes. The example proves that the consumer stores the returned quote.

The [payment continuation example](examples/continuation) proves that a resumed entry adds a saved local to the count returned by the recipient. The independent Cancun test calls back into the contract and deposits one wei while the parent is suspended.

The [transient storage example](examples/transient) writes and restores a scratch word in a payable entry. Its step proof covers arbitrary incoming transient values. The compiler checks restoration even in projects that declare only plain laws. CI compares the persistent, mapping and transient layouts to Solidity 0.8.30.

The [frame-context example](examples/frame-context) reads the credited account balance, current address, caller, timestamp, block number, and chain ID from Cancun. Its release proof checks that a payable entry stores the balance visible during the call. A `payable receive():` handler accepts empty calldata and records the incoming value. Short or unknown selectors revert. Contracts without a receive handler reject plain transfers.

The [indicator example](examples/indicator) builds from a structured invariant and transition. Its proof covers the constructor, forced ETH, all ABI calls, and the state before and after each successful stretch. Changing the stored word from zero to one makes the release build fail.

During a build, declared `invariant` and `transition` predicates also run on concrete bytecode observations. Invariants cover creation, forced ETH, debited call and query handoffs, successful resumptions, and committed or rolled-back frame exits. Transitions cover each handoff and the final successful stretch, including callbacks. The checker uses the VM’s balance, call target, value and calldata. Each state witness must project to the observed persistent and transient slots. Equality and conjunction reduce in the kernel. Numeric bounds use an unbounded binary difference whose defining equality is checked. Quantified flags and small numeric and address samples exercise additional predicate arguments. An unsupported predicate or failing sample names the declaration and stops publication.

## Current language support

- `tenet laws CONTRACT.tenet` prints the contract’s state, transient fields, and method signatures alongside its sibling `LAWS.tenet`. It also works on the [vault from the handoff](examples/vault).
- `tenet prove` checks the proof with both the native and Lean-built kernels by default. Use `--check-only` for a native-only proof check or `--verdict` for an explicit two-kernel check. Both modes reject an export that omits a definition, including the handoff’s erased-evidence example. Exporting a `.bendtt` file requires a full verdict. All verdicts and builds parse the exported book into a native Silk term arena, check affinity and descending live calls, and type-check all 19 core forms using native substitution, weak-head reduction, and bidirectional checking. Verification modes that use both kernels replay the native serialization with the pinned official executable. `tenet kernel FILE.bendtt` checks an existing core book. The compiler stages the local import graph privately and uses the same snapshot for checking and export.
- `tenet build` supports one contract in the proof graph. A `state:` block declares U256 words, packed Address and Bool fields, named records, and nested mappings from Address, U256, or Bytes32 keys to U256. An explicit empty nonpayable constructor accepts a zero-argument call. Entries can read the incoming ETH with `Tx.value()`, bind local U256 values and assign multiple fields in order inside `do Tx<Contract, Unit>:`. Views can read fields and arguments. Before the first storage write or event, entries can bind checked sums and differences with `Tx.fit(a +? b)` and `Tx.fit(a -? b)`. A failed check reverts with the Solidity arithmetic panic. `Tx.need(U256.check_le(lo, hi), Error{...})` produces live evidence for `U256.sub(hi, lo, evidence)`. Its bounds refer to immutable words. The validator checks the comparison, the custom error selector and each encoded argument. Expressions support `U256.zero()`, `U256.one()`, or nested `add_wrap`, `sub_wrap`, and `mul_wrap` calls qualified with `U256`. Copyable binders use `+x`. The reference model exposes transparent definitions. For a stateful contract, the first argument is its state record. An entry returns the updated record. The checked definition receives the incoming call value for payable entries and the 160-bit caller for entries that read `Tx.caller()`, in that order. Address parameters and view results use `Word(160n)`. The dispatcher rejects nonzero address padding.
- Every build verifies the original proofs, runs the generated creation code, and executes ABI calls in the built-in EVM from several initial storage states. Concrete bytecode results become equality claims about the source definitions. The selected kernels check those claims before the compiler writes the artifact. The dispatcher checks calldata lengths and rejects ETH sent to nonpayable methods. A separate [translation validator](src/validator.silk) reads the creation and runtime bytes. It checks the constructor, address padding, mapping preimages, value guards, selectors, calldata lengths, branch destinations and the complete instruction stream. It symbolically executes each method and sends a universally quantified equality about its result or final storage and the checked source definition to BendTT. The manifest records `validated`, the supported fragment, and the comparison book hash. The package embeds the [map library](base/map_words.tenet) and its dependencies so builds use the same checked definitions from any working directory. `--release` also replays the comparison book with the independent verifier.
- The validator trusts its Cancun instruction decoding, symbolic semantics, ABI and layout conventions, and the pinned Bend checker. Out-of-gas executions may revert. Event declarations support up to three indexed word or address parameters and additional word-aligned data fields. The validator checks the actual LOG instruction, topic order, signature, memory payload, source event sequence, and static-call behavior. An entry can send ETH and continue with local bindings, persistent and transient storage, map updates, balance reads and events. The continuation receives the state and balance that the recipient returns. The validator checks the target, value, empty calldata, gas forwarding, revert-data propagation and the storage and logs visible at handoff. The validator uses fresh symbolic fields and balance at callback return. Each field can differ from the one visible before the transfer.

The artifact includes `sourceMap` for the executable constructor and `deployedSourceMap` for the runtime. Entries use the Solidity instruction-indexed format. Runtime method instructions map to their declaration and body in `sourceUris`, relative to the directory containing `PROOF.tenet`. Compiler-generated dispatch and construction use file index -1.

### Editor integration

Configure an LSP client for `*.tenet` with the command `tenet lsp` and stdio transport. The server reports syntax diagnostics on unsaved edits and supplies a document outline for contracts, entries, views, types and laws. It uses full-document synchronization and UTF-16 positions. Run `tenet prove FILE` for proof diagnostics.

A build rejects a public method, constructor or human law that reaches a foreign effect, a native axiom, or an `@unsafe` definition. `tenet build --allow-unsafe` permits a foreign declaration or axiom only when the pinned exporter supplies an opaque model and the selected kernels check the complete exported book. The foreign implementation does not execute during verification. The pinned exporter excludes reachable `@unsafe` definitions, including `def name?(...)`, and an unfilled law still fails. Both build flags can be combined as `tenet build --release --allow-unsafe`.

Each entry in `manifest.unsafe` gives the declaration's kind, source module and name, followed by the human laws whose statements or proof bodies depend on it. Module numbers index `sourceUris`, and `Base` identifies the pinned prelude. An empty law list identifies a dependency reached solely through other build roots. Source hashes cover the annotated source, including declarations outside those roots.

## Proofs and EVM coverage

| Implementation | Checked behavior |
| --- | --- |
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

The [original vault law file](examples/vault/LAWS.tenet) elaborates to five obligations. Its [proof](examples/vault/PROOF.tenet) discharges the constructor, forced-ETH, entry and two transition obligations. The arithmetic lemmas establish the unbounded meaning of the EVM overflow and underflow guards at any bit width. The word-map lemmas cover totals, deletion and preservation of other users’ balances. The [whole-trace theorem](base/affine_segments.bend) applies to affine invariants of kind `Type`. It derives independent proofs from copyable facts about finite executions. The [vault trace proof](examples/vault/TRACE.tenet) applies it to the generated vault entry with the caller and calldata of each nested frame.

CI also replays the 20 published MCOPY state tests from ethereum/tests v14.1. It replaces the recipient storage from an independent transaction replay with the complete output from the Silk frame and compares the resulting Cancun state root to the fixture.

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
export BENDTT="$(bun runtime/verifier.mjs --install)"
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
python3 tools/check-vault.py --compare-model --release
python3 tools/check-cli.py
```

The unmodified chain, transition, and monad spikes pass both proof checkers. The DAO and double-payment negative controls fail at `?at_the_call` and `?second_payment`. The erased-evidence spike passes the frontend check. At the pinned revision, `--verdict` reports `cheat` and `main` outside the exporter’s supported subset. CI checks both Tenet proof modes on all six spikes. It also sends a complete core encoding of the erased-evidence example independently to the native and Lean kernels. Both reject the definition of `cheat`. Run the original design gate separately with `python3 tools/check-proofs.py --bend "$TENET_BEND" --require-agreement`. It exits with status 1 on the erased-evidence fixture. The pinned kernel remains unchanged.
