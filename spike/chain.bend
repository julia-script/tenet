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

# The law
# -------

law withdraw_keeps:
  for +s: Vault
  for +bal: Nat
  for +amount: Nat
  for -t0: Bool
  for inv: Solvent(s, bal)
  for same: {Tr(s) == t0 : Bool}
  Keeps(Vault, Solvent, Tr, t0, bal, withdraw(s, amount))

# The proof
# ---------

def LE.sub(a: Nat, b: Nat, m: Nat, ab: LE(a, b)) -> LE(Nat.sub(a, m), Nat.sub(b, m)):
  match a b m:
    case 0n b0 m0:
      Unit{}
    case 1n+a1 0n m0:
      match ab:
    case 1n+a1 1n+b1 0n:
      ab
    case 1n+a1 1n+b1 1n+m1:
      LE.sub(a1, b1, m1, ab)

def withdraw_keeps.go(+owed: Nat, -locked: Bool, +bal: Nat, +amount: Nat, -t0: Bool, +inv: LE(owed, bal), same: {locked == t0 : Bool}, c: Maybe<&2, LE(amount, owed)>) -> Keeps(Vault, Solvent, Tr, t0, bal, withdraw.go(owed, locked, amount, c)):
  match c:
    case None{}:
      Unit{}
    case Some{ok}:
      (can => LE.sub(owed, bal, amount, inv),      # what it hands out is solvent
       can => s2 => bal2 => inv2 => back => (inv2, Equal.trans(Bool, Tr(s2), locked, t0, back, same)),   # and so is what comes back
       Unit{})                                     # a failed payment reverts

def withdraw_keeps(s, bal, amount, t0, inv, same):
  match s:
    case Vault{+owed, locked}:
      withdraw_keeps.go(owed, locked, bal, amount, t0, inv, same, le_check(amount, owed))

# The chain model
# ---------------

type Acct is Data:
  Acct{state: Vault, bal: Nat}

def Acct.bal_of(a: Acct) -> Nat:
  match a:
    case Acct{state, bal}:
      bal

def Acct.state_of(a: Acct) -> Vault:
  match a:
    case Acct{state, bal}:
      state

def Acct.credit(a: Acct, pay: Nat) -> Acct:
  match a:
    case Acct{state, bal}:
      Acct{state, Nat.add(pay, bal)}

def Acct.debit(a: Acct, st: Vault, v: Nat) -> Acct:
  match a:
    case Acct{state, bal}:
      Acct{st, Nat.sub(bal, v)}

type Msg is Data:
  Withdraw{amount: Nat}
  Deposit{}

def step(s: Vault, pay: Nat, m: Msg) -> Run<Vault>:
  match s m:
    case Vault{owed, locked} Withdraw{+amount}:
      withdraw(Vault{owed, locked}, amount)
    case Vault{owed, locked} Deposit{}:
      Over{Vault{Nat.add(pay, owed), locked}}

def Acct.step(a: Acct, pay: Nat, m: Msg) -> Run<Vault>:
  match a:
    case Acct{state, bal}:
      step(state, pay, m)

# What the rest of the chain does, written down in advance.
# As a list of transactions:
#   STx    one call into the contract; `inside` answers its calls out
#   SGift  ETH forced in between transactions
# As a list of answers to calls out:
#   SGood  the call went through: `inner` are the calls made back into
#          the contract meanwhile, `gift` the ETH that came with them
#   SBad   the call failed, and everything it did was rolled back
#   SSaid  the answer to a read-only call
type Script is Data:
  SEnd{}
  STx{msg: Msg, pay: Nat, inside: Script, after: Script}
  SGift{gift: Nat, after: Script}
  SGood{inner: Script, gift: Nat, rest: Script}
  SBad{rest: Script}
  SSaid{reply: Reply, rest: Script}

# a reverted run changes nothing
def keep(r: Maybe<&2, Acct>, a: Acct) -> Acct:
  match r:
    case None{}:
      a
    case Some{x}:
      x

# a call the contract cannot afford does not go through; a script that
# says it did describes nothing real, and is cut off
def afford(-v: Nat, -b: Nat, c: Maybe<&2, LE(v, b)>, t: Run<Vault>) -> Run<Vault>:
  match c:
    case None{}:
      Stop{}
    case Some{ok}:
      t

