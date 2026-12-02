# Tenet

A proof language for EVM contracts, modelled on [Bend 2](https://github.com/bendlang/bend):
a human writes laws, the code and proofs are written by anyone, and the compiler refuses to
produce bytecode until every law has a proof. The compiler will be written in Silk.

This folder is a design with evidence. No Tenet tool exists yet.

| Path | What it is |
| --- | --- |
| `DESIGN.md` | The design, revision 7. Start with the Status table; section 7 is the build order, section 8 the open decisions |
| `spike/*.bend` | The chain model and its proofs, in real Bend. Four files check; `dao.bend` and `twice.bend` are meant to fail |
| `sketch/` | The compiler's data model and stage signatures as a Silk package. Only 256-bit add has a body |

## Checking it

Bend spikes, against Bend at commit `6180be5` (needs `bun`):

```sh
git clone https://github.com/bendlang/bend /tmp/bend && git -C /tmp/bend checkout 6180be5
for f in chain dao transition twice monad erased; do
  printf '%s: ' $f
  HOME=/tmp/bend-home bun /tmp/bend/bend2/main.ts spike/$f.bend --check-only | grep PROOFS
done
```

Expected:

```
chain: ALL PROOFS CHECK
dao: SOME PROOFS FAIL
transition: ALL PROOFS CHECK
twice: SOME PROOFS FAIL
monad: ALL PROOFS CHECK
erased: ALL PROOFS CHECK
```

`dao.bend` must fail with the open goal `?at_the_call`, and `twice.bend` with `?second_payment`.
Without the `HOME` override Bend creates `~/.bend`.

Silk sketch, with Silk `0.1.0-dev.109+17bfab96ada9`:

```sh
cd sketch && silk check && silk run
```

Expected: `Finished tenet-sketch`, five modules in the package, exit 0. `silk check` reads only
modules in the import graph, which is why `main.silk` imports `pipeline`.

## Not done

- `--verdict` (Bend's Lean-proven kernel) has not been run on the spikes. It needs Lean 4.34.
  Build step 1 starts with it, because the plan rests on that kernel accepting them.
- The spikes use unary `Nat`, an unbounded balance and a two-field state. `Num`, `Word(256n)`,
  the trie `Map` and the any-contract theorems are build steps 1 and 2.
- Locks are a candidate rule. Three wordings were broken in review; do not state one as design
  before its soundness proof checks in Bend.
- No Tenet example in `DESIGN.md` has been parsed by anything.

## Bend rules that cost time

- Constructor names are global across types. Base already owns `Done`, `Fail`, `Some`.
- `match` and a destructuring `let` work only on a parameter or a pattern variable, never on a
  computed value. A helper def cannot call back, since there is no mutual recursion. To case
  on a computed value inside a recursive proof, pass a motive and two continuations to a small
  eliminator def (`LE.split` in `chain.bend`).
- `+x` needs the binder's declared type to have kind `Data`. `A & B` has kind `Type`, so a
  copyable pair needs its own `Data` datatype (`Both` in `chain.bend`).
- A monadic `bind` that recurses through a tree's `next` field fails the termination check.
  `monad.bend` writes the monad with its continuation instead.
- An erased argument (`-x`) is not evidence: dead code can inhabit any type. See `erased.bend`.

## Silk gaps the compiler will meet

- No integer wider than `u64`; `Word` is four `u64` limbs.
- `silk.crypto.sha3` has Keccak-f but no public Keccak-256.
- `secp256k1` has no key recovery, and `blake2b` no bare compression function.
- A type named `Intrinsic` clashes with a sealed Silk name (`SEM0016`); the sketch uses
  `Emission`.
