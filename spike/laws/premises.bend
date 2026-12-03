import Base
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N

def zero() -> N.U256: Word.zero(256n)
def ordinary() -> C.Env:
  C.Env{Word.zero(160n),zero(),zero(),zero(),Word.zero(160n),zero(),False{}}
def no_stake(s: Bool,b: N.U256) -> Type: Unit
def transient(s: Bool) -> Bool: s
def setter(s: Bool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Bool>: F.Over{True{},Nil{}}

# A successful TSTORE(0,1) is legal on a non-static zero-value invocation.
# This script is committed by the operational semantics.
def commits() -> C.Valid(Bool,setter,C.Invoke{ordinary(),Nil{},True{},zero(),C.ReturnFrame{},C.EndBatch{}},
                          False{},zero(),C.Batch{},True{},zero()):
  ({==},({==},{==}),({==},{==}))

def only_true(b: Bool) -> Type:
  match b:
    case True{}: Unit
    case False{}: Empty
def incompatible(eq: {True{} == False{} : Bool}) -> Empty:
  %eq : only_true(_)
  Unit{}

# Under this transient projection the contract cannot meet C.sound's
# restoration premise, even with a trivial invariant and a valid script.
def reject_return(h: Unit & {True{} == False{} : Bool}) -> Empty:
  (inv,same) = h
  incompatible(same)
def setter_excluded(rule: C.StepRule(Bool,Bool,no_stake,transient,setter)) -> Empty:
  reject_return(rule(False{},zero(),ordinary(),Nil{},{==},Unit{}))

# The EVM allows a constructor to query a factory, write the answer, and
# return code. The relation C.LocalInit excludes the query independently
# of the answer, value or balances. The result type after the read is a
# real constructor continuation.
def on_reply(-S: Data,b: N.U256,r: F.Reply,k: F.Bytes -> Bool -> N.U256 -> F.Run<S>) -> F.Run<S>:
  match r:
    case F.Good{data}: k(data,True{},b)
    case F.Bad{reason}: F.Stop{reason}
def initializer(args: F.Bytes) -> C.Tx(Bool,F.Bytes):
  e => +s => b => k => F.Ask{s,F.Query{Word.zero(160n),args},back => liquid => reply => on_reply(Bool,liquid,reply,k)}
def no_local(-P: Type,h: Empty & P) -> Empty:
  (local,keeps) = h
  local
def ctor_excluded(h: C.InitRule(Bool,Bool,no_stake,transient,False{},False{},initializer)) -> Empty:
  no_local(F.Keeps(Bool,Bool,no_stake,transient,False{},zero(),C.Tx.run(Bool,initializer(Nil{}),ordinary(),False{},zero())),h(zero(),ordinary(),Nil{},{==}))