# job None: run the script's transactions from account a.
# job Some{t}: run the tree t with balance a.bal; the script answers.
def go(sc: Script, job: Maybe<&1, Run<Vault>>, +a: Acct) -> Maybe<&2, Acct>:
  match sc job:
    case SEnd{} None{}:
      Some{a}
    case STx{msg, +pay, inside, after} None{}:
      go(after, None{}, keep(go(inside, Some{Acct.step(a, pay, msg)}, Acct.credit(a, pay)), a))
    case SGift{gift, after} None{}:
      go(after, None{}, Acct.credit(a, gift))
    case SGood{inner, gift, rest} None{}:
      Some{a}
    case SBad{rest} None{}:
      Some{a}
    case SSaid{reply, rest} None{}:
      Some{a}
    case SEnd{} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case STx{msg, pay, inside, after} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case SGift{gift, after} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case SGood{inner, gift, rest} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case SBad{rest} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case SSaid{reply, rest} Some{Over{s1}}:
      Some{Acct{s1, Acct.bal_of(a)}}
    case SEnd{} Some{Stop{}}:
      None{}
    case STx{msg, pay, inside, after} Some{Stop{}}:
      None{}
    case SGift{gift, after} Some{Stop{}}:
      None{}
    case SGood{inner, gift, rest} Some{Stop{}}:
      None{}
    case SBad{rest} Some{Stop{}}:
      None{}
    case SSaid{reply, rest} Some{Stop{}}:
      None{}
    case SEnd{} Some{Yield{st, v, next}}:
      None{}
    case STx{msg, pay, inside, after} Some{Yield{st, v, next}}:
      None{}
    case SGift{gift, after} Some{Yield{st, v, next}}:
      None{}
    case SGood{inner, +gift, rest} Some{Yield{+st, +v, next}}:
      +mid = keep(go(inner, None{}, Acct.debit(a, st, v)), Acct.debit(a, st, v))
      go(rest, Some{afford(v, Acct.bal_of(a), le_check(v, Acct.bal_of(a)), next(Acct.state_of(mid), Acct.bal_of(Acct.credit(mid, gift)), Good{}))}, Acct.credit(mid, gift))
    case SBad{rest} Some{Yield{st, v, next}}:
      go(rest, Some{next(st, Acct.bal_of(a), Bad{})}, a)
    case SSaid{reply, rest} Some{Yield{st, v, next}}:
      None{}
    case SEnd{} Some{Ask{st, next}}:
      None{}
    case STx{msg, pay, inside, after} Some{Ask{st, next}}:
      None{}
    case SGift{gift, after} Some{Ask{st, next}}:
      None{}
    case SGood{inner, gift, rest} Some{Ask{st, next}}:
      None{}
    case SBad{rest} Some{Ask{st, next}}:
      None{}
    case SSaid{reply, rest} Some{Ask{st, next}}:
      go(rest, Some{next(st, Acct.bal_of(a), reply)}, a)

# Soundness: the invariant survives every script
# ----------------------------------------------

def Good(a: Acct) -> Data:
  match a:
    case Acct{state, bal}:
      Solvent(state, bal)

# two facts, as data: a proof that is used on both sides of a revert
type Both<-A: Data, -B: Data> is Data:
  Both{fst: A, snd: B}

# after a run: the invariant, and the transient part the run started with
def Post(r: Maybe<&2, Acct>, t0: Bool) -> Type:
  match r:
    case None{}:
      Unit
    case Some{x}:
      Both<Good(x), {Tr(Acct.state_of(x)) == t0 : Bool}>

# what a run needs to start: the invariant, to run transactions...
def PreInv(job: Maybe<&1, Run<Vault>>, a: Acct, t0: Bool) -> Data:
  match job:
    case None{}:
      Both<Good(a), {Tr(Acct.state_of(a)) == t0 : Bool}>
    case Some{t}:
      Unit

# ...or a tree that keeps it, to run a tree
def PreKeeps(job: Maybe<&1, Run<Vault>>, a: Acct, t0: Bool) -> Type:
  match job:
    case None{}:
      Unit
    case Some{t}:
      Keeps(Vault, Solvent, Tr, t0, Acct.bal_of(a), t)

