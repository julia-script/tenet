import Tenet.Frame as F
import Tenet.Chain as C
import Tenet.Numbers as N
import Tenet.Runtime as RT
import Tenet.Uniform as U
import Tenet.Access as A
import Tenet.Maps as M
import Tenet.TerminalReceipts as R
import Tenet.BoolABI as BABI

# The private allow action checks both addresses before attempting a write.
# Keep its continuation arbitrary so transferFrom can use the same rule.
def zero_address(a: F.Address) -> Bool:
  Cmp.is_eq(Word.cmp(160n,a,Word.zero(160n)))
def branch(ok: Bool,why: F.Bytes,rest: F.Run<T.Token>) -> F.Run<T.Token>:
  match ok:
    case True{}: rest
    case False{}: F.Stop{why}
def next_after(+ok: Bool,+why: F.Bytes,-x: F.Run<T.Token>,-y: F.Run<T.Token>,p: {x == y : F.Run<T.Token>}) ->
    {branch(ok,why,x) == branch(ok,why,y) : F.Run<T.Token>}:
  Equal.cong(F.Run<T.Token>,F.Run<T.Token>,branch(ok,why),x,y,p)
def need(ok: Bool,why: F.Bytes,k: Unit -> C.Tx(T.Token,F.Bytes)) -> C.Tx(T.Token,F.Bytes):
  C.Tx.bind(T.Token,Unit,F.Bytes,A.require_from(T.Token,+frame => +s => ok,+frame => +s => why),k)
def guarded(+ok: Bool,+reason: F.Bytes,-e: C.Env,-s: T.Token,-b: N.U256,-next: Unit -> C.Tx(T.Token,F.Bytes),-k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) ->
    {need(ok,reason,next)(e,s,b,k) == branch(ok,reason,next(Unit{})(e,s,b,k)) : F.Run<T.Token>}:
  match ok:
    case True{}: {==}
    case False{}: {==}
def who_error(who: F.Address) -> F.Bytes: T.error.ERC20InvalidApprover(who)
def spender_error(spender: F.Address) -> F.Bytes: T.error.ERC20InvalidSpender(spender)
def allow_second(+who: F.Address,+spender: F.Address,+qty: N.U256,u: Unit) -> C.Tx(T.Token,F.Bytes):
  need(Bool.not(zero_address(spender)),spender_error(spender),v => T.continuation.allow.s2(who,spender,qty,u,v))
def allow_body(+who: F.Address,+spender: F.Address,+qty: N.U256) -> C.Tx(T.Token,F.Bytes):
  need(Bool.not(zero_address(who)),who_error(who),allow_second(who,spender,qty))
def starts_allow(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,-k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) ->
    {T.private.allow(who,spender,qty)(e,s,b,k) == allow_body(who,spender,qty)(e,s,b,k) : F.Run<T.Token>}:
  {==}
def credit(+who: F.Address,spender: F.Address,qty: N.U256,+s: T.Token) -> T.Token:
  T.Token.write.allowances(M.nested_put(T.Token.read.allowances(s),who,spender,qty),s)
def write_branch(ro: Bool,k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>,s: T.Token,b: N.U256) -> F.Run<T.Token>:
  match ro:
    case True{}: F.Stop{Nil{}}
    case False{}: k(Nil{},s,b)
def assigned(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,-k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) ->
    {T.continuation.allow.s2(who,spender,qty,Unit{},Unit{})(e,s,b,k) == write_branch(U.static(e),k,credit(who,spender,qty,s),b) : F.Run<T.Token>}:
  match e:
    case C.Env{a,p,t,n,self,id,False{}}: {==}
    case C.Env{a,p,t,n,self,id,True{}}: {==}

def after_spender(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) -> F.Run<T.Token>:
  branch(Bool.not(zero_address(spender)),spender_error(spender),write_branch(U.static(e),k,credit(who,spender,qty,s),b))
def after_caller(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) -> F.Run<T.Token>:
  branch(Bool.not(zero_address(who)),who_error(who),after_spender(who,spender,qty,e,s,b,k))
def checked_spender(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,-k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) ->
    {allow_second(who,spender,qty,Unit{})(e,s,b,k) == after_spender(who,spender,qty,e,s,b,k) : F.Run<T.Token>}:
  -ok = Bool.not(zero_address(spender))
  -why = spender_error(spender)
  -paid = T.continuation.allow.s2(who,spender,qty,Unit{},Unit{})(e,s,b,k)
  Equal.trans(F.Run<T.Token>,allow_second(who,spender,qty,Unit{})(e,s,b,k),branch(ok,why,paid),after_spender(who,spender,qty,e,s,b,k),
    guarded(Bool.not(zero_address(spender)),spender_error(spender),e,s,b,T.continuation.allow.s2(who,spender,qty,Unit{}),k),
    next_after(Bool.not(zero_address(spender)),spender_error(spender),paid,write_branch(U.static(e),k,credit(who,spender,qty,s),b),assigned(who,spender,qty,e,s,b,k)))
