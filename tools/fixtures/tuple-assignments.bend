import Base

def choose(-A: Type, h: (A & A) & (A & A), use: A -> A -> A) -> A:
  (first,second) = h
  (u,v) = first
  (w,x) = second
  use(v,w)

def choose_right(a: Nat,b: Nat) -> Nat: b
def selects() -> {choose(Nat,((1n,2n),(3n,4n)),choose_right) == 3n : Nat}: {==}

def witness(h: (Nat & Nat) & Sigma<&1,&1,Nat,x => {x == 3n : Nat}>) -> Nat:
  (first,second) = h
  (left,right) = first
  (n,same) = second
  n

def witness_value() -> {witness(((1n,2n),(3n,{==}))) == 3n : Nat}: {==}
