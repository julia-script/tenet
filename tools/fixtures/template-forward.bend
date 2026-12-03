import Base
def first(~x: Nat,~y: Nat,k: Unit) -> Nat: x
def relay(~a: Nat,~b: Nat,k: Unit) -> Nat: first(b,a,k)
def swap_one() -> {relay(0n,2n,Unit{}) == 2n : Nat}: {==}
def swap_two() -> {relay(3n,0n,Unit{}) == 0n : Nat}: {==}
def with_constant(~n: Nat,k: Unit) -> Nat: first(n,4n,k)
def nested(~n: Nat,k: Unit) -> Nat: relay(n,0n,k)
def kept_constant() -> {with_constant(7n,Unit{}) == 7n : Nat}: {==}
def used_nested() -> {nested(3n,Unit{}) == 0n : Nat}: {==}
def relation(-n: Nat,k: Nat) -> Data: {n == k : Nat}
def Requirement(~n: Nat,k: Nat) -> Data: relation(n,k)
def preserve(~n: Nat,+k: Nat,p: Requirement(n,k)) -> Requirement(n,k): p
def evidence() -> Requirement(7n,7n): preserve(7n,7n,{==})
def family(which: Bool) -> Data:
  match which:
    case True{}: Unit
    case False{}: Empty
def Selected(~which: Bool) -> Data: family(which)
def keep_selected(~which: Bool,p: Selected(which)) -> Selected(which): p
def selected_unit() -> Selected(True{}): keep_selected(True{},Unit{})
