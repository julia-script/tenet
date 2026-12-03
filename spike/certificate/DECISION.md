# S1 decision: trusted validator

M4 will implement a general symbolic validator and keep that validator on the manifest's trust list. The spike produces kernel-checked bytecode certificates for sequences of whole-slot writes. The interpreter reaches an unsupported instruction in each of the three complete target images, including on the successful paths. The 60-second whole-program certificate gate therefore has no passing result. M4 should keep the bytecode-mutation harness as a standing independent check.

## The uniform source term for M2 and S2

| Definition | Meaning |
| --- | --- |
| `F.Run<S>` | The public tree of an ABI invocation. `Over` carries state and ABI bytes, `Stop` carries revert bytes, and `Logged` appends an event without ending the stretch. `Yield` and `Ask` expose the account at handoff and the continuation. |
| `C.Tx(S,A)` | A typed action given the environment, state, balance including incoming value, and an `A -> S -> U256 -> F.Run<S>` continuation. Intermediate results have the action's own type. The public answer type is specialized to ABI bytes. `C.Tx.bind` composes actions without recursing under a continuation. |
| `U.step` | Selects an arm of the checked typed-call case tree. A `Nonpayable` arm rejects nonzero value before the action. A `Payable` arm accepts it. The ABI declaration determines this tag. |
| `U.entry` | Runs the checked ABI decoder on raw calldata. Unknown selectors or malformed arguments revert empty. A successful decode passes the typed call to `U.step`. A declared receive arm is part of the contract's decoder. |
| `U.run` | Executes the action and produces the exact tree used by `C.Valid`, `Keeps` and `Moves`. A public method's return and the constructor's arguments have their own ABI codecs. After a successful constructor, the creation-code obligation also checks the installed runtime. |

Reads continue with their current state and balance. A write or log in a static frame reverts. An unaffordable call produces an empty bad reply without entering the recipient. A nonzero payment in a static frame reverts before handoff. A static zero-value call or query continues with the original state and balance. A state-changing call continues from the recipient's returned account. The interaction semantics must also enforce inherited static restrictions on nested frames. Query/failed-child prefix observations and their admissibility are part of the separate chain-model review.

The call actions check **both** reply statuses against the inclusive 4,096-byte cap before raw observation or typed decoding. Oversize reverts the caller with empty bytes, preserving the actual child status in the call trace. A typed decoder may independently reject malformed success data. Bounded failure data bubbles through a strict call. A pending handoff has a continuation and no fabricated answer. [Uniform actions](../../base/uniform.bend) · [Boundary checks](uniform_checks.bend)

**Gas-forwarding boundary.** The present `F.Request{target,pay,input}` omits forwarded gas. `U.send` and the vault experiment use the available-gas CALL path. A WETH9 transfer forwards the 2,300 stipend; a fallback can observe the difference. The candidate refinement labels carry `Available` or `Stipend2300`. M2 owns preserving the chosen policy in the checked public request and its call observation. M4 owns the CALL lowering, including the zero-value case, and checking that label against actual EVM execution. S2 can prove account and reply facts over the shared tree; a stipend-specific claim requires this extra observation and the independent WETH fixture.

## Trusted simulation statement

For raw deployment and invocation, fix the checked initializer, ABI entry, creation image and deployed runtime. Quantify over related starting accounts, actual input and environmental data, admissible adversary schedules, and finite execution prefixes. A completed EVM prefix must reproduce every source observation: caller/environment, calldata and constructor arguments, storage (persistent and transient), balance, log payload and order, call mode, target, payment, reply, return/revert bytes, and the runtime installed at creation. Compare the account at each handoff as well as at completion. Source projection is extensional over all physical slots, including unchanged unrelated cells and packed padding. Extra writes to a raw slot cannot disappear merely because a source test did not name it.

The extra allowance is an actual EVM out-of-gas or stack-limit revert. It must agree through the observed prefix and restore the pre-entry state, balance and committed logs with empty return data. Host limits, unknown semantics and ordinary contract errors cannot use this allowance. The reply cap is a source action, including on the `entry` path.

The layout premise ranges over logical paths actually touched in that prefix. For distinct logical fields in the same account and storage class, their **final slot and mask** must be disjoint. A mapping-to-record uses its derived slot **plus the member offset**. A derived slot can overlap a plain field. Disjoint bit ranges inside a packed slot are valid. The premise makes no assertion about Keccak on all possible inputs. The spike checks the concrete slot for `deposits[0x2a]` at declaration slot 1 against the transparent Keccak implementation.