def LE.succ(a: Nat, b: Nat, h: LE(a, b)) -> LE(a, 1n+b):
  match a b:
    case 0n b0:
      Unit{}
    case 1n+a1 0n:
      match h:
    case 1n+a1 1n+b1:
      LE.succ(a1, b1, h)

def LE.gift(+g: Nat, +a: Nat, +b: Nat, h: LE(a, b)) -> LE(a, Nat.add(g, b)):
  match g:
    case 0n:
      h
    case 1n+g1:
      LE.succ(a, Nat.add(g1, b), LE.gift(g1, a, b, h))

def LE.both(p: Nat, -a: Nat, -b: Nat, h: LE(a, b)) -> LE(Nat.add(p, a), Nat.add(p, b)):
  match p:
    case 0n:
      h
    case 1n+p1:
      LE.both(p1, a, b, h)

def keep_good(r: Maybe<&2, Acct>, -a: Acct, -t0: Bool, pr: Post(r, t0), ga: PreInv(None{}, a, t0)) -> PreInv(None{}, keep(r, a), t0):
  match r:
    case None{}:
      ga
    case Some{x}:
      pr

# the two facts about the vault that soundness needs:
# its invariant survives ETH that arrives unasked...
def gift_good(m: Acct, +g: Nat, -t0: Bool, gm: PreInv(None{}, m, t0)) -> PreInv(None{}, Acct.credit(m, g), t0):
  match m:
    case Acct{Vault{+owed, locked}, +bal}:
      Both{inv, same} = gm
      Both{LE.gift(g, owed, bal, inv), same}

# ...and every entry keeps it
def step_keeps(a: Acct, +pay: Nat, m: Msg, -t0: Bool, ga: PreInv(None{}, a, t0)) -> Keeps(Vault, Solvent, Tr, t0, Acct.bal_of(Acct.credit(a, pay)), Acct.step(a, pay, m)):
  match a m:
    case Acct{Vault{+owed, locked}, +bal} Withdraw{+amount}:
      Both{inv, same} = ga
      withdraw_keeps(Vault{owed, locked}, Nat.add(pay, bal), amount, t0, LE.gift(pay, owed, bal, inv), same)
    case Acct{Vault{+owed, locked}, +bal} Deposit{}:
      Both{inv, same} = ga
      (LE.both(pay, owed, bal, inv), same)

def debit_good(a: Acct, -st: Vault, -v: Nat, h: Solvent(st, Nat.sub(Acct.bal_of(a), v))) -> PreInv(None{}, Acct.debit(a, st, v), Tr(st)):
  match a:
    case Acct{state, bal}:
      Both{h, {==}}

# hand what came back from a call to the rest of the run
def come_back(m: Acct, +g: Nat, -t: Bool, -K: Vault -> Nat -> Type, gm: PreInv(None{}, m, t), back: @s2: Vault -> @bal2: Nat -> Solvent(s2, bal2) -> {Tr(s2) == t : Bool} -> K(s2, bal2)) -> K(Acct.state_of(m), Acct.bal_of(Acct.credit(m, g))):
  match m:
    case Acct{Vault{+owed, +locked}, +bal}:
      Both{inv, same} = gm
      back(Vault{owed, locked}, Nat.add(g, bal), LE.gift(g, owed, bal, inv), same)

# a split on whether the contract could afford a call
def LE.split(-a: Nat, -b: Nat, c: Maybe<&2, LE(a, b)>, -P: Maybe<&2, LE(a, b)> -> Type, none: P(None{}), some: @ok: LE(a, b) -> P(Some{ok})) -> P(c):
  match c:
    case None{}:
      none
    case Some{ok}:
      some(ok)

law sound:
  for +sc: Script
  for job: Maybe<&1, Run<Vault>>
  for +a: Acct
  for -t0: Bool
  for +inv: PreInv(job, a, t0)
  for keeps: PreKeeps(job, a, t0)
  Post(go(sc, job, a), t0)

