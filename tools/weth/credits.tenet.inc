def credit_fields(+balances: M.Table,+limits: M.NestedTable,+b: N.U256,+e: C.Env) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.deposit{}),e,W.WrappedEther{balances,limits},b) == R.tree(W.WrappedEther,answer.deposit(e,W.WrappedEther{balances,limits},b)) : F.Run<W.WrappedEther>}:
  match e:
    case C.Env{a,p,t,n,self,id,True{}}: {==}
    case C.Env{a,p,t,n,self,id,False{}}: {==}
def credit_state(+s: W.WrappedEther,+b: N.U256,+e: C.Env) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.deposit{}),e,s,b) == R.tree(W.WrappedEther,answer.deposit(e,s,b)) : F.Run<W.WrappedEther>}:
  match s:
    case W.WrappedEther{balances,limits}: credit_fields(balances,limits,b,e)
def row_deposit() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.deposit{},answer.deposit):
  +e => +s => +b => credit_state(s,b,e)
def row_receive() -> R.row(W.WrappedEther,W.Call,W.method,W.Call.receive{},answer.receive):
  +e => +s => +b => credit_state(s,b,e)
def row_fallback(+d: F.Bytes) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.fallback{d},answer.fallback(d)):
  +e => +s => +b => credit_state(s,b,e)
def raw_deposit() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.deposit{},answer.deposit):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.deposit{},answer.deposit,row_deposit())
def raw_receive() -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.receive{},answer.receive):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.receive{},answer.receive,row_receive())
def raw_fallback(+d: F.Bytes) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.fallback{d},answer.fallback(d)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.fallback{d},answer.fallback(d),row_fallback(d))
