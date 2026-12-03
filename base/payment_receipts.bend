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

type Policy<-S: Data> is Type:
  TerminalCase{answer: C.Env -> S -> N.U256 -> R.Receipt<S>}
  PaymentCase{opening: C.Env -> S -> N.U256 -> Observation<S>, payment: C.Env -> S -> N.U256 -> Payment,
              continued: C.Env -> S -> N.U256 -> F.Reply -> R.Receipt<S>}
def Table(-S: Data,-Call: Data) -> Type: Call -> Policy<S>
def select(-S: Data,-Call: Data,table: Table(S,Call),c: Maybe<&2,Call>) -> Policy<S>:
  match c:
    case None{}: TerminalCase{e => s => b => R.Reverted{Nil{}}}
    case Some{x}: table(x)
def agrees(-S: Data,actual: L.End<S>,logs: List<&2,F.Log>,wanted: Observation<S>) -> Type:
  match wanted:
    case Seen{end,ls}: ({actual == end : L.End<S>} & {logs == ls : List<&2,F.Log>})
def terminal(-S: Data,actual: L.End<S>,logs: List<&2,F.Log>,+r: R.Receipt<S>) -> Type:
  agrees(S,actual,logs,Seen{R.end(S,r),R.events(S,r,Nil{})})
def history(-S: Data,earlier: L.History<S>,edge: L.Edge,request: Payment,
            end: L.End<S>,logs: List<&2,F.Log>,expected: R.Receipt<S>) -> Type:
  match earlier edge:
    case L.First{} L.Call{q}: {visible(q) == request : Payment} -> terminal(S,end,logs,expected)
    case other out: Unit
def opening_or_resume(-S: Data,h: L.History<S>,+e: C.Env,+s: S,+funds: N.U256,start: S,b: N.U256,
                      end: L.End<S>,logs: List<&2,F.Log>,opening_answer: C.Env -> S -> N.U256 -> Observation<S>,
                      previous: C.Env -> S -> N.U256 -> Payment,following: C.Env -> S -> N.U256 -> F.Reply -> R.Receipt<S>) -> Type:
  match h:
    case L.First{}: agrees(S,end,logs,opening_answer(e,s,funds))
    case L.Resume{earlier,prior,wei,notes,handoff,edge,r}: history(S,earlier,edge,previous(e,s,funds),end,logs,following(e,start,b,r))
def endpoint(-S: Data,rule: Policy<S>,+e: C.Env,+s: S,+funds: N.U256,start: S,b: N.U256,h: L.History<S>,end: L.End<S>,logs: List<&2,F.Log>) -> Type:
  match rule:
    case TerminalCase{answer}: terminal(S,end,logs,answer(e,s,funds))
    case PaymentCase{first,payment,resume}: opening_or_resume(S,h,e,s,funds,start,b,end,logs,first,payment,resume)
def predicate(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,table: Table(S,Call),c: L.Span<S>,end: L.End<S>) -> Type:
  match c:
    case L.Span{e,d,s,funds,start,b,h,logs}: endpoint(S,select(S,Call,table,decode(d)),e,s,funds,start,b,h,end,logs)

# The receipt equation fixes both the endpoint and the ordered logs of any
# terminal continuation, even after a nonempty prefix of earlier local events.
def record(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~rule: L.Law(S),r: R.Receipt<S>,+ls: List<&2,F.Log>,
           +e: C.Env,+data: F.Bytes,+initial: S,+funds: N.U256,+start: S,+b: N.U256,+h: L.History<S>,
           closed: rule(L.Span{e,data,initial,funds,start,b,h,R.events(S,r,ls)},R.end(S,r))) ->
    L.Local(S,T,I,g,rule,R.tree(S,r),L.Span{e,data,initial,funds,start,b,h,ls},b):
  match r:
    case R.Returned{s,x}: closed
    case R.Reverted{x}: closed
    case R.Emitted{event,+rest}: record(S,T,I,g,rule,rest,L.append_log(ls,event),e,data,initial,funds,start,b,h,closed)
def observed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~rule: L.Law(S),+r: R.Receipt<S>,-t: F.Run<S>,
             +e: C.Env,+data: F.Bytes,+initial: S,+funds: N.U256,+start: S,+b: N.U256,+h: L.History<S>,
             actual: {t == R.tree(S,r) : F.Run<S>},
             closed: rule(L.Span{e,data,initial,funds,start,b,h,R.events(S,r,Nil{})},R.end(S,r))) ->
    L.Local(S,T,I,g,rule,t,L.Span{e,data,initial,funds,start,b,h,Nil{}},b):
  %Equal.sym(F.Run<S>,t,R.tree(S,r),actual) : L.Local(S,T,I,g,rule,_,L.Span{e,data,initial,funds,start,b,h,Nil{}},b)
  record(S,T,I,g,rule,r,Nil{},e,data,initial,funds,start,b,h,closed)
