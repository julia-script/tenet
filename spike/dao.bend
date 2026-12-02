import Base

# What a foreign call answers.
type Reply is Data:
  Good{}
  Bad{}

# An entry's run, as a tree. It ends, or reverts, or calls out.
# Yield is a call that may change things: it hands the state to foreign
# code and goes on with the state and the balance that come back.
# Ask is a read-only call: foreign code may look, and may not touch.
type Run<-S: Type> is Type:
  Over{state: S}
  Stop{}
  Yield{state: S, value: Nat, next: S -> Nat -> Reply -> Run<S>}
  Ask{state: S, next: S -> Nat -> Reply -> Run<S>}

def LE(a: Nat, b: Nat) -> Data:
  match a b:
    case 0n b0:
      Unit
    case 1n+a1 0n:
      Empty
    case 1n+a1 1n+b1:
      LE(a1, b1)

# Keeps(I, bal, t): the tree t, started with balance bal, has the
# invariant I at every point where foreign code can look.
# At a call there are two futures. If the call goes through (so the
# contract could afford it), foreign code sees the state handed out, and
# any state that satisfies I may come back. If it fails, everything it
# did is rolled back: the run goes on from the state and balance it had.
# tr reads the transient part of a state. A run must end with it as the
# frame found it (t0), and foreign code hands the state back with the
# transient part it was given: every frame it ran obeyed the same rule.
def Keeps(-S: Type, I: S -> Nat -> Type, tr: S -> Bool, t0: Bool, bal: Nat, t: Run<S>) -> Type:
  match t:
    case Over{state}:
      (I(state, bal) & {tr(state) == t0 : Bool})
    case Stop{}:
      Unit
    case Yield{state, value, next}:
      ((LE(value, bal) -> I(state, Nat.sub(bal, value)))
      & ((LE(value, bal) -> @s2: S -> @bal2: Nat -> I(s2, bal2) -> {tr(s2) == tr(state) : Bool} -> Keeps(S, I, tr, t0, bal2, next(s2, bal2, Good{})))
      & Keeps(S, I, tr, t0, bal, next(state, bal, Bad{}))))
    case Ask{state, next}:
      (I(state, bal) & (@r: Reply -> Keeps(S, I, tr, t0, bal, next(state, bal, r))))

# The contract
# ------------

# `locked` stands for the vault's transient storage. This vault never
# writes it; the model and the proof carry it all the same.
type Vault is Data:
  Vault{owed: Nat, locked: Bool}

def Vault.init() -> Vault:
  Vault{0n, False{}}

def Solvent(s: Vault, bal: Nat) -> Data:
  match s:
    case Vault{owed, locked}:
      LE(owed, bal)

def Tr(s: Vault) -> Bool:
  match s:
    case Vault{owed, locked}:
      locked

def le_check(a: Nat, b: Nat) -> Maybe<&2, LE(a, b)>:
  match a b:
    case 0n b0:
      Some{Unit{}}
    case 1n+a1 0n:
      None{}
    case 1n+a1 1n+b1:
      le_check(a1, b1)

# a failed payment reverts the withdrawal
def withdraw.end(s2: Vault, r: Reply) -> Run<Vault>:
  match r:
    case Good{}:
      Over{s2}
    case Bad{}:
      Stop{}

# lower what is owed, THEN pay
def withdraw.go(owed: Nat, locked: Bool, +amount: Nat, c: Maybe<&2, LE(amount, owed)>) -> Run<Vault>:
  match c:
    case None{}:
      Stop{}
    case Some{ok}:
      Yield{Vault{Nat.sub(owed, amount), locked}, amount, s2 => bal2 => r => withdraw.end(s2, r)}

def withdraw(s: Vault, +amount: Nat) -> Run<Vault>:
  match s:
    case Vault{+owed, locked}:
      withdraw.go(owed, locked, amount, le_check(amount, owed))

# The DAO bug: pay first, lower what is owed after, from the value read
# before the call
def bad.end(owed: Nat, locked: Bool, amount: Nat, r: Reply) -> Run<Vault>:
  match r:
    case Good{}:
      Over{Vault{Nat.sub(owed, amount), locked}}
    case Bad{}:
      Stop{}

def bad.go(+owed: Nat, +locked: Bool, +amount: Nat, c: Maybe<&2, LE(amount, owed)>) -> Run<Vault>:
  match c:
    case None{}:
      Stop{}
    case Some{ok}:
      Yield{Vault{owed, locked}, amount, s2 => bal2 => r => bad.end(owed, locked, amount, r)}

def bad_keeps.go(+owed: Nat, +locked: Bool, +bal: Nat, +amount: Nat, -t0: Bool, +inv: LE(owed, bal), c: Maybe<&2, LE(amount, owed)>) -> Keeps(Vault, Solvent, Tr, t0, bal, bad.go(owed, locked, amount, c)):
  match c:
    case None{}:
      Unit{}
    case Some{ok}:
      (can => ?at_the_call, can => s2 => bal2 => inv2 => back => ?after_the_call, Unit{})

def main() -> Nat:
  0n
