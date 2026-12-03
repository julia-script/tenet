def unpaid(e: C.Env) -> C.Env:
  match e:
    case C.Env{a,p,t,n,self,id,ro}: C.Env{a,Word.zero(256n),t,n,self,id,ro}
def approval_fields(+guy: F.Address,+wad: N.U256,+balances: M.Table,+limits: M.NestedTable,+b: N.U256,+e: C.Env) ->
    {U.run(W.WrappedEther,R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad})),e,W.WrappedEther{balances,limits},b) == R.tree(W.WrappedEther,answer.approve(guy,wad,unpaid(e),W.WrappedEther{balances,limits},b)) : F.Run<W.WrappedEther>}:
  match e:
    case C.Env{a,p,t,n,self,id,True{}}: {==}
    case C.Env{a,p,t,n,self,id,False{}}: {==}
def approval_state(+guy: F.Address,+wad: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env) ->
    {U.run(W.WrappedEther,R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad})),e,s,b) == R.tree(W.WrappedEther,answer.approve(guy,wad,unpaid(e),s,b)) : F.Run<W.WrappedEther>}:
  match s:
    case W.WrappedEther{balances,limits}: approval_fields(guy,wad,balances,limits,b,e)
def action_spec(+guy: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.approve{guy,wad}),e,s,b) == U.run(W.WrappedEther,U.guard(W.WrappedEther,F.Bytes,RT.zero(C.pay(e)),Nil{},R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad}))),e,s,b) : F.Run<W.WrappedEther>}:
  {==}
def approval_spec(+guy: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {answer.approve(guy,wad,e,s,b) == R.reject_if(W.WrappedEther,Bool.not(RT.zero(C.pay(e))),answer.approve(guy,wad,unpaid(e),s,b)) : R.Receipt<W.WrappedEther>}:
  match e:
    case C.Env{a,p,t,n,self,id,False{}}: {==}
    case C.Env{a,p,t,n,self,id,True{}}: {==}
def approval_row(+guy: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.approve{guy,wad}),e,s,b) == R.tree(W.WrappedEther,answer.approve(guy,wad,e,s,b)) : F.Run<W.WrappedEther>}:
  +ok = RT.zero(C.pay(e))
  +before = answer.approve(guy,wad,unpaid(e),s,b)
  %Equal.sym(F.Run<W.WrappedEther>,U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.approve{guy,wad}),e,s,b),U.run(W.WrappedEther,U.guard(W.WrappedEther,F.Bytes,ok,Nil{},R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad}))),e,s,b),action_spec(guy,wad,e,s,b)) : {_ == R.tree(W.WrappedEther,answer.approve(guy,wad,e,s,b)) : F.Run<W.WrappedEther>}
  %Equal.sym(R.Receipt<W.WrappedEther>,answer.approve(guy,wad,e,s,b),R.reject_if(W.WrappedEther,Bool.not(ok),before),approval_spec(guy,wad,e,s,b)) : {U.run(W.WrappedEther,U.guard(W.WrappedEther,F.Bytes,ok,Nil{},R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad}))),e,s,b) == R.tree(W.WrappedEther,_) : F.Run<W.WrappedEther>}
  R.nonpayable(W.WrappedEther,ok,R.body(W.WrappedEther,W.method(W.Call.approve{guy,wad})),e,s,b,before,approval_state(guy,wad,s,b,e))
def row_approve(+guy: F.Address,+wad: N.U256) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.approve{guy,wad},answer.approve(guy,wad)):
  +e => +s => +b => approval_row(guy,wad,e,s,b)
def raw_approve(+guy: F.Address,+wad: N.U256) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.approve{guy,wad},answer.approve(guy,wad)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.approve{guy,wad},answer.approve(guy,wad),row_approve(guy,wad))