def checked_allow(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256,-k: F.Bytes -> T.Token -> N.U256 -> F.Run<T.Token>) ->
    {T.private.allow(who,spender,qty)(e,s,b,k) == after_caller(who,spender,qty,e,s,b,k) : F.Run<T.Token>}:
  +ok = Bool.not(zero_address(who))
  +why = who_error(who)
  -next = allow_second(who,spender,qty)
  -rest = allow_second(who,spender,qty,Unit{})(e,s,b,k)
  -expanded = allow_body(who,spender,qty)(e,s,b,k)
  -original = T.private.allow(who,spender,qty)(e,s,b,k)
  -output = after_caller(who,spender,qty,e,s,b,k)
  Equal.trans(F.Run<T.Token>,original,expanded,output,starts_allow(who,spender,qty,e,s,b,k),
    Equal.trans(F.Run<T.Token>,expanded,branch(ok,why,rest),output,guarded(ok,why,e,s,b,next,k),
      next_after(ok,why,rest,after_spender(who,spender,qty,e,s,b,k),checked_spender(who,spender,qty,e,s,b,k))))

# The public entry reads the sender, invokes allow, and resumes at the
# source-generated event and return continuation. Each equation follows one
# bind, keeping conversion of the ABI and error encoders within kernel fuel.
def finish(+spender: F.Address,+qty: N.U256,+who: F.Address,+e: C.Env,ignored: F.Bytes,s: T.Token,b: N.U256) -> F.Run<T.Token>:
  U.run(T.Token,T.continuation.approve.s2(spender,qty,who,ignored),e,s,b)
def sender() -> C.Tx(T.Token,F.Address):
  A.inspect(T.Token,F.Address,+frame => +s => U.caller(A.environment(frame)))
def caller_then(k: F.Address -> C.Tx(T.Token,F.Bytes)) -> C.Tx(T.Token,F.Bytes):
  C.Tx.bind(T.Token,F.Address,F.Bytes,sender(),k)
def continued(+spender: F.Address,+qty: N.U256) -> C.Tx(T.Token,F.Bytes):
  caller_then(T.continuation.approve.s1(spender,qty))
def source_method(+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,R.body(T.Token,T.method(T.Call.approve{spender,qty})),e,s,b) == U.run(T.Token,continued(spender,qty),e,s,b) : F.Run<T.Token>}:
  {==}
def read_sender(+e: C.Env,+s: T.Token,+b: N.U256,-next: F.Address -> C.Tx(T.Token,F.Bytes)) ->
    {U.run(T.Token,caller_then(next),e,s,b) == U.run(T.Token,next(U.caller(e)),e,s,b) : F.Run<T.Token>}:
  {==}
def invoke(m: C.Tx(T.Token,F.Bytes),k: F.Bytes -> C.Tx(T.Token,F.Bytes)) -> C.Tx(T.Token,F.Bytes):
  C.Tx.bind(T.Token,F.Bytes,F.Bytes,
    C.Tx.bind(T.Token,C.Tx(T.Token,F.Bytes),F.Bytes,A.inspect(T.Token,C.Tx(T.Token,F.Bytes),+frame => +s => m),action => action),k)
def continuing(+spender: F.Address,+qty: N.U256,+who: F.Address) -> C.Tx(T.Token,F.Bytes):
  invoke(T.private.allow(who,spender,qty),T.continuation.approve.s2(spender,qty,who))
def source_callee(+spender: F.Address,+qty: N.U256,+who: F.Address,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,T.continuation.approve.s1(spender,qty,who),e,s,b) == U.run(T.Token,continuing(spender,qty,who),e,s,b) : F.Run<T.Token>}:
  {==}
def resume_pure(k: F.Bytes -> C.Tx(T.Token,F.Bytes),+e: C.Env,v: F.Bytes,s: T.Token,b: N.U256) -> F.Run<T.Token>:
  U.run(T.Token,k(v),e,s,b)
def call_pure(-m: C.Tx(T.Token,F.Bytes),-k: F.Bytes -> C.Tx(T.Token,F.Bytes),+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,invoke(m,k),e,s,b) == m(e,s,b,resume_pure(k,e)) : F.Run<T.Token>}:
  {==}
