import Base
import ./chain.bend as C
import ./uniform.bend as U
import ./trace.bend as F
import ./checked_words.bend as W
import ./numbers.bend as N
import ./runtime.bend as R

# Pure subexpressions of a statement see one environment and the state
# at that statement. The next bind observes all preceding writes.
def inspect(-S: Data,-A: Type,f: C.Env -> S -> A) -> C.Tx(S,A):
  C.Tx.bind(S,C.Env,A,U.environment(S,C.Env,e => e),env => U.read(S,A,s => f(env,s)))
def assign(-S: Data,f: C.Env -> S -> S) -> C.Tx(S,Unit):
  C.Tx.bind(S,C.Env,Unit,U.environment(S,C.Env,e => e),env => U.write(S,s => f(env,s)))
def require_le(-S: Data,+lo: N.U256,+hi: N.U256,reason: F.Bytes) -> C.Tx(S,W.Bound(lo,hi)):
  W.need(C.Tx(S,W.Bound(lo,hi)),lo,hi,U.halt(S,W.Bound(lo,hi),reason),
    h => C.Tx.pure(S,W.Bound(lo,hi),h))
def require(-S: Data,test: C.Env -> S -> Bool,reason: F.Bytes) -> C.Tx(S,Unit):
  C.Tx.bind(S,Bool,Unit,inspect(S,Bool,test),ok => U.guard(S,Unit,ok,reason,C.Tx.pure(S,Unit,Unit{})))

def fit(-S: Data,checked: W.GuardedWord) -> C.Tx(S,N.U256):
  match checked:
    case W.GuardedWord{result,ok}: U.guard(S,N.U256,ok,R.panic(),C.Tx.pure(S,N.U256,result))

def emit(-S: Data,get: C.Env -> S -> F.Log) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Log,Unit,inspect(S,F.Log,get),event => U.emit(S,event))

def send(-S: Data,target: C.Env -> S -> F.Address,amount: C.Env -> S -> N.U256) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Address,Unit,inspect(S,F.Address,target),to =>
    C.Tx.bind(S,N.U256,Unit,inspect(S,N.U256,amount),value => U.send(S,to,value)))
