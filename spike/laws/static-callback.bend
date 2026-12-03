import Base
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/observations.bend as O
import ../../base/segments.bend as M

def read(s: Bool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Bool>: F.Over{s,d}
def query(s: Bool,q: F.Query) -> F.Run<Bool>:
  F.Ask{s,q,back => b => reply => F.Over{back,Nil{}}}
def requires_false(e: C.Env,d: F.Bytes,a: Bool,b: Bool,o: F.Out) -> Type: Empty

# In an EVM static callback this prefix can reach the nested view's return.
# The existing point relation makes this choice impossible for every account.
def point_missing(s: Bool,b: N.U256,q: F.Query,env: C.Env,t: Bool,v: N.U256,
    at: O.Located(Bool,read,O.InsideCall{O.Enter{env,Nil{},O.AtReturn{}}},s,b,
                  C.Frame{query(s,q)},t,v)) -> Empty: at

# A mismatched focus produces Unit even if the chosen law is Empty. Passing
# this theorem does not imply any property of the actual nested callback.
def focus_vacuous(s: Bool,b: N.U256,q: F.Query,env: C.Env) ->
    M.At(Bool,requires_false,read,M.Below{M.Enter{env,Nil{},M.End{}}},s,b,
         C.Frame{query(s,q)},env,Nil{},s): Unit{}

# A try-call can catch a callee's revert and commit. Its Refused constructor
# records no inner script: different speculative callback histories have the
# same committing witness. A separate InsideCall prefix can still observe
# either history before rollback.
def caught(+s: Bool,q: F.Request) -> F.Run<Bool>:
  F.Yield{s,q,back => b => reply => F.Over{back,Nil{}}}
def caught_valid(+s: Bool,+b: N.U256,q: F.Request,bytes: F.Bytes) ->
    C.Valid(Bool,read,C.Refused{bytes,C.ReturnFrame{}},s,b,C.Frame{caught(s,q)},s,b):
  ({==},{==})
