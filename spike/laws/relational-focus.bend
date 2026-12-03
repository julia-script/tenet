import Base
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/trace.bend as F
import ../../base/stretch.bend as L
import ../../base/relational_stretches.bend as A
import ./premises.bend as P

def paid() -> C.Env: C.Env{Word.zero(160n),N.U256.one(),P.zero(),P.zero(),Word.zero(160n),P.zero(),False{}}
def readonly(e: C.Env) -> Bool:
  match e:
    case C.Env{a,v,t,h,s,c,flag}: flag
def read(s: Bool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Bool>: F.Over{s,d}
def querying() -> F.Run<Bool>: F.Ask{True{},F.Query{Word.zero(160n),Nil{}},s => b => r => F.Over{s,Nil{}}}
def nested_data() -> F.Bytes: Con{Word.zero(8n),Nil{}}
def path() -> L.Path<Bool>: L.StaticEnter{paid(),nested_data(),L.Here{}}
def observes(e: C.Env,d: F.Bytes,a: Bool,b: Bool,o: F.Out) -> Type:
  ({readonly(e) == True{} : Bool} & ({C.pay(e) == P.zero() : N.U256} &
    ({d == nested_data() : F.Bytes} & ({a == True{} : Bool} & {b == True{} : Bool}))))
def concrete() -> A.At(Bool,observes,read,path(),P.zero(),querying(),paid(),Nil{},False{}):
  fit => ({==},{==},{==},{==},{==})

# A nested return uses the handed account and the constrained child context.
# Treating its starting state as the caller's original state is false.
def original(e: C.Env,d: F.Bytes,a: Bool,b: Bool,o: F.Out) -> Type: {a == False{} : Bool}
def refutes_wrong_start(h: A.At(Bool,original,read,path(),P.zero(),querying(),paid(),Nil{},False{})) -> Empty:
  P.incompatible(h({==}))

# This is a transition between contract states. The write before the failed
# payment remains part of this transition, including when the caller catches
# the failed payment and returns.
def paying() -> F.Run<Bool>:
  F.Yield{True{},F.Request{Word.zero(160n),P.zero(),Nil{}},s => b => r => F.Over{s,Nil{}}}
def changed(e: C.Env,d: F.Bytes,a: Bool,b: Bool,o: F.Out) -> Type:
  ({a == False{} : Bool} & {b == True{} : Bool})
def catches() -> A.At(Bool,changed,read,L.Refused{Nil{},L.Here{}},P.zero(),paying(),paid(),Nil{},False{}):
  ({==},{==})
