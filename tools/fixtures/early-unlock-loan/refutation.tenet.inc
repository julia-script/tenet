# Appended to the original structured guard for the mutated source.
# Its symbols are the same definitions referenced by the generated guard rule.
import Tenet.Uniform as U
import Tenet.Frame as F
import Tenet.Chain as C
import Tenet.Runtime as RT
import Tenet.Stretch as S
import Tenet.GuardProjection as G
import Tenet.Numbers as N

def z() -> N.U256: Word.zero(256n)
def o() -> N.U256: N.U256.one()
def a() -> F.Address: Word.zero(160n)
def wallet() -> C.Env: C.Env{a(),z(),z(),z(),a(),z(),False{}}
def input() -> F.Bytes: RT.prefix(408733521,RT.bytes(z(),RT.bytes(z(),Nil{})))
def initial() -> V.Lender: V.Lender.write.held(o(),V.empty_state())
def Mark() -> Data: G.Projection<N.U256,Unit>
def Rule() -> Type:
  S.Rule(V.Lender,Mark,s => b => Lender.Inv(s,b),tenetTr,held_while_lending,V.observed_entry)
def first(tree: F.Run<V.Lender>) -> Maybe<&2,Unit>:
  match tree:
    case F.Yield{s,q,k}: held_while_lending.mark(s)
    case other: Some{Unit{}}
def credit() -> N.U256: N.U256.add_wrap(z(),C.pay(wallet()))
def seen(s: V.Lender,b: N.U256,e: C.Env,d: F.Bytes) -> Type:
  {first(V.observed_entry(s,b,e,d)) == None{} : Maybe<&2,Unit>}
def cleared() -> seen(initial(),credit(),wallet(),input()): {==}
def active() -> {held_while_lending.mark(initial()) == Some{Unit{}} : Maybe<&2,Unit>}: {==}
def yes(x: Maybe<&2,Unit>) -> Type:
  match x:
    case Some{u}: Unit
    case None{}: Empty
def incompatible(h: {None{} == Some{Unit{}} : Maybe<&2,Unit>}) -> Empty:
  %Equal.sym(Maybe<&2,Unit>,None{},Some{Unit{}},h) : yes(_)
  Unit{}
def boundary(start: Maybe<&2,Unit>,-end: Maybe<&2,Unit>,on: {start == Some{Unit{}} : Maybe<&2,Unit>},
    policy: G.protects(Unit,start,end)) -> {end == Some{Unit{}} : Maybe<&2,Unit>}:
  match start:
    case None{}: C.absurd({end == Some{Unit{}} : Maybe<&2,Unit>},incompatible(on))
    case Some{Unit{}}: policy
def issued(+s: V.Lender,+b: N.U256,+e: C.Env,+d: F.Bytes,tree: F.Run<V.Lender>,
    on: {held_while_lending.mark(s) == Some{Unit{}} : Maybe<&2,Unit>},local: S.Local(V.Lender,Mark,s0 => b0 => Lender.Inv(s0,b0),tenetTr,held_while_lending,tree,S.open(V.Lender,e,d,s,b),b)) ->
    {first(tree) == Some{Unit{}} : Maybe<&2,Unit>}:
  match tree:
    case F.Yield{st,q,k}:
      (edge,tail) = local
      boundary(held_while_lending.mark(s),held_while_lending.mark(st),on,edge)
    case F.Over{s,x}: {==}
    case F.Stop{x}: {==}
    case F.Logged{x,r}: {==}
    case F.Ask{s,q,k}: {==}
def goal(+s: V.Lender,+b: N.U256,+e: C.Env,+d: F.Bytes) -> Type:
  S.Local(V.Lender,Mark,s0 => b0 => Lender.Inv(s0,b0),tenetTr,held_while_lending,V.observed_entry(s,b,e,d),S.open(V.Lender,e,d,s,b),b)
def incoming() -> N.U256.Fits(z(),C.pay(wallet())): {==}
def conflict(-m: Maybe<&2,Unit>,observed: {m == None{} : Maybe<&2,Unit>},promised: {m == Some{Unit{}} : Maybe<&2,Unit>}) -> Empty:
  incompatible(Equal.trans(Maybe<&2,Unit>,None{},m,Some{Unit{}},Equal.sym(Maybe<&2,Unit>,m,None{},observed),promised))
def invalid(+s: V.Lender,+b: N.U256,+e: C.Env,+d: F.Bytes,on: {held_while_lending.mark(s) == Some{Unit{}} : Maybe<&2,Unit>},
    observed: seen(s,b,e,d),h: goal(s,b,e,d)) -> Empty:
  conflict(first(V.observed_entry(s,b,e,d)),observed,issued(s,b,e,d,V.observed_entry(s,b,e,d),on,h))
def counterexample(+s: V.Lender,+b: N.U256,+e: C.Env,+d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),
    on: {held_while_lending.mark(s) == Some{Unit{}} : Maybe<&2,Unit>},observed: seen(s,N.U256.add_wrap(b,C.pay(e)),e,d),claim: Rule) -> Empty:
  invalid(s,N.U256.add_wrap(b,C.pay(e)),e,d,on,observed,claim(s,b,e,d,fit,Unit{}))
def refuted(claim: Rule) -> Empty:
  counterexample(initial(),z(),wallet(),input(),incoming(),active(),cleared(),claim)
