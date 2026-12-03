import Base
import ./numbers.bend as N
import ./algebra.bend as A
import ./cancel.bend as K
import ./storage.bend as M
import ./sums.bend as S
import ./accounts.bend as Ac
import ./debits.bend as D
import ./trace.bend as F

# Typed method model. The byte ABI, typed logs, and revert payloads are
# orthogonal to the four laws: these proofs quantify over the payloads.
def W() -> Data: N.U256
def num(w: W) -> N.Num: N.U256.num(w)
def add(a: N.Num,b: N.Num) -> N.Num: N.Num.add(a,b)
def credit(a: W,b: W) -> W: N.U256.add_wrap(a,b)
def debit(a: W,b: W) -> W: D.minus(a,b)
def Ledger() -> Data: M.Trie(160n,N.Positive)
type Vault is Data:
  Vault{owed: W, deposits: Ledger}

def owed(s: Vault) -> W:
  match s:
    case Vault{o,m}: o
def ledger(s: Vault) -> Ledger:
  match s:
    case Vault{o,m}: m
def at(s: Vault,k: F.Address) -> N.Num: Ac.get(160n,ledger(s),k)
def total(m: Ledger) -> N.Num: S.total(160n,m)
def write(m: Ledger,k: F.Address,n: N.Num) -> Ledger: Ac.put(160n,m,k,n)
def transient(s: Vault) -> Unit: Unit{}

# The invariant pairs live, copyable proofs of solvency and exact liabilities.
type Invariant<-s: Vault,-b: W> is Data:
  Holds{solvent: D.LE<num(owed(s)),num(b)>, sum: {total(ledger(s)) == num(owed(s)) : N.Num}}
def Inv(s: Vault,b: W) -> Data: Invariant<s,b>

def start(b: W) -> Inv(Vault{Word.zero(256n),None{}},b):
  Holds{D.Gap{num(b),{==}},{==}}

def cast_upper(-a: N.Num,-x: N.Num,-y: N.Num,eq: {x == y : N.Num},h: D.LE<a,x>) -> D.LE<a,y>:
  %eq : D.LE<a,_>
  h
def cast_pair(-a: N.Num,-b: N.Num,-x: N.Num,-y: N.Num,e: {a == x : N.Num},f: {b == y : N.Num},h: D.LE<a,b>) -> D.LE<x,y>:
  %e : D.LE<_,y>
  %f : D.LE<a,_>
  h

def gift(+s: Vault,+b: W,+g: W,+fits: N.U256.Fits(b,g),inv: Inv(s,b)) -> Inv(s,credit(b,g)):
  match inv:
    case Holds{solvent,sum}:
      Holds{cast_upper(num(owed(s)),add(num(b),num(g)),num(credit(b,g)),
          Equal.sym(N.Num,num(credit(b,g)),add(num(b),num(g)),N.U256.add_num(b,g,fits)),D.survives_credit(num(owed(s)),num(b),num(g),solvent)),sum}

def deposit_state(+o: W,+m: Ledger,+who: F.Address,+pay: W) -> Vault:
  Vault{credit(o,pay),write(m,who,add(Ac.get(160n,m,who),num(pay)))}

def deposit_inv(+o: W,+m: Ledger,+who: F.Address,+pay: W,+b: W,
                +bal_fit: N.U256.Fits(b,pay),+owe_fit: N.U256.Fits(o,pay),h: Inv(Vault{o,m},b)) ->
    Inv(deposit_state(o,m,who,pay),credit(b,pay)):
  match h:
    case Holds{solvent,sum}:
      +new = credit(o,pay)
      +next = write(m,who,add(Ac.get(160n,m,who),num(pay)))
      Holds{cast_pair(add(num(o),num(pay)),add(num(b),num(pay)),num(new),num(credit(b,pay)),
        Equal.sym(N.Num,num(new),add(num(o),num(pay)),N.U256.add_num(o,pay,owe_fit)),
        Equal.sym(N.Num,num(credit(b,pay)),add(num(b),num(pay)),N.U256.add_num(b,pay,bal_fit)),D.both_credit(num(o),num(b),num(pay),solvent)),
        Equal.trans(N.Num,total(next),add(total(m),num(pay)),num(new),Ac.credit_total(160n,m,who,num(pay)),
          Equal.trans(N.Num,add(total(m),num(pay)),add(num(o),num(pay)),num(new),
            Equal.cong(N.Num,N.Num,z => add(z,num(pay)),total(m),num(o),sum),
            Equal.sym(N.Num,num(new),add(num(o),num(pay)),N.U256.add_num(o,pay,owe_fit))))}

