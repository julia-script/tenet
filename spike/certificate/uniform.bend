import Base
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/reply_bounds.bend as Replies

# One terminal representation for an ABI execution. An action's private
# result type occurs in its continuation, including for returning actions.
def Run(S: Data) -> Type: F.Run<S>
def Tx(S: Data,A: Type) -> Type: C.Tx(S,A)
def run(-S: Data,m: C.Tx(S,F.Bytes),e: C.Env,s: S,b: N.U256) -> F.Run<S>:
  C.Tx.run(S,m,e,s,b)

def halt(-S: Data,-A: Type,reason: F.Bytes) -> C.Tx(S,A):
  e => s => b => k => F.Stop{reason}

def guard(-S: Data,-A: Type,ok: Bool,reason: F.Bytes,m: C.Tx(S,A)) -> C.Tx(S,A):
  match ok:
    case True{}: m
    case False{}: halt(S,A,reason)

def static(e: C.Env) -> Bool:
  match e:
    case C.Env{caller,value,time,number,self,id,ro}: ro

def read(-S: Data,-A: Type,f: S -> A) -> C.Tx(S,A):
  e => +s => b => k => k(f(s),s,b)

def write(-S: Data,update: S -> S) -> C.Tx(S,Unit):
  +e => s => b => k => guard(S,Unit,Bool.not(static(e)),Nil{},C.Tx.pure(S,Unit,Unit{}))(e,update(s),b,k)

def log_result(-S: Data,ro: Bool,event: F.Log,rest: F.Run<S>) -> F.Run<S>:
  match ro:
    case True{}: F.Stop{Nil{}}
    case False{}: F.Logged{event,rest}

def emit(-S: Data,event: F.Log) -> C.Tx(S,Unit):
  e => s => b => k => log_result(S,static(e),event,k(Unit{},s,b))

def caller(e: C.Env) -> F.Address:
  match e:
    case C.Env{caller,value,time,number,self,id,ro}: caller

def environment(-S: Data,-A: Type,get: C.Env -> A) -> C.Tx(S,A):
  e => s => b => k => k(get(e),s,b)

def balance(-S: Data) -> C.Tx(S,N.U256):
  e => s => +b => k => k(b,s,b)

def resume(-S: Data,reply: F.Reply,s: S,b: N.U256,k: F.Reply -> S -> N.U256 -> F.Run<S>) -> F.Run<S>:
  Replies.deliver(S,Replies.limit(),reply,r => k(r,s,b))

def try_call(-S: Data,+request: F.Request) -> C.Tx(S,F.Reply):
  +e => s => b => k =>
    guard(S,F.Reply,Bool.not(Bool.and(static(e),Bool.not(Cmp.is_eq(Word.cmp(256n,F.Request.pay(request),Word.zero(256n)))))),Nil{},
      env => st => funds => next => F.Yield{st,request,back => liquid => reply => resume(S,reply,back,liquid,next)})(e,s,b,k)

def try_ask(-S: Data,query: F.Query) -> C.Tx(S,F.Reply):
  e => +s => +b => k => F.Ask{s,query,back => liquid => reply => resume(S,reply,s,b,k)}

def send_result(-S: Data,r: F.Reply) -> C.Tx(S,Unit):
  match r:
    case F.Good{bytes}: C.Tx.pure(S,Unit,Unit{})
    case F.Bad{error}: halt(S,Unit,error)

def send(-S: Data,to: F.Address,amount: N.U256) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Reply,Unit,try_call(S,F.Request{to,amount,Nil{}}),r => send_result(S,r))

# The method function contains the generated typed-Call case tree; its
# individual nonpayable arms use nonpayable before the user's action.
def nonpayable(-S: Data,-A: Type,m: C.Tx(S,A)) -> C.Tx(S,A):
  +e => s => b => k => guard(S,A,Cmp.is_eq(Word.cmp(256n,C.pay(e),Word.zero(256n))),Nil{},m)(e,s,b,k)

def step(-S: Data,-Call: Data,method: Call -> C.Tx(S,F.Bytes),call: Call) -> C.Tx(S,F.Bytes):
  method(call)

def decoded(-S: Data,-Call: Data,call: Maybe<&2,Call>,method: Call -> C.Tx(S,F.Bytes)) -> C.Tx(S,F.Bytes):
  match call:
    case None{}: halt(S,F.Bytes,Nil{})
    case Some{x}: step(S,Call,method,x)

def entry(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,method: Call -> C.Tx(S,F.Bytes),data: F.Bytes) -> C.Tx(S,F.Bytes):
  decoded(S,Call,decode(data),method)
