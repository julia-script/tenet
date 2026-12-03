import Base
import ./trace.bend as F
import ./chain.bend as C
import ./numbers.bend as N
import ./reply_bounds.bend as Replies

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

def yield_mode(-S: Data,ro: Bool,+s: S,+b: N.U256,request: F.Request,k: F.Reply -> S -> N.U256 -> F.Run<S>) -> F.Run<S>:
  match ro:
    case False{}: F.Yield{s,request,back => liquid => reply => resume(S,reply,back,liquid,k)}
    case True{}: F.Yield{s,request,back => liquid => reply => resume(S,reply,s,b,k)}

def affordable(-S: Data,too_costly: Bool,ro: Bool,+s: S,+b: N.U256,req: F.Request,k: F.Reply -> S -> N.U256 -> F.Run<S>) -> F.Run<S>:
  match too_costly:
    case True{}: k(F.Bad{Nil{}},s,b)
    case False{}: yield_mode(S,ro,s,b,req,k)

def try_call(-S: Data,+request: F.Request) -> C.Tx(S,F.Reply):
  +e => s => +b => k =>
    +v = F.Request.pay(request)
    guard(S,F.Reply,Bool.not(Bool.and(static(e),Bool.not(Cmp.is_eq(Word.cmp(256n,v,Word.zero(256n)))))),Nil{},
      env => st => funds => next => affordable(S,Cmp.is_lt(Word.cmp(256n,b,v)),static(env),st,funds,request,next))(e,s,b,k)

def try_ask(-S: Data,query: F.Query) -> C.Tx(S,F.Reply):
  e => +s => +b => k => F.Ask{s,query,back => liquid => reply => resume(S,reply,s,b,k)}

def try_send_stipend(-S: Data,to: F.Address,amount: N.U256) -> C.Tx(S,F.Reply):
  try_call(S,F.Stipend{to,amount,Nil{}})

def send_result(-S: Data,r: F.Reply) -> C.Tx(S,Unit):
  match r:
    case F.Good{bytes}: C.Tx.pure(S,Unit,Unit{})
    case F.Bad{error}: halt(S,Unit,error)

def send(-S: Data,to: F.Address,amount: N.U256) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Reply,Unit,try_call(S,F.Request{to,amount,Nil{}}),r => send_result(S,r))

def result(-S: Data,-A: Data,value: Maybe<&2,A>) -> C.Tx(S,A):
  match value:
    case Some{x}: C.Tx.pure(S,A,x)
    case None{}: halt(S,A,Nil{})
def typed(-S: Data,-A: Data,decode: F.Bytes -> Maybe<&2,A>,reply: F.Reply) -> C.Tx(S,A):
  match reply:
    case F.Bad{error}: halt(S,A,error)
    case F.Good{data}: result(S,A,decode(data))
def ask(-S: Data,-A: Data,q: F.Query,decode: F.Bytes -> Maybe<&2,A>) -> C.Tx(S,A):
  C.Tx.bind(S,F.Reply,A,try_ask(S,q),r => typed(S,A,decode,r))
def call(-S: Data,-A: Data,req: F.Request,decode: F.Bytes -> Maybe<&2,A>) -> C.Tx(S,A):
  C.Tx.bind(S,F.Reply,A,try_call(S,req),r => typed(S,A,decode,r))

def nonpayable(-S: Data,-A: Type,m: C.Tx(S,A)) -> C.Tx(S,A):
  +e => s => b => k => guard(S,A,Cmp.is_eq(Word.cmp(256n,C.pay(e),Word.zero(256n))),Nil{},m)(e,s,b,k)

type Method<-S: Data> is Type:
  Payable{action: C.Tx(S,F.Bytes)}
  Nonpayable{action: C.Tx(S,F.Bytes)}

def dispatch(-S: Data,selected: Method<S>) -> C.Tx(S,F.Bytes):
  match selected:
    case Payable{m}: m
    case Nonpayable{m}: nonpayable(S,F.Bytes,m)

def step(-S: Data,-Call: Data,method: Call -> Method<S>,call: Call) -> C.Tx(S,F.Bytes):
  dispatch(S,method(call))

def decoded(-S: Data,-Call: Data,incoming: Maybe<&2,Call>,method: Call -> Method<S>) -> C.Tx(S,F.Bytes):
  match incoming:
    case None{}: halt(S,F.Bytes,Nil{})
    case Some{x}: step(S,Call,method,x)

def entry(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,method: Call -> Method<S>,data: F.Bytes) -> C.Tx(S,F.Bytes):
  decoded(S,Call,decode(data),method)

def has_code(-S: Data,target: F.Address) -> C.Tx(S,Bool):
  e => s => b => k => F.InspectCode{target,bit => k(bit,s,b)}
