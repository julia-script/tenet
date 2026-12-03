import Base
import ./uniform.bend as U
import ./stretch.bend as L
import ./view_traces.bend as V
import ./chain.bend as C
import ./runtime.bend as RT
import ./trace.bend as F
import ./numbers.bend as N

# A terminal receipt determines the surviving storage and return or revert data.
# Event receipts preserve the order in which the frame emitted its logs.
type Receipt<-S: Data> is Data:
  Returned{state: S,data: F.Bytes}
  Reverted{data: F.Bytes}
  Emitted{event: F.Log,rest: Receipt<S>}
def tree(-S: Data,r: Receipt<S>) -> F.Run<S>:
  match r:
    case Returned{s,d}: F.Over{s,d}
    case Reverted{d}: F.Stop{d}
    case Emitted{l,rest}: F.Logged{l,tree(S,rest)}
def end(-S: Data,r: Receipt<S>) -> L.End<S>:
  match r:
    case Returned{s,d}: L.Returned{s,d}
    case Reverted{d}: L.Reverted{d}
    case Emitted{l,rest}: end(S,rest)
def events(-S: Data,r: Receipt<S>,prefix: List<&2,F.Log>) -> List<&2,F.Log>:
  match r:
    case Returned{s,d}: prefix
    case Reverted{d}: prefix
    case Emitted{l,rest}: events(S,rest,L.append_log(prefix,l))
def Answers(-S: Data,-Call: Data) -> Type:
  Call -> C.Env -> S -> N.U256 -> Receipt<S>
def checked(-S: Data,-Call: Data,-method: Call -> U.Method<S>,-answers: Answers(S,Call)) -> Type:
  @c: Call -> @e: C.Env -> @s: S -> @b: N.U256 ->
  {U.run(S,U.step(S,Call,method,c),e,s,b) == tree(S,answers(c,e,s,b)) : F.Run<S>}
def classify(-S: Data,-Call: Data,answers: Answers(S,Call),chosen: Maybe<&2,Call>,e: C.Env,s: S,b: N.U256) -> Receipt<S>:
  match chosen:
    case None{}: Reverted{Nil{}}
    case Some{c}: answers(c,e,s,b)
def predicate(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,answers: Answers(S,Call),c: L.Span<S>,result: L.End<S>) -> Type:
  match c:
    case L.Span{e,d,s,b,st,bal,history,logs}:
      +r = classify(S,Call,answers,decode(d),e,s,b)
      ({end(S,r) == result : L.End<S>} & {logs == events(S,r,Nil{}) : List<&2,F.Log>})
def raw(~S: Data,~Call: Data,~method: Call -> U.Method<S>,~answers: Answers(S,Call),
        table: checked(S,Call,method,answers),+chosen: Maybe<&2,Call>,+e: C.Env,+s: S,+b: N.U256) ->
  {U.run(S,U.decoded(S,Call,chosen,method),e,s,b) == tree(S,classify(S,Call,answers,chosen,e,s,b)) : F.Run<S>}:
  match chosen:
    case None{}: {==}
    case Some{c}: table(c,e,s,b)
def keeps(-S: Data,r: Receipt<S>,b: N.U256) -> F.Keeps(S,Unit,V.invariant(S),V.projection(S),Unit{},b,tree(S,r)):
  match r:
    case Reverted{d}: Unit{}
    case Returned{s,d}: (Unit{},{==})
    case Emitted{l,rest}: keeps(S,rest,b)
def observed(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~method: Call -> U.Method<S>,~answers: Answers(S,Call),
             table: checked(S,Call,method,answers)) -> C.StepRule(S,Unit,V.invariant(S),V.projection(S),V.entry(S,Call,decode,method)):
  +s => +b => +e => +d => fit => h =>
    +bal = N.U256.add_wrap(b,C.pay(e))
    +r = classify(S,Call,answers,decode(d),e,s,bal)
    p = raw(S,Call,method,answers,table,decode(d),e,s,bal)
    %Equal.sym(F.Run<S>,V.entry(S,Call,decode,method,s,bal,e,d),tree(S,r),p) : F.Keeps(S,Unit,V.invariant(S),V.projection(S),Unit{},bal,_)
    keeps(S,r,bal)
