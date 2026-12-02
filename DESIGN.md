# Tenet: design

Revision 7: revision 6, which followed five rounds of council review, with the name settled.

Tenet is Bend's proof discipline pointed at the EVM. A human states what a contract must never
do, as laws. The code and the proofs are written by whoever (an AI, mostly). The compiler
refuses to produce bytecode until every law has a proof. The compiler is written in Silk.

Files end in `.tenet`; the command is `tenet`.

## Status at handoff

For current implementation and verification results see [README.md](README.md).

| Part | State |
| --- | --- |
| The chain model, the per-entry obligation `Keeps`, and soundness over every script from deployment | Checked by Bend 2.0.40: `spike/chain.bend`, `ALL PROOFS CHECK` |
| The pay-before-update (DAO) bug is unprovable | Checked: Bend leaves the goal open, `spike/dao.bend` |
| `transition` laws: the obligation `Moves` and one proof | Checked: `spike/transition.bend` |
| A run that pays twice out of one drop in what is owed breaks a transition | Checked: Bend leaves the goal open, `spike/twice.bend` |
| Entries in `do` notation, with the caller and the balance, over the unchanged kernel | Checked and run: `spike/monad.bend` |
| An erased proof is not evidence | Checked: Bend accepts a bogus one, `spike/erased.bend` |
| Compiler data model and stage signatures in Silk | `silk check` passes on dev.109, `sketch/`; only 256-bit add has a body |
| Tenet syntax in this document | Designed. No parser exists, so no Tenet example here has been checked |
| 256-bit words, binary numbers and storage maps in proofs | Not tried. The spikes use unary `Nat`, an unbounded balance and a two-field state |
| The soundness theorem for any contract, with logs and typed replies | Not written. The spike proves it for one vault |
| What `Moves` implies over a whole trace | Not written. No theorem yet links `Moves` to the script model |
| Locks | A candidate rule only. Three earlier wordings were each broken in review; its form is settled by its soundness proof |
| `--verdict` (the Lean-proven kernel) on the spikes | Not run: Lean is not installed on this machine |

The spikes ran against Bend at commit `6180be5`, with `--check-only`. To rerun one:
`HOME=<scratch> bun <bend checkout>/bend2/main.ts spike/chain.bend --check-only`.

## 1. What Tenet keeps from Bend, drops, and adds

Bend facts below are from its guide and its kernel source (`bend2/bendtt.lean`).

**Kept, unchanged.** The kernel calculus (BendTT): dependent types, one universe, 19 term
forms, no built-in datatypes. Three quantities per binder: `-x` erased, `x` used at most once,
`+x` copyable. Two kinds: `Data` may be copied, `Type` may not. Code is split in two. Live code
(a def's body, and so every proof) must be affine and must terminate. Dead code (types, and
erased arguments) need not, and may even inhabit the empty type. No inference, no tactics: a
law is a type and a proof is a def of that type. `LAWS` is the human's file, `PROOF` the AI's.

**Dropped.** `F32`, the GPU and parallel calls, `IO`, the C and JS backends, closures that
outlive a transaction, the package hub.

**Added.**

| Addition | Why |
| --- | --- |
| `U256`, `Address`, `Bytes32`, `Bytes`, `Num`, storage `Map` | The EVM's values, and numbers to reason with |
| `contract`, `entry`, `view`, `event`, `error` | A contract and its ABI, as sugar over ordinary types and defs |
| `Tx`, the transaction monad | Storage, reverts and calls out, with no hidden state |
| `invariant` and `transition` laws | The two shapes almost every contract law has |
| An EVM backend and a built-in EVM | Bytecode, and something to test it against |

Keeping the kernel identical is deliberate: a Tenet book can be written out as BendTT text and
checked a second time by Bend's kernel, which has a consistency proof in Lean. Tenet then needs
no soundness proof of its own for the logic.

**One rule follows from the live and dead split, and Tenet holds to it everywhere: evidence is
a live argument.** An erased argument is checked for its type only, and dead code can build a
term of any type (`spike/erased.bend` passes a "proof" that 5 ≤ 1). So no obligation, no Base
lemma, no arithmetic operation and no datatype field takes an erased binder of proof type.
A proof argument is live. Where the body does not compute with it, the backend drops it and
the code that only fed it. Dropping is sound because live code halts and has no effects.

## 2. A contract, complete

A vault: anyone deposits ETH and withdraws their own. This is the contract The DAO got wrong.

```python
# vault.tenet
import Base

error Insufficient{have: U256, want: U256}

event Deposited{who: indexed Address, amount: U256}
event Withdrawn{who: indexed Address, amount: U256}

contract Vault:
  state:
    owed     : U256                  # everything the vault owes
    deposits : Map<Address, U256>    # what it owes each account

  init():
    do Tx<Vault, Unit>:
      return Unit{}

  payable entry deposit():
    do Tx<Vault, Unit>:
      +who : Address <- Tx.caller()
      +pay : U256    <- Tx.value()
      old  : U256    <- self.deposits[who]
      sum  : U256    <- self.owed
      new  : U256    <- Tx.fit(old +? pay)          # checked: reverts on overflow
      all  : U256    <- Tx.fit(sum +? pay)
      self.deposits[who] := new
      self.owed          := all
      Tx.emit(Deposited{who, pay})

  entry withdraw(+amount: U256):
    do Tx<Vault, Unit>:
      +who : Address <- Tx.caller()
      +old : U256    <- self.deposits[who]
      sum  : U256    <- self.owed
      mine : U256.LE(amount, old) <- Tx.need(U256.check_le(amount, old), Insufficient{old, amount})
      all  : U256    <- Tx.fit(sum -? amount)
      self.deposits[who] := U256.sub(old, amount, mine)   # proven: a bare SUB, no check
      self.owed          := all
      Tx.send(who, amount)                                # foreign code runs here
      Tx.emit(Withdrawn{who, amount})

  view owedTo(who: Address) -> U256:
    self.deposits[who]
```