def withdraw_state(o: W,m: Ledger,who: F.Address,pay: W,rest: W) -> Vault:
  Vault{debit(o,pay),write(m,who,num(rest))}

def withdraw_inv(+o: W,+m: Ledger,+who: F.Address,+pay: W,+rest: W,+b: W,h: Inv(Vault{o,m},b),
                 +owed_exact: D.WordLE(pay,o),can: D.WordLE(pay,b),
                 account_exact: {add(num(rest),num(pay)) == Ac.get(160n,m,who) : N.Num}) ->
    Inv(withdraw_state(o,m,who,pay,rest),debit(b,pay)):
  match h:
    case Holds{solvent,sum}:
      +new = debit(o,pay)
      +next = write(m,who,num(rest))
      Holds{D.both_debit(num(o),num(b),num(new),num(debit(b,pay)),num(pay),solvent,owed_exact,can),
        K.cancel_right(num(pay),total(next),num(new),
          Equal.trans(N.Num,add(total(next),num(pay)),total(m),add(num(new),num(pay)),
            Ac.debit_total(160n,m,who,num(rest),num(pay),account_exact),
            Equal.trans(N.Num,total(m),num(o),add(num(new),num(pay)),sum,Equal.sym(N.Num,add(num(new),num(pay)),num(o),owed_exact))))}

def Caller(r: F.Request) -> F.Address:
  match r:
    case F.Request{to,pay,data}: to
    case F.Stipend{to,pay,data}: to

def Covered(+who: F.Address,+a: Vault,+b: Vault,out: F.Out) -> Type:
  match out:
    case F.Ended{}: Unit
    case F.Asked{q}: Unit
    case F.Called{+req}:
      ({Caller(req) == who : F.Address} & D.LE<add(num(F.Request.pay(req)),at(b,who)),at(a,who)>)

def Only(+who: F.Address,+a: Vault,+b: Vault) -> Type:
  @other: F.Address -> {M.same_key(160n,who,other) == False{} : Bool} -> D.LE<at(a,other),at(b,other)>
def Both(+who: F.Address,+a: Vault,+b: Vault,out: F.Out) -> Type:
  (Only(who,a,b) & Covered(who,a,b,out))

def other_ok(+who: F.Address,+o: W,+m: Ledger,+new: W,+v: N.Num) ->
    Only(who,Vault{o,m},Vault{new,write(m,who,v)}):
  +other => different => D.of_equal(Ac.get(160n,m,other),Ac.get(160n,write(m,who,v),other),
    Equal.sym(N.Num,Ac.get(160n,write(m,who,v),other),Ac.get(160n,m,other),Ac.unchanged(160n,m,who,other,v,different)),D.refl(Ac.get(160n,m,other)))

def coverage(+who: F.Address,+o: W,+m: Ledger,+pay: W,+rest: W,
             exact: {add(num(rest),num(pay)) == Ac.get(160n,m,who) : N.Num}) ->
    Covered(who,Vault{o,m},withdraw_state(o,m,who,pay,rest),F.Called{F.Request{who,pay,Nil{}}}):
  +new = write(m,who,num(rest))
  +left = add(num(pay),Ac.get(160n,new,who))
  ({==},D.of_equal(left,Ac.get(160n,m,who),Equal.trans(N.Num,left,add(num(pay),num(rest)),Ac.get(160n,m,who),
    Equal.cong(N.Num,N.Num,z => add(num(pay),z),Ac.get(160n,new,who),num(rest),Ac.updated(160n,m,who,num(rest))),
    Equal.trans(N.Num,add(num(pay),num(rest)),add(num(rest),num(pay)),Ac.get(160n,m,who),A.Num.comm(num(pay),num(rest)),exact)),D.refl(left)))

def emit(s: Vault,log: F.Log) -> F.Run<Vault>: F.Logged{log,F.Over{s,Nil{}}}
def resume(s: Vault,log: F.Log,r: F.Reply) -> F.Run<Vault>:
  match r:
    case F.Good{bytes}: emit(s,log)
    case F.Bad{bytes}: F.Stop{bytes}

def payment(+who: F.Address,+o: W,+m: Ledger,+pay: W,+rest: W,log: F.Log) -> F.Run<Vault>:
  F.Yield{withdraw_state(o,m,who,pay,rest),F.Request{who,pay,Nil{}},s => b => reply => resume(s,log,reply)}