def recorded(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~answers: Answers(S,Call),
    r: Receipt<S>,+prefix: List<&2,F.Log>,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,
    final: {end(S,classify(S,Call,answers,decode(d),e,s,b)) == end(S,r) : L.End<S>},
    order: {events(S,r,prefix) == events(S,classify(S,Call,answers,decode(d),e,s,b),Nil{}) : List<&2,F.Log>}) ->
  L.Local(S,Unit,V.invariant(S),V.projection(S),predicate(S,Call,decode,answers),tree(S,r),L.Span{e,d,s,b,s,b,L.First{},prefix},b):
  match r:
    case Returned{st,x}: (final,order)
    case Reverted{x}: (final,order)
    case Emitted{l,rest}: recorded(S,Call,decode,answers,rest,L.append_log(prefix,l),s,b,e,d,final,order)
def terminal(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~answers: Answers(S,Call),
             +r: Receipt<S>,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,
             +eq: {classify(S,Call,answers,decode(d),e,s,b) == r : Receipt<S>}) ->
  L.Local(S,Unit,V.invariant(S),V.projection(S),predicate(S,Call,decode,answers),tree(S,r),L.open(S,e,d,s,b),b):
  recorded(S,Call,decode,answers,r,Nil{},s,b,e,d,
    Equal.cong(Receipt<S>,L.End<S>,end(S),classify(S,Call,answers,decode(d),e,s,b),r,eq),
    Equal.cong(Receipt<S>,List<&2,F.Log>,ans => events(S,ans,Nil{}),r,classify(S,Call,answers,decode(d),e,s,b),
      Equal.sym(Receipt<S>,classify(S,Call,answers,decode(d),e,s,b),r,eq)))
def closed(~S: Data,~Call: Data,~decode: F.Bytes -> Maybe<&2,Call>,~method: Call -> U.Method<S>,~answers: Answers(S,Call),
           table: checked(S,Call,method,answers)) -> L.Rule(S,Unit,V.invariant(S),V.projection(S),predicate(S,Call,decode,answers),V.entry(S,Call,decode,method)):
  +s => +b => +e => +d => fit => h =>
    +bal = N.U256.add_wrap(b,C.pay(e))
    +r = classify(S,Call,answers,decode(d),e,s,bal)
    p = raw(S,Call,method,answers,table,decode(d),e,s,bal)
    %Equal.sym(F.Run<S>,V.entry(S,Call,decode,method,s,bal,e,d),tree(S,r),p) : L.Local(S,Unit,V.invariant(S),V.projection(S),predicate(S,Call,decode,answers),_,L.open(S,e,d,s,bal),bal)
    terminal(S,Call,decode,answers,r,s,bal,e,d,{==})
def reject_if(-S: Data,condition: Bool,answer: Receipt<S>) -> Receipt<S>:
  match condition:
    case True{}: Reverted{Nil{}}
    case False{}: answer
def with_value(-S: Data,e: C.Env,answer: Receipt<S>) -> Receipt<S>:
  reject_if(S,Bool.not(RT.zero(C.pay(e))),answer)
def row(-S: Data,-Call: Data,-method: Call -> U.Method<S>,selected: Call,answer: C.Env -> S -> N.U256 -> Receipt<S>) -> Type:
  @e: C.Env -> @s: S -> @b: N.U256 ->
  {U.run(S,U.step(S,Call,method,selected),e,s,b) == tree(S,answer(e,s,b)) : F.Run<S>}
def body(-S: Data,method: U.Method<S>) -> C.Tx(S,F.Bytes):
  match method:
    case U.Nonpayable{action}: action
    case U.Payable{action}: action
