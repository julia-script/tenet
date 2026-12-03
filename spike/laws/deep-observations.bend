import Base
import ../../base/chain.bend as C
import ../../base/trace.bend as F
import ../../base/numbers.bend as N
import ../../base/observations.bend as O
import ../../base/deep_observations.bend as D
import ./premises.bend as P

def read(s: Bool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Bool>: F.Over{s,d}
def asking() -> C.Job<Bool>: C.Frame{F.Ask{True{},F.Query{Word.zero(160n),Nil{}},s => b => r => F.Over{s,Nil{}}}}
def inside() -> D.Point<Bool>: D.InsideRead{O.AtRead{},True{},P.zero(),P.ordinary(),Nil{},D.Original{O.AtReturn{}}}
def nested_return() -> D.Located(Bool,read,inside(),True{},P.zero(),asking(),True{},P.zero()):
  (Unit{},({==},{==}),{==},({==},{==}))
def reject_fake(h: D.Located(Bool,read,D.InsideRead{O.Between{},True{},P.zero(),P.ordinary(),Nil{},D.Original{O.AtReturn{}}},
                           True{},P.zero(),C.Batch{},True{},P.zero())) -> Empty:
  (not_a_read,rest) = h
  not_a_read