```python
# LAWS.tenet: written by the human, never edited by the AI
import Base
import ./vault.tenet as V

# LAW: the vault always holds at least what it owes
invariant solvent:
  for s: V.Vault
  for balance: U256                   # the vault's ETH
  U256.LE(s.owed, balance)

# LAW: what it owes is the sum of what it owes each account
invariant owed_is_sum:
  for s: V.Vault
  for balance: U256
  {Map.sum(s.deposits) == U256.num(s.owed) : Num}

# LAW: code run for one caller never lowers what anyone else is owed
transition only_you_withdraw:
  for +who: Address
  for other: {ctx.caller != who : Address}
  from a: V.Vault
  to   b: V.Vault
  U256.LE(Map.at(a.deposits, who), Map.at(b.deposits, who))

# LAW: every call that may change things goes to the caller, and what it pays is covered by
# a drop in their deposit
def Covered(caller: Address, a: V.Vault, b: V.Vault, o: Out) -> Type:
  match o:
    case Ended{}:
      Unit
    case Asked{query}:
      Unit
    case Called{req}:
      ({Request.to(req) == caller : Address}
      & Num.LE(Num.add(U256.num(Request.pay(req)), U256.num(Map.at(b.deposits, caller))),
               U256.num(Map.at(a.deposits, caller))))

transition pays_its_caller:
  from a: V.Vault
  to   b: V.Vault
  out  o: Out
  Covered(ctx.caller, a, b, o)
```

`PROOF.tenet` is the AI's. The compiler names the obligations; the file fills them in.

| Obligation | Says |
| --- | --- |
| `Laws.Vault.init` | Deployment establishes the invariants and leaves transient storage clear, whatever ETH the address already held |
| `Laws.Vault.gift` | They survive ETH that arrives unasked |
| `Laws.Vault.step` | Every entry keeps them, from any state where they hold |
| `Laws.Vault.moves.<name>` | Every entry obeys the transition `<name>`, from any state where the invariants hold |

```python
# `old` is the balance before the call's value arrives; `fits` says the two fit in a word
def Laws.Vault.gift(s: V.Vault, +old: U256, +gift: U256, fits: U256.Fits(old, gift), inv: Laws.Vault.Inv(s, old))
  -> Laws.Vault.Inv(s, U256.add(old, gift, fits)):

def Laws.Vault.step(s: V.Vault, +old: U256, +env: Env, fits: U256.Fits(old, env.value), call: V.Vault.Call, inv: Laws.Vault.Inv(s, old))
  -> Keeps(V.Vault, Bytes, V.Vault.Transient, Laws.Vault.Inv, V.Vault.transient, V.Vault.transient(s),
           U256.add(old, env.value, fits),
           Tx.run(V.Vault.step(call), env, s, U256.add(old, env.value, fits))):

def Laws.Vault.moves.pays_its_caller(s: V.Vault, +old: U256, +env: Env, fits: U256.Fits(old, env.value), call: V.Vault.Call, inv: Laws.Vault.Inv(s, old))
  -> Moves(V.Vault, Bytes, V.Vault.Transient, Laws.Vault.Inv, V.Vault.transient, Laws.pays_its_caller(Env.context(env)),
           s, U256.add(old, env.value, fits),
           Tx.run(V.Vault.step(call), env, s, U256.add(old, env.value, fits))):
```

`Laws.Vault.init` has the same shape, from the empty state. A vault has no transient fields,
so `V.Vault.Transient` is `Unit`; the compiler declares it for every contract.

`tenet prove PROOF.tenet` prints `ALL PROOFS CHECK` or `SOME PROOFS FAIL`. `tenet build` runs it
first and writes no bytecode on a failure.

What a proof body looks like, from `spike/chain.bend`, which Bend accepts. There the vault's
state is `owed` and a transient flag, `withdraw.go` is the entry after its balance check, and
`Solvent(s, bal)` is `LE(s.owed, bal)`:

```python
def withdraw.go(owed: Nat, locked: Bool, +amount: Nat, c: Maybe<&2, LE(amount, owed)>) -> Run<Vault>:
  match c:
    case None{}:
      Stop{}
    case Some{ok}:
      Yield{Vault{Nat.sub(owed, amount), locked}, amount, s2 => bal2 => r => withdraw.end(s2, r)}

def withdraw_keeps.go(+owed: Nat, -locked: Bool, +bal: Nat, +amount: Nat, -t0: Bool, +inv: LE(owed, bal), same: {locked == t0 : Bool}, c: Maybe<&2, LE(amount, owed)>) -> Keeps(Vault, Solvent, Tr, t0, bal, withdraw.go(owed, locked, amount, c)):
  match c:
    case None{}:
      Unit{}
    case Some{ok}:
      (can => LE.sub(owed, bal, amount, inv),      # what it hands out is solvent
       can => s2 => bal2 => inv2 => back => (inv2, Equal.trans(Bool, Tr(s2), locked, t0, back, same)),   # and so is what comes back
       Unit{})                                     # a failed payment reverts
```