def open_method(+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,R.body(T.Token,T.method(T.Call.approve{spender,qty})),e,s,b) ==
     T.private.allow(U.caller(e),spender,qty)(e,s,b,finish(spender,qty,U.caller(e),e)) : F.Run<T.Token>}:
  +who = U.caller(e)
  -current = U.run(T.Token,R.body(T.Token,T.method(T.Call.approve{spender,qty})),e,s,b)
  -outer = U.run(T.Token,continued(spender,qty),e,s,b)
  -callee = U.run(T.Token,T.continuation.approve.s1(spender,qty,who),e,s,b)
  -invoked = U.run(T.Token,continuing(spender,qty,who),e,s,b)
  -done = T.private.allow(who,spender,qty)(e,s,b,finish(spender,qty,who,e))
  Equal.trans(F.Run<T.Token>,current,outer,done,source_method(spender,qty,e,s,b),
    Equal.trans(F.Run<T.Token>,outer,callee,done,read_sender(e,s,b,T.continuation.approve.s1(spender,qty)),
      Equal.trans(F.Run<T.Token>,callee,invoked,done,source_callee(spender,qty,who,e,s,b),
        call_pure(T.private.allow(who,spender,qty),T.continuation.approve.s2(spender,qty,who),e,s,b))))
def return_true() -> F.Bytes: RT.bytes(BABI.word(True{}),Nil{})
def receipt(+who: F.Address,+spender: F.Address,+qty: N.U256,s: T.Token) -> R.Receipt<T.Token>:
  R.Emitted{T.event.Approval(who,spender,qty),R.Returned{s,return_true()}}
