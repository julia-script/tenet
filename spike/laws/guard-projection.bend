import Base
import ../../base/chain.bend as C

# Keep every physical transient field when adding a guard. Release is None;
# Some{p} includes the lock tag and any copyable payload (e.g. both reserves).
type Projection<-T: Data,-P: Data> is Data:
  Projection{transient: T,held: Maybe<&2,P>}
def project(-S: Data,-T: Data,-P: Data,physical: S -> T,lock: S -> Maybe<&2,P>,+s: S) -> Projection<T,P>:
  Projection{physical(s),lock(s)}
def transient(-T: Data,-P: Data,m: Projection<T,P>) -> T:
  match m:
    case Projection{t,p}: t
def held(-T: Data,-P: Data,m: Projection<T,P>) -> Maybe<&2,P>:
  match m:
    case Projection{t,p}: p

# These are consequences of the one equality produced by C.sound and
# delivered to F.Keeps/F.Moves. No ghost fact is added to C.Valid.
def unpack(-S: Data,-T: Data,-P: Data,-physical: S -> T,-lock: S -> Maybe<&2,P>,-st: S,-back: S,
    +same: {project(S,T,P,physical,lock,back) == project(S,T,P,physical,lock,st) : Projection<T,P>}) ->
    C.Facts({physical(back) == physical(st) : T},{lock(back) == lock(st) : Maybe<&2,P>}):
  (Equal.cong(Projection<T,P>,T,m => transient(T,P,m),project(S,T,P,physical,lock,back),project(S,T,P,physical,lock,st),same),
   Equal.cong(Projection<T,P>,Maybe<&2,P>,m => held(T,P,m),project(S,T,P,physical,lock,back),project(S,T,P,physical,lock,st),same))

# Transport uses the witness of K once, including when K holds an affine
# proof. A fact depending on storage outside the projection needs its own law.
def transport(-T: Data,-P: Data,-K: Maybe<&2,P> -> Type,-st: Projection<T,P>,-back: Projection<T,P>,
    same: {back == st : Projection<T,P>},owned: K(held(T,P,st))) -> K(held(T,P,back)):
  %Equal.sym(Projection<T,P>,back,st,same) : K(held(T,P,_))
  owned