Sections 3 to 5 say what `Run`, `Yield` and `Keeps` are.

**What these laws do not say.** A vault that never pays anyone satisfies all four. Laws are
safety: they hold on every run that does not revert. "A withdrawal that succeeds pays the
caller exactly `amount`" is about one whole frame, not about a stretch; it is a plain `law`
about the tree of `withdraw`. "A withdrawal succeeds" is not expressible (section 3, limits).

## 3. Calls out, and why reentrancy bugs do not check

This is the part of the design that is new, and the part the spikes test.

### The run of an entry

A contract's code cannot see what foreign code does during a call. It may call back in. So
Tenet gives a call out no return to the same state. An entry's run is a tree:

```python
type Run<-S: Type, -A: Type> is Type:
  Over{state: S, value: A}                              # commit and return
  Stop{error: Bytes}                                    # revert
  Emit{log: Log, rest: Run<S, A>}
  Yield{state: S, req: Request, next: S -> U256 -> Reply -> Run<S, A>}  # a call that may change things
  Ask{state: S, query: Query, next: S -> U256 -> Reply -> Run<S, A>}    # a read-only call
```

`Yield` hands the state away and names what to run on the state and balance that come back.
`Reply` carries success or failure and the returned bytes. `Ask` is `STATICCALL`: foreign code
may look at the state and may not touch it. A `Request` has a target, data and a payment; a
`Query` has a target and data.

### The obligation

A law declared with `invariant` is a predicate `I` over the state and the contract's ETH
balance. The balance is a word, as on the chain: the model never holds more than a word can.
`I` has kind `Data`: equations and orderings, joined by Base's `Data` pair (Bend's `A & B` is
of kind `Type`; the compiler joins a contract's invariants with the `Data` one). (The proof of soundness uses the
invariant on both sides of a revert, so it copies it. Invariants of kind `Type`, such as a
negation, need the generic proof written without the copy; that is part of build step 2.)
The obligation per entry is `Keeps`:

```python
def Keeps(-S: Type, -A: Type, -T: Data, I: S -> U256 -> Data, tr: S -> T, t0: T, bal: U256, t: Run<S, A>) -> Type:
  match t:
    case Over{state, value}:
      (I(state, bal) & {tr(state) == t0 : T})
    case Stop{error}:
      Unit
    case Emit{log, rest}:
      Keeps(S, A, T, I, tr, t0, bal, rest)
    case Yield{state, req, next}:
      ((@can: U256.LE(Request.pay(req), bal) -> I(state, U256.sub(bal, Request.pay(req), can)))
      & ((U256.LE(Request.pay(req), bal) -> @s2: S -> @bal2: U256 -> I(s2, bal2) -> {tr(s2) == tr(state) : T}
            -> @data: Bytes -> Keeps(S, A, T, I, tr, t0, bal2, next(s2, bal2, Good{data})))
      & (@data: Bytes -> Keeps(S, A, T, I, tr, t0, bal, next(state, bal, Bad{data})))))
    case Ask{state, query, next}:
      (I(state, bal) & (@r: Reply -> Keeps(S, A, T, I, tr, t0, bal, next(state, bal, r))))
```

A call out has two futures, and the proof covers both:

- **It goes through.** That needs the contract to afford it. Foreign code sees the state handed
  out, so `I` must hold there with the payment gone. Any state and balance satisfying `I` may
  come back, and the proof knows nothing else about them, except the transient part (below).
- **It fails.** The EVM rolls back everything the call did, payment included. The run goes on
  from the exact state and balance it had. A fallback after a failed send is provable.

`tr` is the transient part of the state (`transient:` fields; none in the vault, so `T` is
`Unit`). Maps are kept canonical, so two transient parts with the same contents are the same
term. The rule is that **every frame leaves transient storage as it found it**. `Over` must
restore it, and in return a state that comes back from a call has the transient part it left
with, since every frame foreign code ran obeyed the same rule. A top-level transaction starts
with transient storage clear and so ends with it clear: the EVM's reset at the end of a
transaction changes nothing.

Four obligations per contract follow: `init` establishes `I`; each entry `Keeps` it from any
state where it holds; `I` survives ETH arriving unasked (a contract cannot refuse a forced
send, so "balance equals owed" is not provable and "balance at least owed" is); each entry
obeys every `transition`.

### What is proven, exactly

`spike/chain.bend` defines the model in Bend, with unary `Nat` for every number, a vault whose
`withdraw` lowers `owed` and then pays, and an adversary. The adversary is a `Script`, written
down in advance:

| Script step | Means |
| --- | --- |
| `STx{msg, pay, inside, after}` | A call into the contract; `inside` answers its calls out |
| `SGift{gift, after}` | ETH forced in between transactions |
| `SGood{inner, gift, rest}` | A call out went through: `inner` are the transactions made back into the contract meanwhile, `gift` the ETH that came with them |
| `SBad{rest}` | A call out failed and was rolled back |
| `SSaid{reply, rest}` | The answer to a read-only call |

