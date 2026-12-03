# Tenet: plan after PR #2

Revision 6. Revision 5 passed the fifth round of council review (9, 9, 9, all ready); this
adds the wording and gate edits that round asked for. Written against `julia-script/tenet` at
`cbff6f4` (PR #2 merged, 2026-12-02). `DESIGN.md` stays the description of the language. This
file says what to build next and in what order.

## 1. Where it stands

Measured on `main` at `cbff6f4`, Apple silicon, Silk `0.1.0-dev.109`.

| Fact | Value |
| --- | --- |
| Compiler | 24,746 lines of Silk in 60 files; `silk check`, `silk build` and 21 tests pass |
| Vault of `DESIGN.md` section 2 | Builds with an empty `PATH`. 517-byte runtime, manifest `kernels: ["silk"]`. Takes about 70 s, of which about 63 s is proof checking |
| Examples that build with an empty `PATH` | 10 of 48. The other 38 stop at `set TENET_BEND`: they need Bun and Bend's TypeScript frontend. So do all six `spike/*.bend` files |
| `--release` with an empty `PATH` | Fails. The second kernel is launched through Bun (`src/prover.silk:645`, `runtime/verifier.mjs`) |
| Examples with `invariant` or `transition` laws | 3 of 48 (`vault`, `indicator`, `guarded-init`). The other 45 state each law as an equation against names the compiler generates; 13 law files name the generated shapes themselves |
| What an entry elaborates to | Text written by `src/views.silk` and `src/chain_model.silk`, in one of eight result shapes (`Checked`, `Emitted`, `Payment`, `Continued`, ...). The shape depends on the statements |
| Backend | `views.silk` (4,754 lines) recognizes source shapes and emits bytecode. `src/validator.silk` matches that emitter's byte sequences and takes its `Method` records as input. `src/artifact.silk:1475` names 23 `validationScope` fragments |
| Review | No independent review of either pull request. CI does hold negative controls (corrupted proofs, open goals) |
| Largest contract | A 210-line router (`examples/conditional-writes`). Nothing of the kind people deploy |

Three results from review, each reproduced:

- **A law that reads as false is accepted.** In `examples/vault/LAWS.tenet`, change
  `for balance: U256` to `for x: U256` and the body to `U256.LE(s.owed, x)`. It reads "owed
  is at most every number". The build passes, with the proof untouched: `src/laws.silk:278`
  takes the first `for` of type `U256` as the contract's balance, whatever it is called.
- **The pay-before-update vault is refused for the wrong reason.** Moving `Tx.send` above the
  two writes changes the shape of the generated model, and the old proof stops fitting:
  `expected V.Checked, observed (returned: V.Vault) -> …`. Nothing here shows that the bug is
  unprovable in the compiler as built. `spike/dao.bend` still shows it for the design.
- **A proof breaks when no law does.** Swapping `old +? pay` to `pay +? old` in the vault, or
  the two arguments of an error no law mentions, fails the build. A failing proof is not
  evidence that a law caught anything.

What works against the goal:

1. **No independent review**, and the results above came from two days of it.
2. **Entries have no uniform meaning.** Everything that follows needs one.
3. **There are two of everything.** Two frontends, two ways to state a law, two backends.
4. **No contract anyone would deploy has been written in it.**

## 2. Where it ends

A person writes a contract of the size and kind people deploy, and its laws, in files they can
read. An AI writes the proofs. Then:

```sh
tenet build --release        # one install; no Bun, no Bend checkout, no Lean
```

either prints the first failing obligation in terms of the source, or writes creation and
runtime bytecode whose correctness rests on a list printed in the manifest.

| Property | Today |
| --- | --- |
| Every entry elaborates to the design's `Tx` term, whatever its statements | Eight shapes, written as text |
| One frontend, in Silk. Diagnostics name `.tenet` files and source terms | 10 of 48 examples; errors name `module0.bend` |
| One law language, in which a law reads as what is proven | 3 of 48 examples; the `for` hole above |
| Every structured law is proven over whole executions, automatically | By hand, for the vault |
| One backend, reading only the checked book | Shape recognition |
| The deployed contract, from creation code on, refines the checked book | Per-method checks tied to the emitter |
| The trust list is small, written down, and attacked | Not attacked |

What stays trusted at the end, and is therefore what M1 attacks: the kernels; the elaboration
of laws and of the declarations they name; the Base theorems' statements and the chain model;
the storage layout and ABI projection, with its Keccak premise; the refinement statement; and
whichever of the validator or the kernel-level EVM definition S1 leaves in place. The bodies
of entries are not on the list: laws are proven of the checked term, and the bytecode is
checked against the checked term.

## 3. Decisions taken as made

`DESIGN.md` section 8 left five decisions open. The code took the recommended side of the
first four, and this plan treats them as settled; say so if one is wrong.

1. Bend's kernel, unchanged.
2. Bend's syntax.
3. Reentrancy by invariant, no built-in lock.
4. Solidity's storage layout and ABI, exactly.

The fifth asked what a build without translation validation may be used for. The code went
further than the recommendation: every build validates its bytecode, and `--release` adds the
second kernel. That stands. S1 decides whether "validates" comes to mean a kernel-checked
certificate.

## 4. The work

Ordered by what depends on what, and by which assumption is most likely to be wrong. Each
part has a gate: a command with an expected result, run in CI.

Two rules hold throughout:

- **Holes.** A hole in a part that survives is fixed at once. A hole in a part that a later
  milestone replaces is checked in as an expected-failure case, owned by that milestone,
  whose gate includes it passing.
- **Kills.** A law catches a wrong contract only when there is a kernel-checked refutation:
  a term of type `Statement(instance) -> Empty`, where `instance` is a concrete state, call
  and replies. A proof that merely stops checking counts as nothing. A law whose form admits
  no such term is reported as unkillable and listed as a limit.

### M1. Attack what will survive (starts now)

Each attack leaves a harness. M1 is done when each harness runs in CI and every finding is
fixed or owned under the hole rule.

| Attack | Harness | Gate |
| --- | --- | --- |
| The two kernels disagree | `tools/fuzz-kernels`. Books come from a generator of well-typed terms and from mutants of checked books in named families (affinity and quantity, live recursion, dropped case, retargeted reference, swapped proof terms). Kernels run in batches | No disagreement. Per family the report counts books accepted by both, rejected by both, and stopped by a resource limit; a family fails with no rejected book, or with no accepted book where it can produce one (a dropped case never can). The same run settles `spike/erased.bend`: its faithful elaboration is given to both kernels and the verdict recorded. Today Bend's frontend accepts it, and the hand-encoded `tools/fixtures/erased-complete.bendtt` is rejected, which is an effect of that encoding: with it corrected, the Silk kernel accepts. The two CI assertions on the fixture (`tools/check-proofs.py:79`, `tools/check-cli.py:2848`) are replaced by the recorded verdict |
| A law means less than it reads | `tenet laws --core` prints each obligation's kernel statement and every definition it reaches outside a hash-pinned Base. Snapshots for the three structured examples. Adversarial law files: any binder name, a field name equal to a local name (`src/laws.silk:143` rewrites every `x.f`), a shadowed alias | Each adversarial file is captured as a case. A reviewer has read the vault's statements against `LAWS.tenet` |
| `tenet laws` hides what a law depends on | It prints every declaration a law can name or that changes a law's meaning, following imports: errors, events, records, interfaces, helper and `@unsafe` definitions. Today it omits the vault's `error` and both `event`s | Snapshot per structured example |
| The Base theorems prove less than their names say | A written review of `sound`, `deployed`, `base/observations.bend`, the trace theorems in `base/segments.bend` and `base/affine_segments.bend`, `base/runtime.tenet`, and the guard rule in `base/guard.bend`: what each assumes about the adversary, in plain words beside the formal statement. Named question: neither `Focus` nor `Point` has a case for a frame of this contract entered during an `Ask` | Three reviewers each try to write a run the premises exclude and the EVM allows. Each one found becomes a failing spike, as `spike/dao.bend` is. For the guard rule the review records what is missing: today `G.back` is proven over a standalone batch and is not connected to `Keeps` or `Moves`, which hand a continuation only the invariant and the transient equality. S2 owns the rule from there, so this row is done first |
| The validator accepts wrong bytecode | `tools/mutate-bytecode`, for creation code and runtime: one changed instruction or operand, kept when py-evm shows different behaviour on some input. Classes include a constructor that stores a wrong value and a dispatcher that routes one selector to another entry | Kept and rejected mutants are reported per class; a class with no kept mutant fails. Mutants py-evm cannot tell apart are counted per class, not dropped. Survivors are owned by M4, and the harness is parked from M2 until M4, while there is no bytecode. It does not depend on how the validator works |
| Something is assumed that nobody listed | Reachability, in Silk, to every unfilled law, `@unsafe` definition, axiom, `@spec` definition and foreign import, starting from the deployed declarations (entries, initializer, views) and from law statements and proofs. A template parameter marked `opaque` is not an axiom | Same answers as `runtime/trust.mjs` on its cases, before that file is deleted: refused by default, attributed per law under `--allow-unsafe`; a `@spec` definition reachable from deployed code is refused under either. Today the native path writes `[]` without looking (`src/prover.silk:389`) |

### S1. Spike: can refinement be a kernel-checked certificate? (starts now)

`DESIGN.md` section 6 ends at translation validation as refinement from the checked book.
The strongest form: EVM semantics is a definition in the kernel calculus, and the compiler
emits a proof that the bytecode refines the entry's term. The validator can then be wrong
without being unsound.

The statement is a simulation, not an equality, and it is itself trusted:

- state is related through the storage projection (tries on one side, Keccak slots on the
  other). Its premise is that the storage locations derived for distinct logical fields do
  not overlap, over the locations an execution prefix touches. Distinct hashes are not
  enough: a record's members sit at `hash + offset` (`src/projection.silk:159`), and a hashed
  slot can meet a scalar one. Injectivity of Keccak over all inputs is false by counting and
  must not be assumed;
- the bytecode may also revert for gas or stack depth, and for nothing else. The 4,096-byte
  bound on a reply is inside the call-out actions of `Tx`, not slack in this statement, so a
  law that says an entry does not revert is true on chain up to gas and stack. The manifest
  says so;
- it covers the creation code with its arguments and the initial storage, the dispatcher from
  raw calldata, and every call boundary with the state visible there.

Spike, in Bend, on hand-written terms of the uniform form, against a step-indexed interpreter
for the opcodes used. Each target's bytecode is derived from its term by written rules, one
per action of `Tx`, so the spike also shows the term can be lowered. The uniform term is
`DESIGN.md` section 4's, as S1 amends it: S1 writes down `Run`, `Tx`, `step` and `entry`
(the design's `Run<S, A>` with `Emit` and `base/trace.bend`'s `Run<S>` with `Logged` differ
today), and that is what S2 re-checks against and M2 implements. S1 also lists the actions its targets did not use
(queries, transient storage, packed fields); M4 owes their rules and lemmas.

- the vault's `withdraw` from raw calldata: selector match, a map read and write, a revert
  with a typed error, a `Yield` and its continuation;
- the payable constructor of `examples/constructor`, which takes arguments and writes state;
- one entry with a dynamic `Bytes` argument and a bounded loop.

The outcome is "certificate" only if all of these hold:

- each proof is assembled from a fixed set of lemmas, one per primitive, and one composition
  theorem. To make that a command and not a reading, the bytecode and the proofs come out of
  a throwaway generator given the term and the rules, run in CI, and the generator also
  handles one more term written after it is frozen;
- the three proofs check in under 60 s in the Lean-built kernel on the CI runner, with the
  time reported per lowered action so that M4 can set a budget for a whole contract. The
  Silk kernel is held to the same bound in M2's gate;
- the statement is not vacuous: for one concrete reentrant run accepted by `C.Valid`, there
  is a checked EVM execution that does not revert and whose projected storage matches; and
  for one wrong bytecode (a dropped `SSTORE`) the statement has a checked refutation.

Otherwise the outcome is "trusted validator": M4 writes a general symbolic validator, the
manifest says so, and the M1 mutation harness is the standing defence. Either way the outcome
is written into this plan before M4 is designed.

**Recorded S1 outcome — trusted validator.** The fixed primitive and composition lemmas certified whole-slot writes and a new held-out term. Each complete target reached an unsupported opcode, so the three complete simulation certificates did not meet the gate. The native and independent checkers verified the source targets, and independent Cancun executions covered nested withdrawal, payable construction and bounded dynamic bytes. M4 owns a general symbolic validator for creation, dispatch and all call boundaries, the mutation gate, and an explicit trust entry in the manifest. The execution-prefix premise covers overlapping record offsets and scalar slots. M2 and M4 must also retain WETH’s stipend policy. [Experiment and timings](https://github.com/julia-script/tenet/blob/d9e691ecc2e15ea7019f2fb7c455afc33d4d9246/spike/certificate/DECISION.md)

### S2. Spike: the law language (starts now)

The design test is the ERC-20, WETH and pair contracts of M5, written before any compiler
work: for each, the contract source and its `LAWS.tenet`, against a pinned revision of its
outside test suite, with the list of that suite's tests that are excluded and why. Nothing
parses them yet. The law form is chosen by what the law files need to say. The sources are
the inventory of what M2 must elaborate and M4 must lower.

What they need, and `invariant` and `transition` cannot say today:

- the entry called, its arguments, the value sent, and whether the frame is read-only;
- laws for a `view` (which may read the balance: WETH's `totalSupply()`), for `receive`
  (WETH's deposit), and for `init` (the token's owner, the pair's two tokens);
- the returned data and the events, in order. `Moves` drops both (`base/trace.bend:84`, `:86`);
- when an entry reverts and with which error, as closed and ordered cases, and that it does
  not revert otherwise, given the invariant. A contract whose entries always revert satisfies
  every law that speaks only of success. OpenZeppelin's `transfer` refuses the zero address
  before it looks at the balance; value sent to a non-payable entry and a write in a
  read-only frame revert with no data;
- for an entry that calls out, laws per stretch, telling the first stretch from a later one
  and seeing the replies so far, not only the last. The pair reads two foreign balances in
  two stretches and then stores both. A whole-call statement such as "the balance falls by
  `amount`" is false under reentry, since the caller can deposit during the callback, and so
  is "reverts exactly when" for a stretch that resumes on a state someone else chose. WETH's
  `withdraw` is the named test;
- the contract's balance, named. In an `invariant`, every `for` is a real quantifier.

Candidates, to be spiked in Bend against `base/trace.bend` and `base/segments.bend`:

- **A.** Stretch laws scoped to one entry. A stretch knows how it began (the call, or a
  reply) and how it ended (returned data, a revert with its error, a call out, a query), and
  carries its events. This re-proves `trace`, `segments` and `affine_segments`.
- **B.** `law` equations over the entry's `Run` for what one call computes, with the model
  interface in Base and the same for every contract, and `transition` kept for what holds
  across calls.

Neither is design until a spike checks it and the three files are written in it. One law that
must be sayable, in candidate A's spelling. Nothing parses this, and `ensures`, `ends` and
`Abi.bool` are placeholder names:

```python
# LAW: when approve returns, it has set the allowance, answered true, and logged it
ensures T.Token.approve(spender, amount):
  from a: T.Token
  to   b: T.Token
  ends r: Returned
  ({Map.at(Map.at(b.allowances, ctx.caller), spender) == amount : U256}
  & {r.data == Abi.bool(True{}) : Bytes}
  & {r.logs == Con{T.Approval{ctx.caller, spender, amount}, Nil{}} : List<Log>})
```

Facts the files must respect: OpenZeppelin leaves an allowance of `2^256 - 1` unchanged on
`transferFrom`, and a self-transfer changes no balance. WETH9's `totalSupply()` returns the
ETH held, which forced ETH raises, so its law is "the sum of balances is at most the ETH
held", not equality with the supply. A pair cannot promise anything about what a foreign
token reports later, so its laws speak of the values observed at each successful update.

**The lock rule is an S2 output.** The pair holds a lock across its calls out, and its
continuation needs the reserves it stored before the call. S2 spikes a guard rule that is
part of `Keeps` and `Moves`, starting from `base/guard.bend` and M1's review of it. Three
earlier wordings were broken in review, so an example is not enough: it stays a candidate
until the soundness theorems are proven again with it. If no sound rule is found, this plan is revised before
M2: decision 3 would then not cover the contracts people deploy.

Gate:

- three contract sources, three law files, three exclusion lists;
- a checked spike of the chosen form, over the term S1 wrote down, on:
  - ERC-20 `transfer`, with its ordered revert cases and "does not revert otherwise" proven,
    and a version with two checks swapped refuted;
  - one view law that reads the balance;
  - WETH `withdraw`;
  - a pair fragment that makes two queries and then stores both answers: the correct update
    is proven, and an update that stores the second answer in both places is refuted;
- the lock rule: `C.sound` and the observation and trace theorems proven again for `Keeps`
  and `Moves` carrying the guard, with `C.Valid` as M1 leaves it and not weakened by the
  rule; a fragment that holds the lock across a state-changing call and whose continuation
  uses the reserve it saved, proven through them; and, for a version in which a reentrant
  entry can change that reserve, a kernel-checked refutation of its obligation;
- one failed attempt by each of two reviewers to state something false that a spike accepts.

**Recorded S2 decision.** Entry-scoped stretch laws (candidate A) and the guarded rule passed the nine-book, two-kernel spike. The proofs carry prior replies and ordered events, observe static child frames, and protect reserves across the call boundary. WETH's actual 2300-gas policy is recorded in the outside suite and remains an M2/M4 requirement. The outside suites passed against their reference contracts. M5 still owes the runs against compiled Tenet contracts. [Checked decision and limitations](https://github.com/julia-script/tenet/blob/d11587d46050f12609b1594577106d396accc8b3/spike/laws/README.md)

### M2. One frontend, one meaning for an entry

- **Uniform elaboration.** A `contract` elaborates to the `Tx`, `step` and `entry` that S1
  wrote down, for any body in the subset. `views.silk` and `chain_model.silk`
  write no model text.
- **Anchored.** Before the emitter goes, the outcomes of today's bytecode under py-evm are
  recorded for every project: input, state before, and what happened, for deployments as well
  as calls. The cases are today's generated model cases and CI fixtures, and reach every way
  each entry's run can end. A feature today's emitter cannot compile is anchored instead on a
  Solidity 0.8.30 contract of the same interface, run under py-evm. Under kernel evaluation
  the checked initializer must reproduce the deployments, starting from empty storage, and
  `entry` the calls. The 4,096-byte reply bound is inside the call-out actions of `Tx`, so
  an entry, `step` and `entry` all carry it.
- **No bytecode from here until M4.** The emitter and validator are tied to the eight shapes
  and stop working when the shapes go. `tenet build` refuses, saying so. Keeping the old path
  alive beside the new term would be work that M4 deletes.
- **Native throughout.** Every project and every `spike/*.bend` file elaborates in Silk. Base
  is Tenet source; the checked-in generated books (`base/kernel/*.bendtt`, 1.7 MB) go. The
  rewrite of Tenet into Bend text in `src/prover.silk`, `runtime/trust.mjs` and the Bend
  checkout variable are deleted.
- **Structured laws only, for now.** The invariants and transitions of the three structured
  examples are proven against the uniform term. `guarded-init` also has two equations over
  the generated `initial_args` and `error_bytes`; they are restated over `init`. An invariant
  takes exactly its state and `balance: U256`; any other binder is refused until M3 gives
  quantifiers a spelling, which closes the `for x: U256` hole. The other 45 law files are
  rewritten once, in M3.
- **The second kernel is started by Tenet.** Fetching, hash check and launch of the pinned
  `bendtt` binary move from `runtime/verifier.mjs` into Silk.
- **Examples become a feature suite**, one project per feature, with duplicates that differ
  only in source shape removed. The features: scalar types (U256, I256, Bool, Address,
  Bytes32); packed fields and records; maps (address, word and signed keys, nested, record
  values); transient storage; checked, proven and wrapping arithmetic; branches; events;
  errors and guards; constructors (arguments, value, guard, events); payable and `receive`;
  frame context; views and typed results; dynamic bytes and Keccak; helpers, imports,
  templates and tagged data; sends, typed calls, queries, raw replies, continuations,
  batches; precompile calls; invariants and transitions. To these are added what the S2
  sources use and nothing has today, one project each: `Error(string)` reverts and ABI
  strings, bounded loops, entries that return several values, packed integer fields of
  other widths (`uint112`, `uint32`), a call that passes `bytes` to a callback, and a token
  call that accepts an empty reply.
- **Diagnostics come from Tenet.** Target, for the vault with the payment moved first:

```
examples/vault/vault.tenet:36: withdraw breaks invariant solvent at the call out
  need  U256.LE(s.owed, U256.sub(balance, amount))
  have  solvent : U256.LE(s.owed, balance)
        can     : U256.LE(amount, balance)
  in    PROOF.tenet:176, Laws.Vault.step, case withdraw
```

  Terms print within a size budget, and a trie type prints as `Map<Address, U256>`.
  A reserved name is reported at its source line (`contract Pair:` today fails inside Bend).
- **Check time.** The standalone native vault proof took 50.593 s cold on the measured
  Linux x86-64 runner. Weak-head reduction appeared in 97.5% of externally sampled stacks.
  Reusing the result for the same immutable open term and evaluation mode reduced the check to
  1.594 s. Linux and macOS CI enforce a **5.0 s median wall-clock budget** over three separate
  processes, each with fresh HOME and TMPDIR, empty PATH, and a successful verdict. Each process
  checks every declaration. The compiler retains no result between runs.
  [Measurement and reproduction](tools/profiles/vault-proof.md)

Gate, on Linux and macOS, with an absolute path to `tenet`, an empty `PATH`, a fresh `HOME`:

- every project elaborates, and its initializer and `entry` reproduce the recorded outcomes;
- `tenet prove --check-only` passes for the three structured examples, and
  `tenet prove --verdict` passes for them with the network off and `TENET_BENDTT` set, and
  the log shows the second kernel ran;
- every spike gives its expected verdict: the two failing ones their open goals, and
  `erased.bend` the verdict M1 recorded;
- if S1's outcome was "certificate": its proofs check in the Silk kernel within S1's bound;
- the pay-first vault has a hand-written, kernel-checked refutation of `Laws.Vault.step` at
  `owed = balance = amount = 1`, and the diagnostic above;
- the `for x: U256` law file is refused;
- `grep -rw TENET_BEND src` finds nothing, and `views.silk` contains no model text;
- the vault checks within the budget.

### M3. One law language, and its theorems

Built in the form S2 chose.

- A law file names the contract's declarations and Base, never a generated definition.
- Binders bind by what they are, not by position or type; the M1 law cases pass.
- The suite and the vault are rewritten in it. What cannot be said is listed in `DESIGN.md`
  as a limit.
- **Whole-execution theorems are generated.** `examples/vault/TRACE.tenet` instantiates two
  families by hand: the invariant at every point `base/observations.bend` can select, and
  each transition at every stretch of every nested frame. The compiler emits and checks both
  for every contract with structured laws, in the theory as M1 and S2 leave it. The manifest
  prints each theorem's statement and premises (`C.Valid`, the bound on gifts), not a flag.
- **Locks.** The rule S2 checked is built in: a locked contract gets the same theorems, and
  `examples/flash-loan` is rewritten on it. `base/flash.bend`'s separate `Outcome` goes.
- **A refuter.** Given a contract and a law, search small instances and emit the refutation
  term the Kills rule asks for: kernel evaluation of the checked initializer from empty
  storage for a law about deployment, and of `entry` over states, calls and replies for the
  rest. The source-mutation gate runs on it.
- `tenet prove --json` gives a proving agent each obligation, goal, hypotheses and span, now
  that obligations have their final shape.

Gate:

- the compiler rejects a `LAWS.tenet` that names a generated definition;
- for `examples/constructor`, the generated theorem binds that contract's own initializer:
  the same statement with the generic `RT.init` in its place fails to check. No project has
  a hand-written trace file;
- **source mutation.** For each project, seeded mutants of the contract (a dropped write,
  swapped operands, a removed guard, a changed event argument, a changed return, a payment
  moved earlier, a write dropped from the constructor). The report lists, per mutant, the law it falsifies and the counter-example,
  or "survivor". A survivor is either shown to behave the same on every input, or a law is
  added and the refuter then produces its refutation. Mutants whose proofs merely break are reported separately and count as survivors;
- the generated theorems of the vault check within a budget set as in M2.

### M4. One backend

- `lower` reads the checked book and the layout and ABI declarations, and nothing else. A
  term outside the deployable calculus is refused with a source location; nothing falls back
  to another path.
- The deployable calculus is what the suite and the three S2 sources use, lowered by one
  written rule per action: S1's, and new ones for the actions S1 listed as not covered.
- Refinement is checked against the same book the laws were proven in, in the form S1 chose,
  for the creation code and the runtime together: constructor arguments, initial storage, the
  dispatcher as a whole against `entry`, and each call boundary.
- `views.silk`'s emitter, the emitter-shaped `validator.silk`, the hand-assembled vault
  (`src/vault.silk`, `src/vault_image.silk`, `tools/vault_comparison.py`), the scope names,
  and the native block runner with its gas metering and bridges (`src/world_frame.silk`,
  `src/frame_gas.silk`, `src/cancun_spec.silk`, `src/state_test_frame.silk`,
  `runtime/cancun.py`) are deleted. Tests run py-evm and the execution spec directly.

Gate:

- with the emitter removed from the binary, `tenet build` passes for every project whose
  laws are proven at that point: the three structured examples, and per feature the suite's
  own project for it, carrying a single law, so that M2's recorded outcomes apply. The whole suite is built at the join, in M5;
- each project's bytecode reproduces M2's recorded outcomes under py-evm, and its layout and
  ABI match `solc` 0.8.30 where Solidity can express the contract;
- the M1 bytecode-mutation harness reports no survivor, creation code included;
- if S1's outcome was "certificate": the kernel-level EVM definition, run by the kernel
  evaluator, agrees with py-evm, given ample gas, on single-frame cases derived from the
  execution-spec tests (code, input and storage before; output, storage and logs after).
  Cases that depend on running out of gas are excluded and counted per opcode; an opcode
  left with no case fails. For each opcode, a copy of the definition with that rule changed
  is caught. Each project's refinement
  proof checks within a budget set from S1's per-action times. This is what replaces the
  state-test tooling deleted above;
- an entry with an unsupported term fails the build with its source line.

### M5. Three contracts people deploy

M5 opens where M3 and M4 meet: `tenet build --release` passes for the whole suite under M2's
conditions, and each project's bytecode reproduces the recorded outcomes.

Then the three contracts: built with `--release`, deployed on a local chain, and run against
the pinned suite. Sources, laws and exclusion lists are the S2 files, frozen. Nothing has
parsed or proven them before this point, so some will need correcting: a law may be
strengthened or corrected, and an exclusion added, only with the review section 7 asks for,
and each such edit is logged at the end of this plan. A recorded limit of the law language
does not excuse a law.

| Contract | Laws | Outside suite | What it forces |
| --- | --- | --- | --- |
| ERC-20 with owner mint and burn | Supply is the sum of balances; every entry's result, events and revert cases; only the owner mints | OpenZeppelin's ERC-20 behaviour tests | The law language on a real interface |
| WETH | WETH9's own transfer, allowance, event and revert behaviour, which is not OpenZeppelin's (it has no zero-address check); the sum of balances is at most the ETH held; `totalSupply()` answers the ETH held; per-stretch laws for `withdraw` | The WETH9 tests | ETH solvency with token accounting; forced ETH; a call out |
| Constant-product pair (Uniswap v2 shape, without `permit`) | Stored reserves equal the balances observed at the last successful update; the product of reserves does not fall across a swap, in unbounded arithmetic; the lock | The v2-core pair tests | Foreign tokens with no assumed behaviour; 512-bit products, division and a square root in proofs; a lock |

Each suite has a checked-in patch beside its exclusion list. Known exclusions: v2-core
asserts exact gas, which Tenet does not match; its fixture creates the pair through a
factory, which the patch replaces with a direct deployment and a stub for the factory's
`feeTo()`; `permit` is out.

Gate: the whole-suite release build; three artifacts whose manifests print each generated
theorem's statement and premises; three passing suites with their frozen exclusion lists;
and M3's source-mutation report with no unexplained survivor, in CI.

## 5. Order

```
M1 attack ──────────────┐                 ┌─> M3 laws and theorems ──┐
S1 certificate spike ───┼─> M2 frontend ──┤                          ├─> M5 contracts
S2 law-language spike ──┘                 └─> M4 backend ────────────┘
```

S1 writes down the uniform term and the rules that lower it; M2 implements the term and M4
the rules. S2 fixes the law form, the lock rule and the three contracts; M2 takes its
feature list from them and M3 builds the law form. The spikes meet before M2: S2's proofs
check over S1's term. M3 and M4 both consume the term M2
produces and do not depend on each other; they meet at the start of M5.

## 6. Stopped

No new work on what neither widens the language nor shrinks the trust list:

- the native block runner, gas metering, transaction envelopes and precompile bridge. They
  stay untouched until M4 deletes them;
- `views.silk`, the current `validator.silk`, and `base/kernel/*.bendtt`: no new shapes, no
  new scopes, no new generated tables;
- new examples that exercise one more source shape;
- the language server, beyond what M2's diagnostics give it.

## 7. How the work is done

- One milestone per pull request series, each pull request under about 2,000 changed lines.
- A change to a kernel, the law elaboration, Base's theorem statements, the refinement
  statement or the validator gets an independent review before merge. So does a change,
  after S2, to one of the three contracts' `LAWS.tenet` files or exclusion lists.
- A rule that has not been proven is called a candidate, in the code and in the documents,
  until a spike checks it.
- The README states what is supported in a table per feature, not in paragraphs.

## 8. Changes to the frozen S2 files

The three sources, three law files and three exclusion lists were frozen after the S2 spike and reference suites passed. Their SHA-256 digests are checked in CI. [Frozen inputs](https://github.com/julia-script/tenet/blob/a1faa5b/spike/s2/FROZEN.sha256)

The reviewed ERC-20 source marks 18 reused Address and U256 binders as copyable. Removing any one marker fails native live checking at that action. The contract also selects the modern Solidity ABI decoder, matching the pinned OpenZeppelin reference on trailing data after static arguments. Reversing these two edits reconstructs the original SHA-256 `d8b2588a02b68de30e9b2de0ab3570d76d49f72989439970b7544f64709f432a`. The revised source SHA-256 is `2c59131716b4916ff3ed8cc724806ee30c80f79dca1006c9ff50d2787a6247d6`. An independent reviewer verified all annotations, the ABI decision and byte-for-byte reconstruction. The authored laws retain their original digest. [Token source](spike/s2/contracts/erc20/token.tenet) · [Source check](tools/check-erc20-quantities.py)

The reviewed WETH9 source now marks 12 repeatedly used Address and U256 binders with `+`. The ordinary affine binder is consumed at its first live use. Withdrawal reads the amount and sender to check the credit, debit the account, pay the recipient and emit the log. The credit, approval and transfer helpers also reuse data across actions. Removing only the 12 markers reconstructs the original SHA-256, `4036b5dd474fb29366bb47e919040d7a5f1feb7828f2e47b9ceb54dacfd67ea9`. The revised source SHA-256 is `de4f6da300ebf283e84078a1fb0e0fce7918d613caef50a8d7f85cca3e654483`. The independent audit agent reviewed every occurrence and verified byte-for-byte reconstruction. The check below exercises the original withdrawal with the two kernels and verifies that removing each necessary withdrawal marker fails its live check. [WETH source](spike/s2/contracts/weth/weth.tenet) · [Withdrawal check](tools/check-weth-quantities.py)

```sh
python tools/check-weth-quantities.py --tenet /path/to/tenet
sha256sum -c spike/s2/FROZEN.sha256
```

The pinned ds-weth Solidity contract stores its short-string name, symbol and uint8 decimals at physical slots 0, 1 and 2. The Tenet contract returns the same constants from its metadata views. For logical state comparisons, recover the balance for address `a` from the Solidity word at `keccak256(pad32(a) || pad32(3))`. Recover an allowance for owner `a` and spender `b` from `keccak256(pad32(b) || keccak256(pad32(a) || pad32(4)))`. Their corresponding Tenet declarations start at slots 0 and 1. Here `pad32` is the big-endian 32-byte encoding of the integer and `||` concatenates bytes. The reference suite continues to execute the pinned original bytecode and records its original storage observations. [Reference suite](spike/s2/suites/weth/run.py)

### Reviewed copyability annotations for Pair LP operations

The Pair's `issue`, `destroy`, `move`, `approve`, and `transferFrom` bodies reuse address and amount parameters. The allowance guard and subtraction in `transferFrom` also reuse the local allowance. Twelve `+` annotations make those uses explicit. The native live checker rejects each declaration when its associated mark is removed. The constructor, views, LP methods, and their original checked arithmetic helpers pass both kernels together. The full Pair also contains liquidity operations outside this check. An independent reviewer checked the byte diff against the prior frozen file, verified the original law digest and exclusions, and reran all twelve one-marker reversions and the two-kernel positive. [Pair source](spike/s2/contracts/pair/pair.tenet) · [Quantity check](tools/check-pair-lp-quantities.py)

Removing the twelve annotations reconstructs the earlier Pair digest `ada5d81a74463e69f0c49735d3bfb9e8565b3e55324422f5fc957d577894be3c`. This revision has SHA-256 `8209475de1be2c52838aaa4d87f63e251163d863dc6da5ff9e5a28c79040a426`.

The safe token-transfer continuation reads the successful reply three times to handle empty, short, false and true returns. A copyable pattern binder permits the three reads. Removing this one marker reconstructs the previous Pair SHA-256 `8209475de1be2c52838aaa4d87f63e251163d863dc6da5ff9e5a28c79040a426`. The corrected digest is `c8df1a4bf59903160e466ace8edcdf60dbf1757f7bd0de59932d3b1245fd33b2`. An independent reviewer confirmed the one-byte diff, unchanged laws and exclusions, and reran the positive and negative native live checks.

Skimming sends each underlying token to the same recipient. The two calls require a copyable `to` parameter. Removing the one quantity annotation reconstructs `c8df1a4bf59903160e466ace8edcdf60dbf1757f7bd0de59932d3b1245fd33b2`; the updated Pair digest is `84b028c68536b5682acf0a3dc1860775809d364211ca39d8b0d37b010f89c94e`. An independent reviewer confirmed the byte diff, the prior native live-check rejection at skim and two-kernel acceptance with the single marker.

The reserve update spells out its fixed-point arithmetic. Old reserves come from U112 state, and the branch already checks both are nonzero. Each price shifts one reserve left by 112, divides by the other reserve with the existing guarded quotient helper, then multiplies by the elapsed U32 time in a U256 wrapping operation. The two overflow guards explicitly widen the U112 maximum. Six repeated parameters and temporaries carry copyable quantities. Removing each marker individually fails the update action’s native live check. Only this private action changes between Pair SHA-256 `84b028c68536b5682acf0a3dc1860775809d364211ca39d8b0d37b010f89c94e` and `b964aa6029e05572553df3da764f539976465711884336058c17469597fe7259`. An independent reviewer checked the complete diff, the U112/U32 bounds and dominating nonzero guard, reran the 13 original Cancun sync receipts and all six individual quantity reversions, and confirmed unchanged laws and exclusions.

The Pair queries contracts compiled with Solidity ABI decoder v1. Its Asset and Factory interfaces now declare `@abi(solidity_v1)`. A successful fixed-width reply shorter than 32 bytes fails, bytes following the first complete word are ignored, and an address uses the low 160 bits. The published Pair confirmed these rules in its original sync and fee-mint paths. Removing both interface annotations reconstructs `b964aa6029e05572553df3da764f539976465711884336058c17469597fe7259`. The updated Pair digest is `4f8d1e0adf71a5c060d57e9b526d2f1cdf614bdc8048558c4173ef3b44326427`. An independent reviewer confirmed the two annotations, reconstructed the previous frozen file, checked unchanged laws and exclusions, and reran nine original v1 mint and sync comparisons in both kernels.

The pure square-root helper retains its two early returns, initial estimates, 256-step bound and sequential assignments. The input and two loop registers are copyable. Division by two is an unsigned right shift. The positive estimate divisor uses an explicit zero fallback, unreachable because the initial estimate is positive and a positive integer Newton average stays positive for x >= 4. Both additions spell out word wrapping; the original Babylonian estimates fit in the word. Only the helper changes from Pair SHA-256 `4f8d1e0adf71a5c060d57e9b526d2f1cdf614bdc8048558c4173ef3b44326427` to `f4ddaf5ace6d7f3e9eb92dc1c365c0fb56c2c8616305336951ccba79588ed8fd`. An independent reviewer verified the four changed lines and compared the exact word operations and loop bound against Python’s integer square root on 5,241 deterministic inputs, including neighborhoods around every word width. The laws and exclusions retain their earlier digests. The reviewer also reran compiler 1b77878 against the published Solidity library. Both kernels agreed on 19 direct results through the maximum 112-bit reserve, thirteen division cases, three whole ABI calls and three sequential-loop controls. The reviewer confirmed all three one-mark reversions fail. Closed square-root reductions at the 224-bit and 256-bit maxima exceed the native checker’s resource budget; the Solidity and Python calculations agree there.

The private protocol-fee action marks its reused recipient, fee switch, both square-root values and minted amount copyable. The only arithmetic change spells out the original Solidity SafeMath subtraction as `sub(root,previous)` under the existing strict greater-than guard. The Pair source digest changes from `f4ddaf5ace6d7f3e9eb92dc1c365c0fb56c2c8616305336951ccba79588ed8fd` to `6eff8e28cfb43c32e1b9cf257bd66ce1ef070f64e42e92150ebbb1e839145c0c`. An independent reviewer confirmed this exact five-line correction and ran 12 complete private fee executions in both kernels. Seven additional mints against the unmodified published runtime agreed on protocol transfer logs, and independently reverting any one of the five quantity marks failed the live check.

The original `mint` entry marks its two reserve snapshots, two queried balances, two deposit amounts and final share quantity copyable. Removing exactly those seven characters reconstructs Pair digest `6eff8e28cfb43c32e1b9cf257bd66ce1ef070f64e42e92150ebbb1e839145c0c`. The new source digest is `57ac1804bf4957d87a0c0b540bbc6174a7846f3a74b459b406143b018b5905f4`. An independent reviewer reconstructed the prior bytes, checked 18 complete published mint outcomes and the empty failure and rollback of a separate zero-reserve INVALID case across 47 real child queries, and reran all seven individual marker reversions and the simultaneous-binding negative. The published runtime consumes all remaining gas on INVALID.

The original burn entry marks its recipient, old reserves, Pair address, redeemed share amount, both output amounts and final token balances copyable. Removing exactly those nine characters reconstructs Pair digest `57ac1804bf4957d87a0c0b540bbc6174a7846f3a74b459b406143b018b5905f4`. The new source digest is `02be1f4780a8cf9e59a7a6411dc74481391ba1c03975bf5df467a7a63c12b3cb`. An independent reviewer reconstructed the previous bytes from the nine marked binders and reran 15 complete published burns with 64 child frames through both kernels. Removing any of the nine quantities failed the native live check.

The swap entry marks its four arguments, old reserves, queried balances and inferred inputs copyable. The outgoing amounts lie strictly below the corresponding old reserves before the subtractions. The invariant bound multiplies two 112-bit reserves by one million, which fits within 244 bits. Those three previously implicit arithmetic expressions now spell out their total word operations. The acquired reserve lock, raw transfer behavior, callback, K threshold, event and subsequent unlock keep their original source order. The source digest changes from `02be1f4780a8cf9e59a7a6411dc74481391ba1c03975bf5df467a7a63c12b3cb` to `03039f30b5fba6d52cec3c7853730f5148ba6c13286528207d9af31bf87b48b6`.

Independent review confirmed all ten quantities and both guarded subtractions. The product of the two stored `uint112` reserves and one million stays below 2^244. The other side keeps checked multiplication. Replaying the published reference gave 19 complete swaps and four nested calls under both kernels, and each single-marker reversion failed.

The Pair public contract selects the Solidity 0.5.16 ABI policy. The published dispatcher requires complete heads, masks a decoded Address to 160 bits and accepts trailing data. The single added attribute changes the source SHA-256 from `03039f30b5fba6d52cec3c7853730f5148ba6c13286528207d9af31bf87b48b6` to `b26eb7d9aff60740cef2c47416cde3c2c9f58388f40e2b038c92eef1cbddd351`.

Independent review reconstructed the previous source by deleting the single public ABI attribute. The 19 published swaps passed both kernels, including dirty address bits and trailing calldata. Reverting the decoder policy rejected both of those receipts. An empty-code recipient remains a measured separate discrepancy.

The 0.5.16 Pair checks the current callback recipient runtime code before transferring control. The swap now reads `Tx.has_code(to)` after its token transfers and requires a true result with empty failure data. This read creates no foreign frame. SHA-256 changes from `b26eb7d9aff60740cef2c47416cde3c2c9f58388f40e2b038c92eef1cbddd351` to `a4ec6ee044a5faf881a76e1394f815d1fc0bdffe0d537ba259659cc37500e212`.

Independent review verified the two inserted lines and their position immediately before the flash callback. Five Cancun worlds exercised an EOA, a contract, a precompile without stored runtime, committed creation and reverted creation. The native frame and py-evm agreed on the address, bit, child count and state. Both kernels rejected changes to the observed address or bit. The 21-swap source comparison includes the empty-code revert with no callback child.

The `Callee` interface now declares the published Solidity 0.5.16 reply policy. Its void flash callback accepts arbitrary success bytes. The same bounded raw-reply and revert propagation applies. SHA-256 changes from `a4ec6ee044a5faf881a76e1394f815d1fc0bdffe0d537ba259659cc37500e212` to `e079f4b61b516768c8e0f1103c818e2c0fc179cfc84582a29ed768231a855b76`.

Independent review confirmed that the single interface annotation changes the published void callback policy. The comparison checks successful nonempty return bytes, the flash repayment and rollback paths, and four nested callback calls. The published Pair also continues after a 4,097-byte void return, where the mandatory Tenet reply cap reverts. Both kernels reject equivalence for that receipt.

An independent replay of the joined frontend and frozen source also passed all 21 complete swap receipts and four nested callback frames, and reproduced the 4,097-byte counterexample.