def keeps(b: W,t: F.Run<Vault>) -> Type: F.Keeps(Vault,Unit,s => b => Inv(s,b),transient,Unit{},b,t)
def moves(who: F.Address,s: Vault,b: W,t: F.Run<Vault>) -> Type:
  F.Moves(Vault,Unit,s => b => Inv(s,b),transient,a => z => out => Both(who,a,z,out),s,b,t)

def resume_keeps(+s: Vault,b: W,log: F.Log,r: F.Reply,h: Inv(s,b)) -> keeps(b,resume(s,log,r)):
  match r:
    case F.Good{d}: (h,{==})
    case F.Bad{d}: Unit{}

def payment_keeps(+who: F.Address,+o: W,+m: Ledger,+pay: W,+rest: W,+b: W,log: F.Log,h: Inv(Vault{o,m},b),
                  owed_exact: D.WordLE(pay,o),account_exact: {add(num(rest),num(pay)) == Ac.get(160n,m,who) : N.Num}) ->
    keeps(b,payment(who,o,m,pay,rest,log)):
  (can => withdraw_inv(o,m,who,pay,rest,b,h,owed_exact,can,account_exact),
   can => s => bal => inv => same => bytes => (inv,{==}),bytes => Unit{})

def payment_moves(+who: F.Address,+o: W,+m: Ledger,+pay: W,+rest: W,+b: W,log: F.Log,
                  exact: {add(num(rest),num(pay)) == Ac.get(160n,m,who) : N.Num}) -> moves(who,Vault{o,m},b,payment(who,o,m,pay,rest,log)):
  (can => (other_ok(who,o,m,debit(o,pay),num(rest)),coverage(who,o,m,pay,rest,exact)),
   can => +s => bal => inv => same => data => (other => different => D.refl(at(s,other)),Unit{}),data => Unit{})

# The trie omits zero leaves and stores positive binary values. Check the
# 256-bit bound on every deposit. A withdrawal checks the proposed residual
# against the original unbounded value; it can never truncate a liability.
def to_word(n: N.Num) -> W: N.Word.low(256n,n)
def remainder(+m: Ledger,+who: F.Address,pay: W) -> W: debit(to_word(Ac.get(160n,m,who)),pay)
def Mine(m: Ledger,who: F.Address,pay: W,r: W) -> Data: {add(num(r),num(pay)) == Ac.get(160n,m,who) : N.Num}
def FitsAccount(m: Ledger,who: F.Address,pay: W) -> Data: N.FitsIn(256n,add(Ac.get(160n,m,who),num(pay)))

def deposit_go(+who: F.Address,+o: W,+m: Ledger,+pay: W,log: F.Log,panic: F.Bytes,
               account: Maybe<&2,FitsAccount(m,who,pay)>,owed_ok: Maybe<&2,N.U256.Fits(o,pay)>) -> F.Run<Vault>:
  match account owed_ok:
    case Some{x} Some{y}: emit(deposit_state(o,m,who,pay),log)
    case None{} y: F.Stop{panic}
    case Some{x} None{}: F.Stop{panic}

def deposit_keeps(+who: F.Address,+o: W,+m: Ledger,+pay: W,+old: W,log: F.Log,panic: F.Bytes,h: Inv(Vault{o,m},old),incoming: N.U256.Fits(old,pay),
                  account: Maybe<&2,FitsAccount(m,who,pay)>,owed_ok: Maybe<&2,N.U256.Fits(o,pay)>) ->
    keeps(credit(old,pay),deposit_go(who,o,m,pay,log,panic,account,owed_ok)):
  match account owed_ok:
    case Some{x} Some{y}: (deposit_inv(o,m,who,pay,old,incoming,y,h),{==})
    case None{} y: Unit{}
    case Some{x} None{}: Unit{}

def deposit_moves(+who: F.Address,+o: W,+m: Ledger,+pay: W,b: W,log: F.Log,panic: F.Bytes,
                  account: Maybe<&2,FitsAccount(m,who,pay)>,owed_ok: Maybe<&2,N.U256.Fits(o,pay)>) ->
    moves(who,Vault{o,m},b,deposit_go(who,o,m,pay,log,panic,account,owed_ok)):
  match account owed_ok:
    case Some{x} Some{y}: (other_ok(who,o,m,credit(o,pay),add(Ac.get(160n,m,who),num(pay))),Unit{})
    case None{} y: Unit{}
    case Some{x} None{}: Unit{}

