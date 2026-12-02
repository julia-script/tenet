# An erased argument is not evidence. `sub_proven` takes an erased proof that
# b <= a; `cheat` passes it a term of the empty type, built in dead code
# where Bend does not check affinity, and Bend accepts the file. So a
# proof that licenses a missing runtime check must be a live argument.
# (Counter-example from the council review, round 1.)

import Base

type Bad is Type:
  MkBad{f: Bad -> Empty}

def app(b: Bad, x: Bad) -> Empty:
  match b:
    case MkBad{f}:
      f(x)

def efq(-P: Type, e: Empty) -> P:
  match e:

def LE(a: Nat, b: Nat) -> Data:
  match a b:
    case 0n b0:
      Unit
    case 1n+a1 0n:
      Empty
    case 1n+a1 1n+b1:
      LE(a1, b1)

# the "proven" spelling: an erased proof that b <= a, then a bare subtraction
def sub_proven(a: Nat, b: Nat, -fits: LE(b, a)) -> Nat:
  Nat.sub(a, b)

# 1 - 5 with a "proof" that 5 <= 1
def cheat() -> Nat:
  sub_proven(1n, 5n, efq(LE(5n, 1n), app(MkBad{b => app(b, b)}, MkBad{b => app(b, b)})))

def main() -> Nat:
  cheat()
