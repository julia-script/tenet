import Base
import ./law_receipts.bend as R
import ./stretch.bend as L
import ./deep_observations.bend as D
import ./uniform.bend as U
import ./runtime.bend as RT
import ./chain.bend as C
import ./trace.bend as F
import ./numbers.bend as N

# A closed table of data-only view laws supplies an independent ABI answer
# for each call. The compiler checks the typed method against every row.
type ViewOutcome is Data:
  Refuse{}
  Answer{bytes: F.Bytes}
def accept(ok: Bool,bytes: F.Bytes) -> ViewOutcome:
  match ok:
    case False{}: Refuse{}
    case True{}: Answer{bytes}
def classify(-Call: Data,answer: Call -> F.Bytes,chosen: Maybe<&2,Call>,paid_zero: Bool) -> ViewOutcome:
  match chosen:
    case None{}: Refuse{}
    case Some{c}: accept(paid_zero,answer(c))
def tree(-S: Data,r: ViewOutcome,s: S) -> F.Run<S>:
  match r:
    case Refuse{}: F.Stop{Nil{}}
    case Answer{d}: F.Over{s,d}
def caught(-S: Data,r: ViewOutcome,s: S) -> L.End<S>:
  match r:
    case Refuse{}: L.Reverted{Nil{}}
    case Answer{d}: L.Returned{s,d}
def mentioned(-Call: Data,claim: Call -> Bool,chosen: Maybe<&2,Call>) -> Bool:
  match chosen:
    case None{}: False{}
    case Some{c}: claim(c)
def Compare(-S: Data,-s: S,-r: ViewOutcome,-logs: List<&2,F.Log>,-end: L.End<S>) -> Type:
  ({caught(S,r,s) == end : L.End<S>} & {logs == Nil{} : List<&2,F.Log>})
def Require(-S: Data,active: Bool,-s: S,-r: ViewOutcome,-logs: List<&2,F.Log>,-end: L.End<S>) -> Type:
  match active:
    case True{}: Compare(S,s,r,logs,end)
    case False{}: Unit
def predicate(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,answer: Call -> F.Bytes,claim: Call -> Bool,c: L.Span<S>,end: L.End<S>) -> Type:
  match c:
    case L.Span{e,+d,initial,b,st,bal,h,logs}: Require(S,mentioned(Call,claim,decode(d)),initial,classify(Call,answer,decode(d),RT.zero(C.pay(e))),logs,end)
def entry(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,method: Call -> U.Method<S>,s: S,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<S>:
  U.run(S,U.entry(S,Call,decode,method,d),e,s,b)
def pure_view(-S: Data,+ok: Bool,+bytes: F.Bytes,+s: S,b: N.U256,e: C.Env) ->
  {U.run(S,U.guard(S,F.Bytes,ok,Nil{},C.Tx.pure(S,F.Bytes,bytes)),e,s,b) == tree(S,accept(ok,bytes),s) : F.Run<S>}:
  match ok:
    case True{}: {==}
    case False{}: {==}
def raw(~S: Data,~Call: Data,~method: Call -> U.Method<S>,~answer: Call -> F.Bytes,checked: R.Checked(S,Call,method,answer),
        +chosen: Maybe<&2,Call>,+s: S,+b: N.U256,+e: C.Env) ->
        {U.run(S,U.decoded(S,Call,chosen,method),e,s,b) == tree(S,classify(Call,answer,chosen,RT.zero(C.pay(e))),s) : F.Run<S>}:
  match chosen:
    case None{}: {==}
    case Some{+c}:
      Equal.trans(F.Run<S>,U.run(S,U.step(S,Call,method,c),e,s,b),U.run(S,R.expected(S,answer(c)),e,s,b),
        tree(S,accept(RT.zero(C.pay(e)),answer(c)),s),checked(c,s,b,e),pure_view(S,RT.zero(C.pay(e)),answer(c),s,b,e))
def invariant(-S: Data,s: S,b: N.U256) -> Type: Unit
def projection(-S: Data,s: S) -> Unit: Unit{}
def gifts(-S: Data) -> C.GiftRule(S,invariant(S)): s => b => g => fit => h => h
def keeps(-S: Data,r: ViewOutcome,+s: S,b: N.U256) ->
  F.Keeps(S,Unit,invariant(S),projection(S),Unit{},b,tree(S,r,s)):
  match r:
    case Refuse{}: Unit{}
    case Answer{bs}: (Unit{},{==})
def observed(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~method: Call -> U.Method<S>,~answer: Call -> F.Bytes,
       checked: R.Checked(S,Call,method,answer)) -> C.StepRule(S,Unit,invariant(S),projection(S),entry(S,Call,decode,method)):
  +s => +b => +e => +d => fit => h =>
    +bal = N.U256.add_wrap(b,C.pay(e))
    p = raw(S,Call,method,answer,checked,decode(d),s,bal,e)
    %Equal.sym(F.Run<S>,entry(S,Call,decode,method,s,bal,e,d),tree(S,classify(Call,answer,decode(d),RT.zero(C.pay(e))),s),p) : F.Keeps(S,Unit,invariant(S),projection(S),Unit{},bal,_)
    keeps(S,classify(Call,answer,decode(d),RT.zero(C.pay(e))),s,bal)
def compare_result(-S: Data,+active: Bool,+r: ViewOutcome,+s: S) -> Require(S,active,s,r,Nil{},caught(S,r,s)):
  match active:
    case True{}: ({==},{==})
    case False{}: Unit{}
def terminal(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~answer: Call -> F.Bytes,~claim: Call -> Bool,
             +r: ViewOutcome,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,
             eq: {classify(Call,answer,decode(d),RT.zero(C.pay(e))) == r : ViewOutcome}) ->
   L.Local(S,Unit,invariant(S),projection(S),predicate(S,Call,decode,answer,claim),tree(S,r,s),L.open(S,e,d,s,b),b):
  match r:
    case Refuse{}:
      %Equal.sym(ViewOutcome,classify(Call,answer,decode(d),RT.zero(C.pay(e))),Refuse{},eq) : Require(S,mentioned(Call,claim,decode(d)),s,_,Nil{},L.Reverted{Nil{}})
      compare_result(S,mentioned(Call,claim,decode(d)),Refuse{},s)
    case Answer{+bytes}:
      %Equal.sym(ViewOutcome,classify(Call,answer,decode(d),RT.zero(C.pay(e))),Answer{bytes},eq) : Require(S,mentioned(Call,claim,decode(d)),s,_,Nil{},L.Returned{s,bytes})
      compare_result(S,mentioned(Call,claim,decode(d)),Answer{bytes},s)
def closed(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~method: Call -> U.Method<S>,~answer: Call -> F.Bytes,~claim: Call -> Bool,
       checked: R.Checked(S,Call,method,answer)) -> L.Rule(S,Unit,invariant(S),projection(S),predicate(S,Call,decode,answer,claim),entry(S,Call,decode,method)):
  +s => +b => +e => +d => fit => h =>
    +bal = N.U256.add_wrap(b,C.pay(e))
    +r = classify(Call,answer,decode(d),RT.zero(C.pay(e)))
    p = raw(S,Call,method,answer,checked,decode(d),s,bal,e)
    %Equal.sym(F.Run<S>,entry(S,Call,decode,method,s,bal,e,d),tree(S,r,s),p) : L.Local(S,Unit,invariant(S),projection(S),predicate(S,Call,decode,answer,claim),_,L.open(S,e,d,s,bal),bal)
    terminal(S,Call,decode,answer,claim,r,s,bal,e,d,{==})