def final_state(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {write_branch(U.static(e),finish(spender,qty,who,e),credit(who,spender,qty,s),b) ==
     R.tree(T.Token,R.reject(T.Token,U.static(e),Nil{},receipt(who,spender,qty,credit(who,spender,qty,s)))) : F.Run<T.Token>}:
  match e:
    case C.Env{a,p,t,n,self,id,True{}}: {==}
    case C.Env{a,p,t,n,self,id,False{}}: {==}
# Relate each failed require to its ordered Reverted receipt.
def reject_guard(+bad: Bool,+why: F.Bytes,-x: F.Run<T.Token>,-r: R.Receipt<T.Token>,p: {x == R.tree(T.Token,r) : F.Run<T.Token>}) ->
    {branch(Bool.not(bad),why,x) == R.tree(T.Token,R.reject(T.Token,bad,why,r)) : F.Run<T.Token>}:
  match bad:
    case True{}: {==}
    case False{}: p
def write_receipt(+who: F.Address,+spender: F.Address,+qty: N.U256,e: C.Env,+s: T.Token) -> R.Receipt<T.Token>:
  R.reject(T.Token,U.static(e),Nil{},receipt(who,spender,qty,credit(who,spender,qty,s)))
def spender_receipt(+who: F.Address,+spender: F.Address,+qty: N.U256,e: C.Env,+s: T.Token) -> R.Receipt<T.Token>:
  R.reject(T.Token,zero_address(spender),spender_error(spender),write_receipt(who,spender,qty,e,s))
def allowed_receipt(+who: F.Address,+spender: F.Address,+qty: N.U256,e: C.Env,+s: T.Token) -> R.Receipt<T.Token>:
  R.reject(T.Token,zero_address(who),who_error(who),spender_receipt(who,spender,qty,e,s))
def spender_done(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {after_spender(who,spender,qty,e,s,b,finish(spender,qty,who,e)) == R.tree(T.Token,spender_receipt(who,spender,qty,e,s)) : F.Run<T.Token>}:
  reject_guard(zero_address(spender),spender_error(spender),write_branch(U.static(e),finish(spender,qty,who,e),credit(who,spender,qty,s),b),
    write_receipt(who,spender,qty,e,s),final_state(who,spender,qty,e,s,b))
def caller_done(+who: F.Address,+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {after_caller(who,spender,qty,e,s,b,finish(spender,qty,who,e)) == R.tree(T.Token,allowed_receipt(who,spender,qty,e,s)) : F.Run<T.Token>}:
  reject_guard(zero_address(who),who_error(who),after_spender(who,spender,qty,e,s,b,finish(spender,qty,who,e)),
    spender_receipt(who,spender,qty,e,s),spender_done(who,spender,qty,e,s,b))
def computation(+spender: F.Address,+qty: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,R.body(T.Token,T.method(T.Call.approve{spender,qty})),e,s,b) == R.tree(T.Token,allowed_receipt(U.caller(e),spender,qty,e,s)) : F.Run<T.Token>}:
  +who = U.caller(e)
  -start = U.run(T.Token,R.body(T.Token,T.method(T.Call.approve{spender,qty})),e,s,b)
  -invoke = T.private.allow(who,spender,qty)(e,s,b,finish(spender,qty,who,e))
  -computed = after_caller(who,spender,qty,e,s,b,finish(spender,qty,who,e))
  -result = R.tree(T.Token,allowed_receipt(who,spender,qty,e,s))
  Equal.trans(F.Run<T.Token>,start,invoke,result,open_method(spender,qty,e,s,b),
    Equal.trans(F.Run<T.Token>,invoke,computed,result,checked_allow(who,spender,qty,e,s,b,finish(spender,qty,who,e)),
      caller_done(who,spender,qty,e,s,b)))
# Match the original law's answer, including every untouched state field.
def model_fields(+spender: F.Address,+n: N.U256,+e: C.Env,+owner: F.Address,+supply: N.U256,+balances: M.Table,+limits: M.NestedTable,+b: N.U256) ->
    {answer.approve(spender,n,e,T.Token{owner,supply,balances,limits},b) ==
     R.reject_if(T.Token,Bool.not(RT.zero(C.pay(e))),allowed_receipt(U.caller(e),spender,n,e,T.Token{owner,supply,balances,limits})) : R.Receipt<T.Token>}:
  {==}
def model(+spender: F.Address,+n: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {answer.approve(spender,n,e,s,b) ==
     R.reject_if(T.Token,Bool.not(RT.zero(C.pay(e))),allowed_receipt(U.caller(e),spender,n,e,s)) : R.Receipt<T.Token>}:
  match s:
    case T.Token{owner,supply,balances,limits}: model_fields(spender,n,e,owner,supply,balances,limits,b)
def action_spec(+spender: F.Address,+n: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,U.step(T.Token,T.Call,T.method,T.Call.approve{spender,n}),e,s,b) == U.run(T.Token,U.guard(T.Token,F.Bytes,RT.zero(C.pay(e)),Nil{},R.body(T.Token,T.method(T.Call.approve{spender,n}))),e,s,b) : F.Run<T.Token>}:
  {==}
def approval_row(+spender: F.Address,+n: N.U256,+e: C.Env,+s: T.Token,+b: N.U256) ->
    {U.run(T.Token,U.step(T.Token,T.Call,T.method,T.Call.approve{spender,n}),e,s,b) == R.tree(T.Token,answer.approve(spender,n,e,s,b)) : F.Run<T.Token>}:
  +ok = RT.zero(C.pay(e))
  +before = allowed_receipt(U.caller(e),spender,n,e,s)
  %Equal.sym(F.Run<T.Token>,U.run(T.Token,U.step(T.Token,T.Call,T.method,T.Call.approve{spender,n}),e,s,b),U.run(T.Token,U.guard(T.Token,F.Bytes,ok,Nil{},R.body(T.Token,T.method(T.Call.approve{spender,n}))),e,s,b),action_spec(spender,n,e,s,b)) : {_ == R.tree(T.Token,answer.approve(spender,n,e,s,b)) : F.Run<T.Token>}
  %Equal.sym(R.Receipt<T.Token>,answer.approve(spender,n,e,s,b),R.reject_if(T.Token,Bool.not(ok),before),model(spender,n,e,s,b)) : {U.run(T.Token,U.guard(T.Token,F.Bytes,ok,Nil{},R.body(T.Token,T.method(T.Call.approve{spender,n}))),e,s,b) == R.tree(T.Token,_) : F.Run<T.Token>}
  R.nonpayable(T.Token,ok,R.body(T.Token,T.method(T.Call.approve{spender,n})),e,s,b,before,computation(spender,n,e,s,b))
def row_approve(+spender: F.Address,+n: N.U256) -> R.row(T.Token,T.Call,T.method,T.Call.approve{spender,n},answer.approve(spender,n)):
  +e => +s => +b => approval_row(spender,n,e,s,b)
def raw_approve(+spender: F.Address,+n: N.U256) -> R.Bound(T.Token,T.Call,T.decode,T.method,T.Call.approve{spender,n},answer.approve(spender,n)):
  R.establish(T.Token,T.Call,T.decode,T.method,T.Call.approve{spender,n},answer.approve(spender,n),row_approve(spender,n))
