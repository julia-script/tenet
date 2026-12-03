import Base
type Box is Data:
  Left{x: Nat}
  Right{x: Nat}
def value(x: Box) -> Nat:
  match x:
    case Left{a}: a
    case Right{b}: b
def classify(p: Box,v: Nat,t: Bool) -> Nat:
  match p t:
    case Left{a} True{}: a
    case fallback response: Nat.add(value(fallback),v)
def fallback_case(+v: Nat,+n: Nat) -> {classify(Right{n},v,False{}) == Nat.add(n,v) : Nat}: {==}
def middle_case(+v: Nat,+n: Nat) -> {classify(Left{n},v,False{}) == Nat.add(n,v) : Nat}: {==}
