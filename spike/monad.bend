import Base

type Reply is Data:
  Good{}
  Bad{}

# What a frame is told when it is called.
type Env is Data:
  Env{caller: Nat, value: Nat}

# An entry's run, as a tree (see chain.bend).
type Run<-S: Type, -A: Type> is Type:
  Over{state: S, value: A}
  Stop{}
  Yield{state: S, pay: Nat, next: S -> Nat -> Reply -> Run<S, A>}
  Ask{state: S, next: S -> Nat -> Reply -> Run<S, A>}

# An action: given the frame's environment, the state, the balance and
# what to do next, the tree. Written with its continuation, so bind
# needs no recursion.
def Tx(S: Type, A: Type) -> Type:
  @-R: Type -> Env -> S -> Nat -> (A -> S -> Nat -> Run<S, R>) -> Run<S, R>

def Tx.pure(-S: Type, -A: Type, x: A) -> Tx(S, A):
  R => e => s => b => k => k(x, s, b)

def Tx.bind(-S: Type, -A: Type, -B: Type, m: Tx(S, A), f: A -> Tx(S, B)) -> Tx(S, B):
  R => +e => s => b => k => m(R, e, s, b, a => s2 => b2 => f(a)(R, e, s2, b2, k))

def Env.caller_of(e: Env) -> Nat:
  match e:
    case Env{caller, value}:
      caller

# who called this frame
def Tx.caller(-S: Type) -> Tx(S, Nat):
  R => e => s => b => k => k(Env.caller_of(e), s, b)

# the contract's balance, now
def Tx.balance(-S: Type) -> Tx(S, Nat):
  R => e => s => +b => k => k(b, s, b)

# pay `pay` to `to`; the reply says whether it went through
def Tx.try_send(-S: Type, to: Nat, pay: Nat) -> Tx(S, Reply):
  R => e => s => b => k => Yield{s, pay, s2 => b2 => rep => k(rep, s2, b2)}

# a read-only call
def Tx.ask(-S: Type, to: Nat) -> Tx(S, Reply):
  R => e => s => b => k => Ask{s, s2 => b2 => rep => k(rep, s2, b2)}

def Tx.stop(-S: Type, -A: Type) -> Tx(S, A):
  R => e => s => b => k => Stop{}

def Tx.run(-S: Type, -A: Type, m: Tx(S, A), e: Env, s: S, bal: Nat) -> Run<S, A>:
  m(A, e, s, bal, a => s2 => b2 => Over{s2, a})

type Vault is Data:
  Vault{owed: Nat}

def Vault.owed.read(-R: Type, s: Vault, b: Nat, k: Nat -> Vault -> Nat -> Run<Vault, R>) -> Run<Vault, R>:
  match s:
    case Vault{+owed}:
      k(owed, Vault{owed}, b)

def Vault.owed.get() -> Tx(Vault, Nat):
  R => e => s => b => k => Vault.owed.read(R, s, b, k)

def Vault.owed.set(v: Nat) -> Tx(Vault, Unit):
  R => e => s => b => k => k(Unit{}, Vault{v}, b)

def paid(r: Reply) -> Tx(Vault, Unit):
  match r:
    case Good{}:
      Tx.pure(Vault, Unit, Unit{})
    case Bad{}:
      Tx.stop(Vault, Unit)

def withdraw(+amount: Nat) -> Tx(Vault, Unit):
  do Tx<Vault, Unit>:
    +who : Nat <- Tx.caller(Vault)
    owed : Nat <- Vault.owed.get()
    Vault.owed.set(Nat.sub(owed, amount))
    r : Reply <- Tx.try_send(Vault, who, amount)
    paid(r)

# the tree of withdraw(2n), called by account 7n, on a vault that owes
# 5n and holds 9n: it lowers owed to 3n, then yields 2n
def main() -> Run<Vault, Unit>:
  Tx.run(Vault, Unit, withdraw(2n), Env{7n, 0n}, Vault{5n}, 9n)
