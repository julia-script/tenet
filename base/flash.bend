import Base
import ./numbers.bend as N
import ./abi.bend as A
import ./trace.bend as F
import ./chain.bend as C
import ./guard.bend as G

type Pool is Data:
  Pool{reserve: N.U256, locked: Bool}

def reserve(s: Pool) -> N.U256:
  match s:
    case Pool{r,l}: r

def locked(s: Pool) -> Bool:
  match s:
    case Pool{r,l}: l

def guard(p: N.U256, s: Pool) -> Type: {reserve(s) == p : N.U256}
def held(p: N.U256, s: Pool, b: N.U256) -> Type:
  G.Held(Pool, N.U256, locked, guard, p, s, b)

def le(a: N.U256, b: N.U256) -> Bool: Cmp.is_le(Word.cmp(256n,a,b))
def check(x: Bool) -> Maybe<&2, {x == True{} : Bool}>:
  match x:
    case False{}: None{}
    case True{}: Some{{==}}

def settle(-x: Bool, r: N.U256, ok: Maybe<&2,{x == True{} : Bool}>) -> F.Run<Pool>:
  match ok:
    case None{}: F.Stop{Nil{}}
    case Some{h}: F.Over{Pool{r,False{}},Nil{}}

def finish(+before: N.U256, s: Pool, +b: N.U256, reply: F.Reply) -> F.Run<Pool>:
  match reply:
    case F.Bad{bytes}: F.Stop{bytes}
    case F.Good{bytes}: settle(le(before,b),reserve(s),check(le(before,b)))

def lend(+s: Pool, +b: N.U256, target: F.Address, data: F.Bytes, amount: Maybe<&2,N.U256>) -> F.Run<Pool>:
  match amount:
    case None{}: F.Stop{Nil{}}
    case Some{word}:
      F.Yield{Pool{reserve(s),True{}},F.Request{target,word,data},back => balance => reply => finish(b,back,balance,reply)}

def dispatch(s: Pool, b: N.U256, env: C.Env, +d: F.Bytes) -> F.Run<Pool>:
  match s env:
    case Pool{r,True{}} e: F.Stop{Nil{}}
    case Pool{r,False{}} C.Env{caller,val,time,block,self,chain,True{}}: F.Stop{Nil{}}
    case Pool{r,False{}} C.Env{caller,val,time,block,self,chain,False{}}:
      lend(Pool{r,False{}},b,caller,d,A.Abi.word(d))

def entry(s: Pool, b: N.U256, env: C.Env, d: F.Bytes) -> F.Run<Pool>: dispatch(s,b,env,d)

def truth(x: Bool) -> Data:
  match x:
    case True{}: Unit
    case False{}: Empty

def impossible(e: {False{} == True{} : Bool}) -> Empty:
  % Equal.sym(Bool,False{},True{},e) : truth(_)
  Unit{}

def locked_step(~p: N.U256, s: Pool, b: N.U256, env: C.Env, d: F.Bytes, fits: N.U256.Fits(b,C.pay(env)), h: held(p,s,b)) ->
    F.Keeps(Pool,Unit,s => b => held(p,s,b),s => Unit{},Unit{},N.U256.add_wrap(b,C.pay(env)),entry(s,N.U256.add_wrap(b,C.pay(env)),env,d)):
  match s:
    case Pool{r,True{}}:
      match env:
        case C.Env{caller,val,time,block,self,chain,static}: Unit{}
    case Pool{r,False{}}:
      (flag, same) = h
      C.absurd(F.Keeps(Pool,Unit,s => b => held(p,s,b),s => Unit{},Unit{},N.U256.add_wrap(b,C.pay(env)),entry(Pool{r,False{}},N.U256.add_wrap(b,C.pay(env)),env,d)), impossible(flag))

