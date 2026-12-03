import Base
import ./stretch.bend as L

# The physical transient projection and the conditional guard payload are
# separately visible. Equality at resume preserves both components.
type Projection<-T: Data,-P: Data> is Data:
  Projection{transient: T,held: Maybe<&2,P>}
type Fields<-A: Data,-B: Data> is Data:
  Fields{head: A,tail: B}
def capture(-P: Data,on: Bool,value: P) -> Maybe<&2,P>:
  match on:
    case False{}: None{}
    case True{}: Some{value}
def project(-S: Data,-T: Data,-P: Data,physical: S -> T,lock: S -> Maybe<&2,P>,+s: S) -> Projection<T,P>:
  Projection{physical(s),lock(s)}
def physical(-T: Data,-P: Data,m: Projection<T,P>) -> T:
  match m:
    case Projection{t,p}: t
def held(-T: Data,-P: Data,m: Projection<T,P>) -> Maybe<&2,P>:
  match m:
    case Projection{t,p}: p
def same_held(-T: Data,-P: Data,-a: Projection<T,P>,-b: Projection<T,P>,
    same: {a == b : Projection<T,P>}) -> {held(T,P,a) == held(T,P,b) : Maybe<&2,P>}:
  Equal.cong(Projection<T,P>,Maybe<&2,P>,m => held(T,P,m),a,b,same)
def same_transient(-T: Data,-P: Data,-a: Projection<T,P>,-b: Projection<T,P>,
    same: {a == b : Projection<T,P>}) -> {physical(T,P,a) == physical(T,P,b) : T}:
  Equal.cong(Projection<T,P>,T,m => physical(T,P,m),a,b,same)

def protects(-P: Data,start: Maybe<&2,P>,end: Maybe<&2,P>) -> Type:
  match start:
    case None{}: Unit
    case Some{p}: {end == Some{p} : Maybe<&2,P>}
def endpoint(~S: Data,~P: Data,~mark: S -> Maybe<&2,P>,initial: S,end: L.End<S>) -> Type:
  match end:
    case L.Returned{s,d}: protects(P,mark(initial),mark(s))
    case L.Issued{s,edge}: protects(P,mark(initial),mark(s))
    case L.Reverted{d}: Unit
def visible(~S: Data,~P: Data,~mark: S -> Maybe<&2,P>,c: L.Span<S>,end: L.End<S>) -> Type:
  match c:
    case L.Span{e,d,initial,f,start,b,h,logs}: endpoint(S,P,mark,initial,end)
