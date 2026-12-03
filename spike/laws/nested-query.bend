import Base
import ../../base/chain.bend as C
import ../../base/trace.bend as F
import ../../base/numbers.bend as N
import ../../base/stretch.bend as L
import ./premises.bend as P

def read(s: Unit,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Unit>: F.Over{s,d}
def query() -> F.Run<Unit>: F.Ask{Unit{},F.Query{Word.zero(160n),Nil{}},s => b => r => F.Over{s,Nil{}}}
def never(c: L.Span<Unit>,ending: L.End<Unit>) -> Type: Empty
def nested() -> Type:
  L.At(Unit,never,read,L.StaticEnter{P.ordinary(),Nil{},L.Here{}},
    L.open(Unit,P.ordinary(),Nil{},Unit{},P.zero()),P.zero(),query())
def rejects_vacuity(at: nested()) -> Empty: at({==})
