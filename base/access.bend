import Base
import ./chain.bend as C
import ./uniform.bend as U

# Pure subexpressions of a statement see one environment and the state
# at that statement. The next bind observes all preceding writes.
def inspect(-S: Data,-A: Type,f: C.Env -> S -> A) -> C.Tx(S,A):
  C.Tx.bind(S,C.Env,A,U.environment(S,C.Env,e => e),env => U.read(S,A,s => f(env,s)))
def assign(-S: Data,f: C.Env -> S -> S) -> C.Tx(S,Unit):
  C.Tx.bind(S,C.Env,Unit,U.environment(S,C.Env,e => e),env => U.write(S,s => f(env,s)))
