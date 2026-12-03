import Base
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N

# The layout supplies a canonical path (including its field, ALL map keys and
# record members), and computes the final physical slot including member offset.
type Logical is Data:
  Logical{owner: F.Address, transient: Bool, path: F.Bytes}
type Physical is Data:
  Physical{slot: N.U256, mask: N.U256}

def eq_bytes(xs: F.Bytes,ys: F.Bytes) -> Bool:
  match xs ys:
    case Nil{} Nil{}: True{}
    case Con{x,xt} Con{y,yt}: Bool.and(Cmp.is_eq(Word.cmp(8n,x,y)),eq_bytes(xt,yt))
    case a b: False{}

def distinct_bits(a: Physical,b: Physical) -> Bool:
  match a b:
    case Physical{slot,mask} Physical{other,bits}:
      Bool.or(Bool.not(Cmp.is_eq(Word.cmp(256n,slot,other))),
        Cmp.is_eq(Word.cmp(256n,Word.and(256n,mask,bits),Word.zero(256n))))

def apart(~place: Logical -> Physical,a: Logical,b: Logical) -> Bool:
  match a b:
    case Logical{+who,+t,+path} Logical{+other,+u,+key}:
      Bool.or(Bool.not(Cmp.is_eq(Word.cmp(160n,who,other))),Bool.or(Bool.xor(t,u),Bool.or(eq_bytes(path,key),
        distinct_bits(place(Logical{who,t,path}),place(Logical{other,u,key})))))

def against(~place: Logical -> Physical,+p: Logical,xs: List<&2,Logical>) -> Bool:
  match xs:
    case Nil{}: True{}
    case Con{q,qs}: Bool.and(apart(place,p,q),against(place,p,qs))
def separated(~place: Logical -> Physical,xs: List<&2,Logical>) -> Bool:
  match xs:
    case Nil{}: True{}
    case Con{p,+ps}: Bool.and(against(place,p,ps),separated(place,ps))

# An observation label includes the enclosing EVM frame depth. Creation
# returns the installed runtime and invocation returns the method's ABI bytes.
type GasPolicy is Data:
  Available{}
  Stipend2300{}
type Label is Data:
  Creating{depth: Nat, env: C.Env, arguments: F.Bytes}
  Entering{depth: Nat, env: C.Env, calldata: F.Bytes}
  Emitting{depth: Nat, event: F.Log}
  Calling{depth: Nat, request: F.Request, static: Bool, gas: GasPolicy}
  Querying{depth: Nat, query: F.Query}
  Answering{depth: Nat, reply: F.Reply}
  Returning{depth: Nat, data: F.Bytes}
  Reverting{depth: Nat, data: F.Bytes}
type Observation<-A: Data> is Data:
  Seen{label: Label, account: A, balance: N.U256, committed: List<&2,F.Log>}

# Both sides expose the entire physical slot map. Initial unrelated physical
# cells and preserved packed padding are carried through the source projection.
def Slots(A: Data) -> Type: A -> F.Address -> Bool -> N.U256 -> N.U256
def relates(-S: Data,-P: Data,project: Slots(S),load: Slots(P),model: Observation<S>,vm: Observation<P>) -> Type:
  match model vm:
    case Seen{a,s,b,l} Seen{x,p,v,m}:
      ({a == x : Label} & ({b == v : N.U256} & ({l == m : List<&2,F.Log>} &
        (@+owner: F.Address -> @+transient: Bool -> @+slot: N.U256 ->
         {project(s,owner,transient,slot) == load(p,owner,transient,slot) : N.U256}))))

def matched(~S: Data,~P: Data,~project: Slots(S),~load: Slots(P),xs: List<&2,Observation<S>>,ys: List<&2,Observation<P>>,prefix: Bool) -> Type:
  match xs ys:
    case Nil{} Nil{}: Unit
    case Con{a,as} Nil{}: Bool.pick(Type,prefix,Unit,Empty)
    case Nil{} Con{x,rest}: Empty
    case Con{a,as} Con{x,rest}: (relates(S,P,project,load,a,x) & matched(S,P,project,load,as,rest,prefix))

# Only the trusted EVM semantics can classify an actual resource exception.
# Every label preceding it still has to be matched. Unimplemented instructions
# and incomplete metering or interpretation supply no proof.
type Rollback<-P: Data> is Data:
  Rollback{before: P, pre_value: N.U256, prior_logs: List<&2,F.Log>, after: P, balance: N.U256, logs: List<&2,F.Log>, output: F.Bytes}
def restored(~P: Data,~load: Slots(P),r: Rollback<P>) -> Type:
  match r:
    case Rollback{a,b,logs,x,v,m,output}:
      ({b == v : N.U256} & ({logs == m : List<&2,F.Log>} & ({output == Nil{} : F.Bytes} &
        (@+owner: F.Address -> @+t: Bool -> @+slot: N.U256 -> {load(a,owner,t,slot) == load(x,owner,t,slot) : N.U256}))))
type Disposition<-P: Data> is Data:
  Finished{trace: List<&2,Observation<P>>}
  OutOfGas{prefix: List<&2,Observation<P>>, rollback: Rollback<P>}
  StackLimit{prefix: List<&2,Observation<P>>, rollback: Rollback<P>}
  Unresolved{}
def simulates(~S: Data,~P: Data,~project: Slots(S),~load: Slots(P),src: List<&2,Observation<S>>,actual: Disposition<P>) -> Type:
  match actual:
    case Finished{trace}: matched(S,P,project,load,src,trace,False{})
    case OutOfGas{before,r}: (matched(S,P,project,load,src,before,True{}) & restored(P,load,r))
    case StackLimit{before,r}: (matched(S,P,project,load,src,before,True{}) & restored(P,load,r))
    case Unresolved{}: Empty

# The source/VM runners deliver the paths they touched on this prefix. The
# surrounding universal statement quantifies raw creation/call inputs, related
# initial accounts and admissible foreign executions; neither runner chooses
# the other's path or result.
def Refinement(~S: Data,~P: Data,~place: Logical -> Physical,~project: Slots(S),~load: Slots(P),
               touch: List<&2,Logical>,src: List<&2,Observation<S>>,actual: Disposition<P>) -> Type:
  {separated(place,touch) == True{} : Bool} -> simulates(S,P,project,load,src,actual)

type Invocation<-S: Data,-P: Data> is Data:
  Deploy{empty: S, allocation: P, prefunding: N.U256, env: C.Env, arguments: F.Bytes}
  Invoke{state: S, allocation: P, balance: N.U256, env: C.Env, calldata: F.Bytes}

# Signature of the complete theorem. Interpreters, the touched-path
# computation and adversary rules must be fixed independently of each proof.
# Index n selects the finite execution prefix whose interactions are compared.
def AllRuns(~S: Data,~P: Data,~A: Data,~place: Logical -> Physical,~project: Slots(S),~load: Slots(P),
            ~related: Invocation<S,P> -> Type,~admissible: Invocation<S,P> -> A -> Type,
            ~touched: Invocation<S,P> -> A -> Nat -> List<&2,Logical>,
            ~source: Invocation<S,P> -> A -> Nat -> List<&2,Observation<S>>,
            ~machine: F.Bytes -> F.Bytes -> Invocation<S,P> -> A -> Nat -> Disposition<P>,
            +creation: F.Bytes,+runtime: F.Bytes) -> Type:
  @+start: Invocation<S,P> -> @+schedule: A -> @+n: Nat -> related(start) -> admissible(start,schedule) ->
  Refinement(S,P,place,project,load,touched(start,schedule,n),source(start,schedule,n),machine(creation,runtime,start,schedule,n))
