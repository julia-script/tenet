import Base
import ./trace.bend as F
import ./stretch.bend as L
import ./terminal_receipts.bend as R
import ./chain.bend as C
import ./numbers.bend as N
import ./reply_bounds.bend as B

type Reason is Data:
  Echo{}
  Fixed{bytes: F.Bytes}
def rejected(-S: Data,reason: Reason,raw: F.Bytes) -> R.Receipt<S>:
  match reason:
    case Echo{}: R.Reverted{raw}
    case Fixed{bytes}: R.Reverted{bytes}
def adjudicate(-S: Data,within: Bool,r: F.Reply,oversized: F.Bytes,good: R.Receipt<S>,bad: Reason) -> R.Receipt<S>:
  match within r:
    case False{} any: R.Reverted{oversized}
    case True{} F.Good{x}: good
    case True{} F.Bad{x}: rejected(S,bad,x)
def resolve(-S: Data,limit: U32,oversized: F.Bytes,good: R.Receipt<S>,bad: Reason,r: F.Reply) -> R.Receipt<S>:
  match r:
    case F.Good{+x}: adjudicate(S,B.allowed(limit,x),F.Good{x},oversized,good,bad)
    case F.Bad{+x}: adjudicate(S,B.allowed(limit,x),F.Bad{x},oversized,good,bad)

# Inspect the first boundary of this frame. Events before the boundary occur
# in source order. The outgoing request includes its actual gas policy.
type Observation<-S: Data> is Data:
  Seen{result: L.End<S>,logs: List<&2,F.Log>}
def first(-S: Data,r: F.Run<S>,logs: List<&2,F.Log>) -> Observation<S>:
  match r:
    case F.Over{s,data}: Seen{L.Returned{s,data},logs}
    case F.Stop{data}: Seen{L.Reverted{data},logs}
    case F.Logged{event,rest}: first(S,rest,L.append_log(logs,event))
    case F.Yield{s,q,k}: Seen{L.Issued{s,L.Call{q}},logs}
    case F.Ask{s,q,k}: Seen{L.Issued{s,L.Query{q}},logs}
def guard(-S: Data,condition: Bool,reason: F.Bytes,rest: Observation<S>) -> Observation<S>:
  match condition:
    case True{}: Seen{L.Reverted{reason},Nil{}}
    case False{}: rest
def Opening(-S: Data,-Call: Data,I: S -> N.U256 -> Type,decode: F.Bytes -> Maybe<&2,Call>,entry: C.Entry(S),selected: Call,
            answer: C.Env -> S -> N.U256 -> Observation<S>) -> Type:
  @s: S -> @pre: N.U256 -> @e: C.Env -> @raw: F.Bytes -> N.U256.Fits(pre,C.pay(e)) -> I(s,pre) ->
    {Some{selected} == decode(raw) : Maybe<&2,Call>} ->
    {first(S,entry(s,N.U256.add_wrap(pre,C.pay(e)),e,raw),Nil{}) == answer(e,s,N.U256.add_wrap(pre,C.pay(e))) : Observation<S>}

# An authored Payment history names the observed recipient, value and data.
# Gas is recorded by the opening law. The history pattern admits either CALL
# policy and never matches a STATICCALL or an entry that already terminated.
type Payment is Data:
  Paid{target: F.Address,value: N.U256,input: F.Bytes}
def visible(q: F.Request) -> Payment:
  match q:
    case F.Request{a,v,d}: Paid{a,v,d}
    case F.Stipend{a,v,d}: Paid{a,v,d}
def After(-S: Data,I: S -> N.U256 -> Type,actual: F.Run<S>,funds: N.U256,wanted: Payment,
          answer: S -> N.U256 -> F.Reply -> R.Receipt<S>) -> Type:
  match actual:
    case F.Over{s,data}: Unit
    case F.Stop{data}: Unit
    case F.Ask{s,q,k}: Unit
    case F.Logged{l,rest}: After(S,I,rest,funds,wanted,answer)
    case F.Yield{+s,+q,k}:
      {visible(q) == wanted : Payment} ->
      ((F.CanPay(q,funds) -> @back: S -> @balance: N.U256 -> I(back,balance) -> @x: F.Bytes ->
          {k(back,balance,F.Good{x}) == R.tree(S,answer(back,balance,F.Good{x})) : F.Run<S>}) &
       (@x: F.Bytes -> {k(s,funds,F.Bad{x}) == R.tree(S,answer(s,funds,F.Bad{x})) : F.Run<S>}))
def Resumption(-S: Data,-Call: Data,I: S -> N.U256 -> Type,decode: F.Bytes -> Maybe<&2,Call>,entry: C.Entry(S),selected: Call,
               history: C.Env -> S -> N.U256 -> Payment,answer: C.Env -> S -> N.U256 -> F.Reply -> R.Receipt<S>) -> Type:
  @s: S -> @pre: N.U256 -> @e: C.Env -> @raw: F.Bytes -> N.U256.Fits(pre,C.pay(e)) -> I(s,pre) ->
    {Some{selected} == decode(raw) : Maybe<&2,Call>} ->
    After(S,I,entry(s,N.U256.add_wrap(pre,C.pay(e)),e,raw),N.U256.add_wrap(pre,C.pay(e)),
          history(e,s,N.U256.add_wrap(pre,C.pay(e))),answer(e))