`go` runs a script against an account (state and balance); a reverted frame leaves the account
as it was. Two theorems are checked:

- `sound`: from any account where the invariant holds, after any script, the invariant holds
  and the transient part is what it was.
- `deployed`: the same from `Vault.init()`, whatever balance the address already held.

`sound` uses three facts about the vault and nothing else: each entry `Keeps`, the invariant
survives a gift, and a debit matches the state handed out. Read-only reentrancy is covered by
the obligations, not by the theorem's statement. `Keeps` demands `I` on the state at every
`Yield` and `Ask`. The proof of `sound` uses the one at `Yield`, because a reentrant
transaction starts there. It does not use the one at `Ask`, because the theorem speaks only of
the account after the script. A statement over the whole trace, which would use both, is build
step 2. The spike differs from the design in two more ways: its balance is an unbounded `Nat`,
and its `init` is a constant.

What the model admits of the EVM:

| EVM behaviour | Model |
| --- | --- |
| Revert of a frame, top-level or reentrant | Exact: the account is restored |
| Failed call out, for any reason: callee revert, out of gas, depth, cannot afford | Exact: `SBad`, same state and balance |
| Reentrancy, to any depth, by any caller, the contract itself included | `inner` transactions; the caller's identity is in `Env`, not in the spike |
| Read-only reentrancy | `I` is required at every `Yield` and `Ask` |
| Forced ETH | `SGift` between transactions, top-level or reentrant, and `gift` at the end of a call |
| Balance at deployment | Any, in `deployed` |
| Transient storage | The frame rule above; the spike's vault carries a flag and never writes it |
| Return data | A `Reply` with bytes in the design; a bare bit in the spike |
| Gas, the 63/64 rule | Not modelled. A frame may run out of gas anywhere, which is a revert; a callee doing so is `SBad` |
| `CREATE`, `CREATE2`, `SELFDESTRUCT`, `DELEGATECALL` by the contract | Cannot be written (section 4) |

That the script model covers the EVM is an assumption. It is on the trusted list (section 5).

### The DAO bug

`spike/dao.bend` pays first and lowers `owed` afterwards from the value read before the call.
Bend stops at the call:

```
- expected : LE(owed, Nat.sub(bal, amount))
- observed : ?at_the_call
Context:
- inv    : LE(owed, bal)
- ok     : LE(amount, owed)
- can    : LE(amount, bal)
```

The state handed to foreign code still owes the full amount while the balance has dropped.
With `owed = bal = amount = 1` the goal is `1 ≤ 0`. No proof exists and no bytecode is written.

### Transitions

A `transition` is a relation `R` over the state a stretch of code starts from, the state it
shows to foreign code, and what it does there:

```python
type Out is Data:
  Ended{}                 # the run is over
  Called{req: Request}    # a call that may change things, and what it pays
  Asked{query: Query}     # a read-only call
```

A stretch starts where an entry is called, after a call that went through, or after a
read-only call. It ends at the next call that goes through, at the next read-only call, or at
the end of the run. A call that fails is rolled back, so it ends no stretch: the run goes on
from the same start, with the same balance, having paid nothing. (Foreign code did see the
state handed to a failed call. Its state changes, logs and payment were rolled back; the bytes
it reverted with were not, and `Bad{data}` carries them. `Keeps` still requires the invariant
there; `Moves` compares against the last stretch boundary, not the last thing seen.) The obligation is `Moves` (`spike/transition.bend`, with one proof):

```python
def Moves(-S: Type, -A: Type, -T: Data, I: S -> U256 -> Data, tr: S -> T, R: S -> S -> Out -> Type, a: S, bal: U256, t: Run<S, A>) -> Type:
  match t:
    case Over{state, value}:
      R(a, state, Ended{})
    case Stop{error}:
      Unit
    case Emit{log, rest}:
      Moves(S, A, T, I, tr, R, a, bal, rest)
    case Yield{state, req, next}:
      ((U256.LE(Request.pay(req), bal) -> R(a, state, Called{req}))
      & ((U256.LE(Request.pay(req), bal) -> @s2: S -> @bal2: U256 -> I(s2, bal2) -> {tr(s2) == tr(state) : T}
            -> @data: Bytes -> Moves(S, A, T, I, tr, R, s2, bal2, next(s2, bal2, Good{data})))
      & (@data: Bytes -> Moves(S, A, T, I, tr, R, a, bal, next(state, bal, Bad{data})))))
    case Ask{state, query, next}:
      (R(a, state, Asked{query})
      & (@r: Reply -> Moves(S, A, T, I, tr, R, state, bal, next(state, bal, r))))
```