def guard_return(~p: N.U256, inner: C.Script<Pool>, +debit: N.U256, -back: Pool, -v: N.U256,
                 ok: C.Valid(Pool,entry,inner,Pool{p,True{}},debit,C.Batch{},back,v)) -> held(p,back,v):
  G.back(Pool,Unit,s => b => held(p,s,b),s => Unit{},entry,
    s => b => g => fits => h => G.gift(Pool,N.U256,locked,guard,p,s,b,g,fits,h),
    s => b => e => d => fits => h => locked_step(p,s,b,e,d,fits,h),inner,Pool{p,True{}},debit,back,v,({==},{==}),ok)

# A successful continuation unlocks, preserves the reserve marker across
# reentrancy, and holds at least the balance present before the loan.
def Outcome(p: N.U256, before: N.U256, bal: N.U256, t: F.Run<Pool>) -> Type:
  match t:
    case F.Stop{error}: Unit
    case F.Over{s,data}: ({locked(s) == False{} : Bool} & ({reserve(s) == p : N.U256} & {le(before,bal) == True{} : Bool}))
    case any: Empty

def settle_ok(-p: N.U256, -before: N.U256, -b: N.U256, r: N.U256, eq: {r == p : N.U256}, c: Maybe<&2,{le(before,b) == True{} : Bool}>) ->
    Outcome(p,before,b,settle(le(before,b),r,c)):
  match c:
    case None{}: Unit{}
    case Some{ok}: ({==},eq,ok)

def finish_ok(-p: N.U256, +before: N.U256, +s: Pool, +b: N.U256, reply: F.Reply, h: held(p,s,b)) -> Outcome(p,before,b,finish(before,s,b,reply)):
  match reply:
    case F.Bad{data}: Unit{}
    case F.Good{data}:
      (flag, same) = h
      settle_ok(p,before,b,reserve(s),same,check(le(before,b)))

def paid_back(~p: N.U256, +before: N.U256, +amount: N.U256, to: F.Address, data: F.Bytes, inner: C.Script<Pool>, +back: Pool, +v: N.U256, +gift: N.U256, +reply: F.Bytes,
              can: F.CanPay(F.Request{to,amount,data},before), fits: N.U256.Fits(v,gift),
              ok: C.Valid(Pool,entry,inner,Pool{p,True{}},Word.sub(256n,before,amount),C.Batch{},back,v)) ->
    Outcome(p,before,N.U256.add_wrap(v,gift),finish(before,back,N.U256.add_wrap(v,gift),F.Good{reply})):
  finish_ok(p,before,back,N.U256.add_wrap(v,gift),F.Good{reply},
    G.gift(Pool,N.U256,locked,guard,p,back,v,gift,fits,guard_return(p,inner,Word.sub(256n,before,amount),back,v,ok)))

def one_input() -> F.Bytes:
  List.append(&2,Word(8n),A.Abi.zeros(31n),Con{Word.inc(8n,Word.zero(8n)),Nil{}})

def owner() -> F.Address: Word.zero(160n)
def zero() -> N.U256: Word.zero(256n)
def one() -> N.U256: N.U256.one()
def env() -> C.Env: C.Env{owner(),zero(),zero(),zero(),owner(),one(),False{}}
def clear() -> Pool: Pool{one(),False{}}
def busy() -> Pool: Pool{one(),True{}}

# The actual ABI-decoded entry lends one wei, exposing zero balance to the
# borrower. A reverted reentrant transaction and a one-wei repayment end
# in the original state with the lock clear.
def repaid() -> C.Valid(Pool,entry,
    C.PaidBack{busy(),zero(),one(),Nil{},C.RolledBack{C.EndBatch{}},C.ReturnFrame{}},
    clear(),one(),C.Frame{entry(clear(),one(),env(),one_input())},clear(),one()):
  ({==},({==},{==}),{==},({==},{==}))

def Stopped(t: F.Run<Pool>) -> Type:
  match t:
    case F.Stop{data}: Unit
    case any: Empty

def locked_refuses() -> Stopped(entry(busy(),zero(),env(),one_input())): Unit{}
def short_repayment_reverts() -> Stopped(finish(one(),busy(),zero(),F.Good{Nil{}})): Unit{}