def withdraw_go(+who: F.Address,+o: W,+m: Ledger,+pay: W,+r: W,log: F.Log,insufficient: F.Bytes,panic: F.Bytes,
                mine: Maybe<&2,Mine(m,who,pay,r)>,all: Maybe<&2,D.WordLE(pay,o)>) -> F.Run<Vault>:
  match mine all:
    case None{} y: F.Stop{insufficient}
    case Some{x} None{}: F.Stop{panic}
    case Some{x} Some{y}: payment(who,o,m,pay,r,log)

def withdraw_keeps(+who: F.Address,+o: W,+m: Ledger,+pay: W,+r: W,+b: W,log: F.Log,insufficient: F.Bytes,panic: F.Bytes,h: Inv(Vault{o,m},b),
                   mine: Maybe<&2,Mine(m,who,pay,r)>,all: Maybe<&2,D.WordLE(pay,o)>) ->
    keeps(b,withdraw_go(who,o,m,pay,r,log,insufficient,panic,mine,all)):
  match mine all:
    case None{} y: Unit{}
    case Some{x} None{}: Unit{}
    case Some{x} Some{y}: payment_keeps(who,o,m,pay,r,b,log,h,y,x)

def withdraw_moves(+who: F.Address,+o: W,+m: Ledger,+pay: W,+r: W,+b: W,log: F.Log,insufficient: F.Bytes,panic: F.Bytes,
                   mine: Maybe<&2,Mine(m,who,pay,r)>,all: Maybe<&2,D.WordLE(pay,o)>) ->
    moves(who,Vault{o,m},b,withdraw_go(who,o,m,pay,r,log,insufficient,panic,mine,all)):
  match mine all:
    case None{} y: Unit{}
    case Some{x} None{}: Unit{}
    case Some{x} Some{y}: payment_moves(who,o,m,pay,r,b,log,x)

def check_account(+m: Ledger,+who: F.Address,+pay: W,+r: W) -> Maybe<&2,Mine(m,who,pay,r)>:
  D.num_eq(add(num(r),num(pay)),Ac.get(160n,m,who))

type Method is Data:
  Deposit{log: F.Log, panic: F.Bytes}
  Withdraw{amount: W, log: F.Log, insufficient: F.Bytes, panic: F.Bytes}
  View{data: F.Bytes}
  Invalid{reason: F.Bytes}

def step(s: Vault,+who: F.Address,+value: W,call: Method) -> F.Run<Vault>:
  match s call:
    case Vault{+o,+m} Deposit{log,panic}:
      deposit_go(who,o,m,value,log,panic,N.FitsIn.check(256n,add(Ac.get(160n,m,who),num(value))),N.U256.check_fits(o,value))
    case Vault{+o,+m} Withdraw{+amount,log,err,panic}:
      +r = remainder(m,who,amount)
      withdraw_go(who,o,m,amount,r,log,err,panic,check_account(m,who,amount,r),D.check_le(amount,o))
    case st View{data}: F.Over{st,data}
    case st Invalid{why}: F.Stop{why}

def step_keeps(s: Vault,+who: F.Address,+value: W,+old: W,call: Method,+fits: N.U256.Fits(old,value),h: Inv(s,old)) ->
    keeps(credit(old,value),step(s,who,value,call)):
  match s call:
    case Vault{+o,+m} Deposit{log,panic}:
      deposit_keeps(who,o,m,value,old,log,panic,h,fits,N.FitsIn.check(256n,add(Ac.get(160n,m,who),num(value))),N.U256.check_fits(o,value))
    case Vault{+o,+m} Withdraw{+amount,log,err,panic}:
      +r = remainder(m,who,amount)
      withdraw_keeps(who,o,m,amount,r,credit(old,value),log,err,panic,gift(Vault{o,m},old,value,fits,h),check_account(m,who,amount,r),D.check_le(amount,o))
    case +st View{data}: (gift(st,old,value,fits,h),{==})
    case st Invalid{why}: Unit{}

def step_moves(s: Vault,+who: F.Address,+value: W,+b: W,call: Method) -> moves(who,s,b,step(s,who,value,call)):
  match s call:
    case Vault{+o,+m} Deposit{log,panic}:
      deposit_moves(who,o,m,value,b,log,panic,N.FitsIn.check(256n,add(Ac.get(160n,m,who),num(value))),N.U256.check_fits(o,value))
    case Vault{+o,+m} Withdraw{+amount,log,err,panic}:
      +r = remainder(m,who,amount)
      withdraw_moves(who,o,m,amount,r,b,log,err,panic,check_account(m,who,amount,r),D.check_le(amount,o))
    case +st View{data}: (other => diff => D.refl(at(st,other)),Unit{})
    case st Invalid{why}: Unit{}
