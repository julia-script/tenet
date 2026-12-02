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

# A transition law
# ----------------
# What a stretch does as it ends: the run is over, or it makes a call
# that may change things and pays `value` with it, or it makes a
# read-only call.
type Out is Data:
  Ended{}
  Called{value: Nat}
  Asked{}

# Moves(I, tr, R, a, bal, t): every stretch of the run t relates the
# state it starts from, the state it shows to foreign code, and what it
# does there, by R. A stretch starts where the entry is called, after a
# call that went through, or after a read-only call. It ends at the
# next call that goes through, at the next read-only call, or at the
# end of the run.
# A call that fails is rolled back, so it ends no stretch: the run goes
# on from the state and balance it had, still in the same stretch.
def Moves(-S: Type, I: S -> Nat -> Type, tr: S -> Bool, R: S -> S -> Out -> Type, a: S, bal: Nat, t: Run<S>) -> Type:
  match t:
    case Over{state}:
      R(a, state, Ended{})
    case Stop{}:
      Unit
    case Yield{state, value, next}:
      ((LE(value, bal) -> R(a, state, Called{value}))
      & ((LE(value, bal) -> @s2: S -> @bal2: Nat -> I(s2, bal2) -> {tr(s2) == tr(state) : Bool} -> Moves(S, I, tr, R, s2, bal2, next(s2, bal2, Good{})))
      & Moves(S, I, tr, R, a, bal, next(state, bal, Bad{}))))
    case Ask{state, next}:
      (R(a, state, Asked{})
      & (@r: Reply -> Moves(S, I, tr, R, state, bal, next(state, bal, r))))

# LAW: every payment is covered by a drop in what the vault owes, within
# the stretch that makes it. (The end of a run and a read-only call pay
# nothing; the end of a run may raise what is owed: that is a deposit.)
def Covered(a: Vault, b: Vault, out: Out) -> Type:
  match a b out:
    case Vault{owed_a, la} Vault{owed_b, lb} Ended{}:
      Unit
    case Vault{owed_a, la} Vault{owed_b, lb} Called{v}:
      LE(Nat.add(v, owed_b), owed_a)
    case Vault{owed_a, la} Vault{owed_b, lb} Asked{}:
      Unit

def LE.refl(a: Nat) -> LE(a, a):
  match a:
    case 0n:
      Unit{}
    case 1n+p:
      LE.refl(p)

def LE.succ(a: Nat, b: Nat, h: LE(a, b)) -> LE(a, 1n+b):
  match a b:
    case 0n b0:
      Unit{}
    case 1n+a1 0n:
      match h:
    case 1n+a1 1n+b1:
      LE.succ(a1, b1, h)

def LE.less(+a: Nat, +m: Nat) -> LE(Nat.sub(a, m), a):
  match a m:
    case 0n m0:
      Unit{}
    case 1n+a1 0n:
      LE.refl(a1)
    case 1n+a1 1n+m1:
      LE.succ(Nat.sub(a1, m1), a1, LE.less(a1, m1))

def Covered.end(s: Vault) -> Covered(s, s, Ended{}):
  match s:
    case Vault{owed, locked}:
      Unit{}

# paying m out of a leaves a - m: together they are at most a
def LE.paid(m: Nat, a: Nat, h: LE(m, a)) -> LE(Nat.add(m, Nat.sub(a, m)), a):
  match m a:
    case 0n 0n:
      Unit{}
    case 0n 1n+a1:
      LE.refl(a1)
    case 1n+m1 0n:
      match h:
    case 1n+m1 1n+a1:
      LE.paid(m1, a1, h)

# A run that pays twice out of one drop does not check: the second
# payment starts a new stretch, and nothing was lowered in it.
def twice.end(s2: Vault, r: Reply) -> Run<Vault>:
  match r:
    case Good{}:
      Yield{s2, 1n, s3 => bal3 => r3 => Over{s3}}
    case Bad{}:
      Stop{}

def twice(s: Vault) -> Run<Vault>:
  match s:
    case Vault{1n+owed, locked}:
      Yield{Vault{owed, locked}, 1n, s2 => bal2 => r => twice.end(s2, r)}
    case Vault{0n, locked}:
      Stop{}

def twice_moves.end(+s2: Vault, -bal2: Nat, r: Reply) -> Moves(Vault, Solvent, Tr, Covered, s2, bal2, twice.end(s2, r)):
  match r:
    case Good{}:
      (can => ?second_payment, can => s3 => bal3 => inv3 => same => Covered.end(s3), Covered.end(s2))
    case Bad{}:
      Unit{}

def main() -> Nat:
  0n