def sound(sc, job, a, t0, inv, keeps):
  match sc job:
    case SEnd{} None{}:
      inv
    case STx{msg, +pay, inside, after} None{}:
      sound(after, None{}, keep(go(inside, Some{Acct.step(a, pay, msg)}, Acct.credit(a, pay)), a), t0, keep_good(go(inside, Some{Acct.step(a, pay, msg)}, Acct.credit(a, pay)), a, t0, sound(inside, Some{Acct.step(a, pay, msg)}, Acct.credit(a, pay), t0, Unit{}, step_keeps(a, pay, msg, t0, inv)), inv), Unit{})
    case SGift{+gift, after} None{}:
      sound(after, None{}, Acct.credit(a, gift), t0, gift_good(a, gift, t0, inv), Unit{})
    case SGood{inner, gift, rest} None{}:
      inv
    case SBad{rest} None{}:
      inv
    case SSaid{reply, rest} None{}:
      inv
    case SEnd{} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case STx{msg, pay, inside, after} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case SGift{gift, after} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case SGood{inner, gift, rest} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case SBad{rest} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case SSaid{reply, rest} Some{Over{s1}}:
      (i, e) = keeps
      Both{i, e}
    case SEnd{} Some{Stop{}}:
      Unit{}
    case STx{msg, pay, inside, after} Some{Stop{}}:
      Unit{}
    case SGift{gift, after} Some{Stop{}}:
      Unit{}
    case SGood{inner, gift, rest} Some{Stop{}}:
      Unit{}
    case SBad{rest} Some{Stop{}}:
      Unit{}
    case SSaid{reply, rest} Some{Stop{}}:
      Unit{}
    case SEnd{} Some{Yield{st, v, next}}:
      Unit{}
    case STx{msg, pay, inside, after} Some{Yield{st, v, next}}:
      Unit{}
    case SGift{gift, after} Some{Yield{st, v, next}}:
      Unit{}
    case SGood{inner, +gift, rest} Some{Yield{+st, +v, next}}:
      (at_call, back, failed) = keeps
      +mid = keep(go(inner, None{}, Acct.debit(a, st, v)), Acct.debit(a, st, v))
      LE.split(v, Acct.bal_of(a), le_check(v, Acct.bal_of(a)),
        c => Post(go(rest, Some{afford(v, Acct.bal_of(a), c, next(Acct.state_of(mid), Acct.bal_of(Acct.credit(mid, gift)), Good{}))}, Acct.credit(mid, gift)), t0),
        sound(rest, Some{Stop{}}, Acct.credit(mid, gift), t0, Unit{}, Unit{}),
        +can =>
          +dg = debit_good(a, st, v, at_call(can))
          sound(rest, Some{next(Acct.state_of(mid), Acct.bal_of(Acct.credit(mid, gift)), Good{})}, Acct.credit(mid, gift), t0, Unit{}, come_back(mid, gift, Tr(st), s2 => bal2 => Keeps(Vault, Solvent, Tr, t0, bal2, next(s2, bal2, Good{})), keep_good(go(inner, None{}, Acct.debit(a, st, v)), Acct.debit(a, st, v), Tr(st), sound(inner, None{}, Acct.debit(a, st, v), Tr(st), dg, Unit{}), dg), back(can))))
    case SBad{rest} Some{Yield{st, v, next}}:
      (at_call, back, failed) = keeps
      sound(rest, Some{next(st, Acct.bal_of(a), Bad{})}, a, t0, Unit{}, failed)
    case SSaid{reply, rest} Some{Yield{st, v, next}}:
      Unit{}
    case SEnd{} Some{Ask{st, next}}:
      Unit{}
    case STx{msg, pay, inside, after} Some{Ask{st, next}}:
      Unit{}
    case SGift{gift, after} Some{Ask{st, next}}:
      Unit{}
    case SGood{inner, gift, rest} Some{Ask{st, next}}:
      Unit{}
    case SBad{rest} Some{Ask{st, next}}:
      Unit{}
    case SSaid{+reply, rest} Some{Ask{st, next}}:
      (seen, said) = keeps
      sound(rest, Some{next(st, Acct.bal_of(a), reply)}, a, t0, Unit{}, said(reply))

# From deployment: whatever ETH the address already held, and whatever
# the rest of the chain then does, the vault is solvent and its
# transient storage is clear.
law deployed:
  for +sc: Script
  for +bal: Nat
  Post(go(sc, None{}, Acct{Vault.init(), bal}), False{})

def deployed(sc, bal):
  sound(sc, None{}, Acct{Vault.init(), bal}, False{}, Both{Unit{}, {==}}, Unit{})

def main() -> Nat:
  0n