`AllRuns` gives the candidate quantifier structure. Its source/VM runners, ABI/layout, prefix/path extraction, admissibility and exception classification must be fixed independently of any generated proof; abstract parameters alone establish no target theorem. One checked negative forbids a finished VM trace from omitting even a single source return. [Candidate statement](refinement.bend) · [Premise checks](refinement_checks.bend) · [Concrete mapping projection](projection_checks.bend)

## What ran

| Target | Runtime or creation image | Checked source and independent Cancun evidence |
| --- | ---: | --- |
| Vault `withdraw(uint256)` | 268 bytes | Raw selector and exact ABI word, trie update, typed insufficient-credit error, arithmetic-underflow panic, payment, continuation event. A checked `C.Valid` witness starts with credit and balance 2. The same caller reenters to withdraw a second unit. Cancun observes owed, mapped credit and balance as (1,1,1) and then (0,0,0), both successful child payments, two correctly encoded logs, and final recipient balance 2. Bounded/oversized successful and reverting replies exercise rollback. |
| Payable `examples/constructor` | 132 bytes before arguments, including the deployed `read()` runtime | Six actions: set first and second from start, overwrite second with end, set mask, read incoming value, set paid. Prefunding 4, value 5 and arguments (3,7) produce balance 9 and slots (3,7,5,MAX). Malformed/trailing arguments fail. Cancun executes creation, checks installed runtime bytes, and calls the view. |
| `sum(bytes)` | 130 bytes | Decode a canonical dynamic argument and run a loop bounded at 4 octets. A two-octet input sums to 259, four maximum octets sum to 1020, and excess length reverts. Cancun also checks dirty padding, wrong offset/selector, truncated or trailing calldata and nonpayability. |

The measured books for these targets prove source properties. The Cancun executions are independent concrete observations, and the assembled images are written rules for the corresponding actions. A kernel proof connecting those complete images to the three terms is still missing. The vault's non-vacuity evidence joins the source and Cancun sides at concrete values; the complete EVM reentrant run itself has no kernel proof. [Source terms](targets.bend) · [Lowering experiment](lowering.py) · [Cancun checks](cancun.py)

## Certificate gate

The step-indexed interpreter decodes raw bytes for STOP, PUSH0, PUSH1, CALLVALUE and SSTORE. With sufficient stack space and no static restriction the generator builds a proof from the applicable instruction lemmas and one composition lemma (`follow`). The final proposition compares the executing machine to `U.run` of the typed source action. The harness rereads the emitted binary and binds its actual bytes in a separate kernel equality. The frozen generator at `08ed5cc` also handles the later three-write input in `holdout.json`, including an overwrite of the same slot. For a concrete one-wei payment a checked proof converts the proposition for a dropped SSTORE to `Empty` by distinguishing the low bit of the observed slot. Both original and mutated bytecode halt successfully. [Interpreter](opcodes.bend) · [Generator](generate.py) · [Holdout](holdout.json)

A Linux x86-64 sample measured 0.672 s for the one-write certificate and 0.500 s for the three-write certificate (0.167 s per write). The local source-check books for the constructor, bounded loop and vault took 1.204 s, 2.328 s and 1.136 s respectively in the Lean-built kernel. Each invocation checks the entire exported book; these figures include startup and dependency checking. CI prints fresh per-book times and per-write averages. A per-action cost for a *full-target refinement proof* is unavailable for all three targets.

The coverage command disassembles the actual images and records every missing opcode by target. All three reach unsupported PUSH2 in two steps with a 1,024-item stack allowance; each resulting `Unknown` is checked by both kernels. Supporting larger pushes alone would still leave comparisons, jumps, memory and ABI/return operations, creation CODECOPY/CODESIZE, the vault's Keccak, SLOAD, CALL, return-data and LOG2 boundaries, and the dynamic byte loop without compositional proofs. The constructor's embedded runtime and jump operands are bound to the complete image.

M4 also owes action rules outside these targets: queries and nested static observations, transient state, packed fields and record layouts, other ABI return shapes, precompiles, target-specific gas forwarding (including WETH9's stipend), and the additional actions in the frozen S2 contracts. The M4 manifest must identify its actual validator and the gas/stack and layout premises. Existing artifacts retain the pre-migration backend metadata.

With the pinned Bend checkout, Bun, py-evm and eth-abi installed:

```sh
python tools/check-certificate-spike.py --bend /path/to/bend --tenet /absolute/path/to/tenet
python spike/certificate/cancun.py
```