The header is fixed: `for` binds parameters and hypotheses, `from` and `to` the two states,
`out` what the stretch does. `out` may be left off, and the relation then holds whatever the
stretch does. `ctx` is in scope: a `Context`, which has the frame's caller, the
time and the block. It is a different type from `Env` and has no field for the value sent, so
no transition and no helper it calls can read it. The value arrives once per frame and a
transition is checked once per stretch: a law that credited it would credit it again at every
stretch. (Round 2 of the review found exactly that in this document's own example.) A
transition applies to entries, not to `init`.

`spike/twice.bend` shows what the obligation catches: a run that lowers `owed` once and pays
twice. The second payment starts a new stretch in which nothing was lowered, and Bend leaves
`Covered(s2, s2, Called{1n})` open.

**A transition is about a stretch, not a frame or a transaction.** Between two stretches of
one frame, foreign code may call in as anyone. `only_you_withdraw` says no code run for Alice
lowers Bob's deposit. It does not say Bob's deposit is the same after Alice's transaction:
Alice's callee may be Bob. And nothing is proven yet about what `Moves` implies over a script:
the obligation is checked, its trace theorem is build step 2.

### Locks

No lock is built in. A contract whose invariant holds at every call out needs none and pays no
gas for one. A contract that must break its real invariant across a call (a flash loan) needs
one.

**What follows is a candidate rule, not a settled one.** Three wordings of it have been broken
in review, each time by a run nobody had written down. It is not proven, and its final form is
whatever its soundness proof in build step 2 accepts.

- A lock is a transient flag. The invariant becomes "the flag is set, or the real invariant".
  A top-level transaction starts with the flag clear and, by the frame rule, ends with it
  clear; so between transactions the real invariant holds.
- A guard `G(p, s)` says what the holder may count on when its call returns, with a ghost
  value `p`, such as "the reserves of `s` are `p`".
- The obligation is on every frame entered while the flag is set: for every `p` such that
  `G(p, ·)` holds of the state it is entered on, it `Keeps` "the flag is set and `G(p, ·)`".
  Since `Keeps` demands this wherever foreign code can look, such a frame can never show the
  flag clear, not even between two of its own calls. An entry that refuses to run under the
  flag meets the obligation at once.
- So every frame that runs during the holder's call is entered with the flag set, and
  `G(p, s2)` holds of the state that comes back, for the `p` the holder handed out. The
  holder's own continuation was entered with the flag clear and is not bound: it repays and
  unlocks. For the holder's proof to use `G(p, s2)`, its obligation at that call must hand it
  over; `Keeps` as defined above hands over only `I` and the transient part.

A view of such a contract can be called while the flag is set, when the real invariant is
broken, so it reads the flag and refuses.

### Limits

Laws are safety laws. "A user can always withdraw" needs gas and stack bounds and is out of
scope. An entry cannot use the invariant as a fact (it is the proof's hypothesis, not the
code's), so `withdraw` above pays for a checked subtraction on `owed` that `owed_is_sum` makes
unnecessary. A `Tx` indexed by the invariant would remove it; that is a cost optimisation, not
a safety matter, and is left out.

## 4. The language

### Words and numbers

`U256` is `Word(256n)`, a fixed row of bits, defined in Base as Bend defines `U32`. Its
operations are defs with bodies that proofs unfold; the backend emits one opcode for each.
`Address` is `Word(160n)`, `Bytes32` is its own type, `Bool` is Base's. `Bytes` is a list of
bytes in the theory and a length-prefixed block of memory at run time. Signed words are
`I256`, over the same bits.

`Num` is a natural number in binary, defined in Base. Laws and lemmas count in `Num`, where
sums cannot overflow; unary `Nat` is for sizes such as `256n`. Unary `Nat` cannot hold a balance: reviewers measured
`LE(to_nat(2^20), to_nat(2^21))` at 8 s, and one ETH is 10^18 wei, about 2^60.

Every arithmetic operation has three spellings, and none is implicit:

```python
U256.add(a, b, fits)       # U256. `fits` is a live proof of no overflow. Emits ADD.
a +? b                     # Maybe<U256>. None on overflow. One operator per bind.
U256.add_wrap(a, b)        # U256. Modulo 2^256. Emits ADD.
```

`(a + b : U256)` is refused: Bend's sugar would call a two-argument `U256.add`, and there is
none. `Tx.fit(m)` turns the `Maybe` into a revert with Solidity's `Panic(0x11)`. Division takes
a proof that the divisor is not zero, or is `/?`. Shifts are total, as in the EVM.

Proofs come from deciders, as in the spikes: `U256.check_le(a, b) : Maybe<U256.LE(a, b)>`, and
`Tx.need(check, error)` reverts on `None` and yields the proof. Base's lemmas link words to
numbers: `{U256.num(U256.add(a, b, fits)) == Num.add(U256.num(a), U256.num(b)) : Num}`.

### State is storage

A field read is `SLOAD` and a write is `SSTORE`: the current state is the storage itself, and
handing it to a `Yield` costs nothing. In the theory the state is plain data, which the chain
model copies to say what a revert restores.

The layout is Solidity's, exactly: the same slot assignment, the same packing of small fields,
the same key encoding for mappings (`keccak256` of the padded key and the slot). `tenet build`
writes the layout in solc's JSON form and is tested against solc. Explorers and indexers read
it without a Tenet plugin.

State fields are words, records of words, and `Map<K, V>` with a word key, nested maps
included. In the theory `Map<Word(n), V>` is a binary trie of depth `n`, so every value of the
type is a well-formed map, lookup after update is a structural induction, and so is the
sum-under-update lemma. `Map.sum` and the other folds are `@spec`: laws may name them, deployed
code may not, since storage cannot be iterated. `transient:` declares the fields kept in
transient storage.

### Tx

`Tx(S, A)` is an action that yields an `A`. It is given the frame's environment, the state, the
balance and its continuation, so `bind` needs no recursion and passes Bend's termination check:

```python
def Tx(S: Type, A: Type) -> Type:
  @-R: Type -> Env -> S -> U256 -> (A -> S -> U256 -> Run<S, R>) -> Run<S, R>

def Tx.bind(-S: Type, -A: Type, -B: Type, m: Tx(S, A), f: A -> Tx(S, B)) -> Tx(S, B):
  R => +e => s => b => k => m(R, e, s, b, a => s2 => b2 => f(a)(R, e, s2, b2, k))
```

`spike/monad.bend` has these defs, `Tx.caller`, `Tx.balance`, a `withdraw` in `do` notation,
and its printed tree. A `Run.bind` recursing through `next` is rejected by Bend's termination
check; the continuation form is the one that checks.

The actions: `self.f` and `self.f[k]` read; `self.f := v` and `self.f[k] := v` write;
`Tx.need`, `Tx.fit`, `Tx.emit`; the reads `Tx.caller`, `Tx.value`, `Tx.balance`, `Tx.now`,
`Tx.block`, `Tx.self`; `Tx.keccak` and the precompiles. Calls out: `Tx.send(to, amount)` and
`Tx.call(I.method(args), to, pay)` revert the frame when the callee fails or returns bytes that
do not decode. `Tx.try_send` and `Tx.try_call` yield the `Reply`, raw: `Bad` only when the call
itself failed. Decoding a `Good` reply is a separate, pure step that yields a `Maybe`, so
malformed bytes from a call that went through never look like a call that was rolled back.
`Tx.ask(I.method(args), to)` is the read-only call. The size of return data is bounded.
A `Reply` must be matched, in the block that binds it or in a def it is passed to; the
elaborator refuses one that is dropped, in either place.

In a contract body the elaborator fills in each action's type arguments from the contract and
the bind's annotation. That is the only inference in the language.

**Contract code is a subset.** An entry body is built from `do`, the actions above and pure
defs. It may not name a `Run` constructor, build a `Tx` by hand, call a `@spec` def, or read a
whole map. This is the elaborator's rule, not the kernel's, and it is what makes "the current
state is storage" true. It does not stop a value read before a call from being written after
it. `Keeps` and `Moves` do: such a write must still satisfy every law on a state the old value
says nothing about.

### What a contract is

`contract Vault` is sugar. It declares:

- the record `Vault`, and `Vault.Transient` with the projection `Vault.transient` (`Unit` when
  there are no transient fields);
- the data type `Vault.Call`, one constructor per entry and per view, and one for `receive`
  if declared;
- a def per entry of type `Tx(Vault, T)`, and a pure def per `view`;
- `Vault.step(call) : Tx(Vault, Bytes)`, which refuses ETH on anything not `payable`, runs the
  entry or the view, and encodes the result;
- `Vault.entry(calldata) : Tx(Vault, Bytes)`, which decodes and calls `step`, and reverts on
  an unknown selector or malformed calldata. Empty calldata is `receive`; without one, a plain
  send reverts. This is the def the runtime bytecode implements.

The obligations are stated on `step`. Base lemmas carry them the rest of the way: a decode
that fails is a `Stop`, which keeps anything, and a view's arm ends on the state it started
from.

`init` takes arguments like an entry and is the def the creation code implements. It may not
call out: `Yield` and `Ask` are refused in it. Its obligation is `Keeps` from the empty state,
with clear transient storage, on the balance the address held plus the value sent.

A frame may itself be entered by a read-only call. Its `Env` says so, and carries no value.
In such a frame a write, a log or a `Yield` that pays is a revert with no data, as it is a
fault in the EVM. A `Yield` that pays nothing runs, as it does in the EVM, which passes the
restriction on to the callee. It is still a `Yield`, and a transition sees it as `Called`;
what differs is the answer, which is restricted as an `Ask`'s is: the same state and balance
come back. A reverted frame meets `Keeps` and `Moves`. A frame that changed nothing meets
`Keeps`; `Moves` still checks each of its calls and its end.

Contract code cannot ask whether its frame is read-only: the EVM has no instruction for it,
so the subset rule refuses a read of that field of `Env`, in entries and in views.

The ABI is Solidity's: four-byte selectors (a clash is a compile error), the same encoding,
`event` as logs with indexed topics, `error` as a selector and arguments. `tenet build` writes
the ABI JSON, so ethers, viem and Foundry work.

A `view` is a pure def of the state, the environment and the balance. It cannot write, emit
or call. It yields its value, or in `do Result` notation an error, which is how a view
refuses.

### Laws

- `law`: Bend's, unchanged. A claim about any defs.
- `invariant`: a predicate on the state and balance. Every `invariant` of a contract joins one
  conjunction, `Laws.<Contract>.Inv`. Obligation: `Keeps`.
- `transition`: a relation on a stretch. Obligation: `Moves`, from any state where the
  invariants hold.

Two departures from Bend's surface, both sugar: `if` on a `Bool`, and `match` on a computed
value where the result type does not depend on it. For each branch in an entry the compiler
writes the helper def, and its signature, that Bend makes you write. In proofs, Bend's rule
stands.

### What cannot be written

| Bug class | In Tenet |
| --- | --- |
| Reentrancy, read-only reentrancy | The state at every call out must satisfy every invariant (section 3) |
| Overflow, underflow, division by zero | No implicit arithmetic; each operation is proven, checked or marked wrapping |
| Ignored call result | A failed call reverts, or its `Reply` must be matched (elaborator rule). Two arms that do the same thing still pass |
| `tx.origin`, `delegatecall`, `selfdestruct`, `create` | Not in Base, and not in the backend's opcode type |
| Storage collisions, uninitialised storage pointers | The layout is generated; there are no pointers |
| Missing access control | A `transition` law, proven or the build fails |
| Unbounded loops over storage | Storage maps cannot be iterated; recursion is structural |
| Malformed calldata or return data | Strict decoding, generated from the types, inside the proven def |

Not covered: a wrong or missing law, economic attacks (oracle manipulation, front-running), and
the behaviour of other contracts beyond "anything".

## 5. The guarantee, and what it rests on

If `tenet prove --verdict` accepts, then in the chain model:

- every invariant holds after every script, for every caller, every argument, every reply and
  every order of calls, reentrant ones included (proven for one vault; for any contract, build
  step 2);
- every stretch of every entry obeys every transition (the obligation itself; what follows
  over a script is build step 2);
- every plain `law` holds as stated.

It rests on:

1. **The kernel.** BendTT's consistency proof in Lean (AI-written, machine-checked), Lean's
   own kernel, and Bend's kernel run as the second checker. Tenet's own checker is trusted
   only when `--verdict` is off; a deployment build always runs it.
2. **The translation** from Tenet source to kernel terms, the elaborator's subset rule, and
   the export of the book to the second checker. Unproven. `tenet prove -o x.bendtt` writes
   what that checker read; the backend and `evaluate` read the same book.
3. **The chain model.** That `Run`, the script adversary and the frame rule cover what the EVM
   lets other accounts do, on the pinned fork, and that no account holds more ETH than a word.
   Section 3 lists what is and is not modelled.
4. **Base's models.** That `U256.add` is `ADD`, `Map` is a mapping, `Tx.send` is `CALL`, and
   each precompile is its model.
5. **Keccak** not colliding on the storage slots a contract touches.
6. **The backend:** `lower`, `select`, `assemble`, and the ABI and layout conventions matching
   Solidity's. The laws are proven about the source, not the bytecode. This is the weakest
   link, and section 6 says what is done about it.
7. **The laws** saying what the human meant. The human reads `LAWS.tenet` and the contract's
   header: its state fields and the signatures of its entries. `tenet laws` prints both. Laws
   do not stop an entry the human did not expect, only an entry that breaks a law.

`@unsafe` and unproven foreign defs exist for escape. A build that reaches one fails unless
given `--allow-unsafe`, and then names every law that depends on it in the manifest.

Each build writes a manifest: the hash of every law's text, the axioms and unsafe defs reached,
the fork, the compiler version, the hash of the bytecode, and how far the backend was checked
(tested, or validated). Builds are reproducible, so anyone can recompile, re-prove and compare
with the code on chain.

## 6. The compiler, in Silk

One executable, `tenet`, built as a Silk package. `sketch/` holds the data model and every
stage's signature; `silk check` accepts it.

```
source ─parse─▶ Syntax ─elaborate─▶ Book ─check─▶ ok ─lower─▶ Program ─select─▶ Instructions ─assemble─▶ bytes
                                     │                                                                     │
                                     ├─exportKernel─▶ .bendtt                                              │
                                     └─evaluate─▶ Outcome  ═════════════ compared ═════════════  execute ◀─┘
```

| Stage | Does | Sketch |
| --- | --- | --- |
| `parse` | Indentation-aware lexer, recursive descent. Recovers, so the editor keeps a tree | `pipeline.silk` |
| `elaborate` | Removes every sugar: datatypes to pairs and labels, `match` to case trees, `do` to binds, `contract` to its defs. Instantiates templates, so the book is closed BendTT. Enforces the contract subset | `pipeline.silk` |
| `check` | BendTT's rules, ported exactly so that `--verdict` accepts what `check` accepts: bidirectional typing with a step budget, then the live check | `kernel.silk` |
| `exportKernel` | The book as BendTT text | `pipeline.silk` |
| `lower` | Drops types and what running code never computes with, converts closures, resolves the `Tx` continuations to straight-line code, plans storage | `pipeline.silk` |
| `select` | Stack scheduling per function; spills to memory past `DUP16` | `evm.silk` |
| `assemble` | Label layout by fixed point, `PUSH` sizing, creation code | `evm.silk` |
| `evaluate` | The kernel term `Tx.run(Contract.entry(calldata), env, s, bal)`, run by the checker's evaluator, with Base's hashes and precompiles computed for real | `pipeline.silk` |
| `project` | The storage slots of a state, by the contract's layout | `pipeline.silk` |
| `execute` | The bytecode, on the built-in EVM, from the projected slots | `pipeline.silk` |

Decisions the sketch records:

- **Terms live in an arena** and refer to each other by `u32` id, as the Silk compiler's own
  syntax tree does. Ids make hash-consing and a conversion cache cheap.
- **`Term` is BendTT's 19 forms and nothing else.** Any Tenet feature the kernel would need a
  new form for is refused.
- **Base's arithmetic is not opaque.** Proofs unfold it. The backend knows which defs to emit
  as opcodes from a mark the kernel never reads.
- **`Opcode` has no `DELEGATECALL`, `SELFDESTRUCT`, `CALLCODE`, `ORIGIN`, `CREATE` or
  `CREATE2`.** A pass cannot emit what the type lacks.
- **A test `Case` starts from a state, not from slots.** A map's slot is a hash of its key, so
  slots can be computed from a state and a state cannot be recovered from slots. A case holds
  a state as a term, a balance, and frames with the adversary's answers to their calls out
  (reply, forced ETH, frames that run inside).
- **An `Outcome` is everything the chain can see of a frame:** returned bytes, storage,
  transient storage, balance, logs, and each call out with whether it was read-only and with
  the storage, transient storage and balance foreign code could read at that moment. So a backend that caches a storage read across a call, or
  shows a different state at a read-only call, is caught.
- **A `Primitive` holds a pure `Operator`, not an opcode.** `Yield` and `Ask` are the only nodes
  that can call, and `Environment` the only one that reads the frame.
- **`Word` is in the compiler.** Silk's widest integer is `u64`. The sketch has four limbs and
  a tested wrapping add; the rest is to write.

Needed from Silk's standard library:

- **Keccak-256.** `silk.crypto.sha3` has the permutation and a private `pad(state, rate, suffix)`,
  and says in its own docs that SHA-3 is not Ethereum's Keccak. A public `Keccak256` is that
  code with suffix `0x01`. Selectors, event topics and map slots all need it.
- For the built-in EVM's precompiles: `sha2` and `ripemd160` exist. `secp256k1` has no key
  recovery and `blake2b` no bare compression function (a reviewer checked), and there is no
  pairing or KZG code. Those precompiles start as unsupported, and a test that needs one is
  reported as skipped, never as passed.

**Trusting the backend.** The first version does not prove the backend. It does this:

1. No optimiser across functions. `lower` and `select` are small and direct.
2. The yardstick is the checked book, not the lowered program: `evaluate` never runs `lower`,
   so it can show `lower` wrong. Every build runs `evaluate` and `execute` on generated cases
   and fails on a difference in outcome, with one exception: the bytecode may revert for lack
   of gas or stack where the source does not. Cases include frames entered by a read-only
   call: such a frame is sent no value, the frames that run inside it are read-only too, and
   no ETH is forced in while it runs. The same holds for the answer to an `Ask` made from any
   frame. The laws are also run as properties on the bytecode.
3. The built-in EVM shares `Word` with the compiler, so it is not an independent witness. CI
   runs it against Ethereum's published state tests, and runs the same frames on an independent
   EVM.

The end state is translation validation per build: a checker proves that the bytecode refines
the kernel term of `entry` (and the creation code that of `init`): at every point foreign code
can look, the two show the same thing, or the bytecode has reverted for lack of gas or stack.
That removes code generation from the trusted list. The conventions both sides are compared
under (the ABI, the layout) stay on it. Validating against the lowered program would remove
less, since `lower` would stay trusted.

One fork is supported at a time and is recorded in the manifest. The first is Cancun
(`PUSH0`, `MCOPY`, transient storage).

## 7. Build order

Ordered by what depends on what, and by which assumption is most likely to be wrong. Steps 1
and 2 are written in Bend, before any Tenet tool exists. Step 3 does not depend on them.

1. **Base, in Bend, under both checkers.** Install Lean and run `--verdict` on the spikes
   first: the plan rests on the proven kernel accepting them. Then `Num`, `Word(256n)` and its
   bridge lemmas, the trie `Map` with `Map.sum`, ABI decoding of `Bytes`, and the vault of
   section 2 with all four laws proven. If these proofs are unreasonable to write, the design
   changes here.
2. **The generic theorems.** `sound` and `deployed` for any contract, with `Emit`, typed
   replies, a bounded balance, an `init` that is a `Tx`, invariants of kind `Type`, and a
   statement over the whole trace; the trace theorem for `Moves`; guards, and a flash loan
   built on one. A reviewer's scratch test suggests templates carry the generic form.
3. **Word, Keccak-256, the assembler and the built-in EVM in Silk**, with a hand-assembled
   vault, checked against the state tests and an independent EVM.
4. Parser and elaborator; then the kernel checker; then Base moves to Tenet.
5. `lower`, `select`, the ABI and layout, `evaluate`, the differential check.
6. Translation validation.
7. Manifest, ABI JSON, source maps, the language server.

## 8. Decisions that are yours

The council's view is given where it differs from the recommendation or adds to it.

1. **Bend's kernel unchanged** (recommended, and all three reviewers agree) or a calculus of
   our own. Unchanged buys a proven second checker and spikes that already run. It ties the
   logic to a young theory. It holds only if step 1 passes `--verdict`.
2. **Bend's syntax** (recommended, all three agree) or a Silk-shaped one.
3. **Reentrancy by invariant, no built-in lock** (recommended, all three agree), or a lock on
   every contract.
4. **Solidity's storage layout and ABI, exactly** (recommended, all three agree), or our own.
5. **What a build without translation validation may be used for.** Two reviewers say such a
   build must not be a deployment build. One says it may, if the manifest says "backend
   tested, not proven". Recommended: the compiler always writes the bytecode and the manifest
   states which it is; `tenet build --release` refuses a build that is only tested.