def nonpayable(-S: Data,+ok: Bool,-action: C.Tx(S,F.Bytes),-e: C.Env,-s: S,-b: N.U256,-r: Receipt<S>,
              agrees: {U.run(S,action,e,s,b) == tree(S,r) : F.Run<S>}) ->
  {U.run(S,U.guard(S,F.Bytes,ok,Nil{},action),e,s,b) == tree(S,reject_if(S,Bool.not(ok),r)) : F.Run<S>}:
  match ok:
    case True{}: agrees
    case False{}: {==}

def Bound(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,method: Call -> U.Method<S>,selected: Call,
          answer: C.Env -> S -> N.U256 -> Receipt<S>) -> Type:
  @e: C.Env -> @s: S -> @b: N.U256 -> @d: F.Bytes -> {decode(d) == Some{selected} : Maybe<&2,Call>} ->
  {U.run(S,U.entry(S,Call,decode,method,d),e,s,b) == tree(S,answer(e,s,b)) : F.Run<S>}
def establish(-S: Data,-Call: Data,-decode: F.Bytes -> Maybe<&2,Call>,-method: Call -> U.Method<S>,-selected: Call,
              -answer: C.Env -> S -> N.U256 -> Receipt<S>,agrees: row(S,Call,method,selected,answer)) ->
  Bound(S,Call,decode,method,selected,answer):
  +e => +s => +b => +d => chosen =>
    %Equal.sym(Maybe<&2,Call>,decode(d),Some{selected},chosen) : {U.run(S,U.decoded(S,Call,_,method),e,s,b) == tree(S,answer(e,s,b)) : F.Run<S>}
    agrees(e,s,b)

# CREATE starts writable, with the contract's empty storage. The selected
# constructor arguments come from decoding the raw creation argument bytes.
def creation(e: C.Env) -> C.Env:
  match e:
    case C.Env{who,value,time,height,account,chain,ro}: C.Env{who,value,time,height,account,chain,False{}}
def CreateRow(-S: Data,-Args: Data,empty: S,method: Args -> U.Method<S>,selected: Args,answer: C.Env -> S -> N.U256 -> Receipt<S>) -> Type:
  @e: C.Env -> @b: N.U256 ->
    {U.run(S,U.step(S,Args,method,selected),creation(e),empty,b) == tree(S,answer(creation(e),empty,b)) : F.Run<S>}
def Created(-S: Data,-Args: Data,empty: S,init: C.Ctor(S),decode: F.Bytes -> Maybe<&2,Args>,selected: Args,answer: C.Env -> S -> N.U256 -> Receipt<S>) -> Type:
  @pre: N.U256 -> @e: C.Env -> @d: F.Bytes -> N.U256.Fits(pre,C.pay(e)) -> {decode(d) == Some{selected} : Maybe<&2,Args>} ->
    {U.run(S,init(d),creation(e),empty,N.U256.add_wrap(pre,C.pay(e))) == tree(S,answer(creation(e),empty,N.U256.add_wrap(pre,C.pay(e)))) : F.Run<S>}
def created_from(-S: Data,-Args: Data,-empty: S,-decode: F.Bytes -> Maybe<&2,Args>,-method: Args -> U.Method<S>,-selected: Args,
                 -answer: C.Env -> S -> N.U256 -> Receipt<S>,agrees: CreateRow(S,Args,empty,method,selected,answer)) ->
  Created(S,Args,empty,U.entry(S,Args,decode,method),decode,selected,answer):
  +pre => +e => +d => fits => chosen =>
    +b = N.U256.add_wrap(pre,C.pay(e))
    %Equal.sym(Maybe<&2,Args>,decode(d),Some{selected},chosen) : {U.run(S,U.decoded(S,Args,_,method),creation(e),empty,b) == tree(S,answer(creation(e),empty,b)) : F.Run<S>}
    agrees(e,b)
