def direct_answer(+dst: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {P.predicted(T.movement(T.Direct{dst,wad},U.caller(e)),s,e) == answer.transfer(dst,wad,e,s,b) : R.Receipt<W.WrappedEther>}:
  {==}
def delegated_answer(+owner: F.Address,+dst: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {P.predicted(T.movement(T.Delegated{owner,dst,wad},U.caller(e)),s,e) == answer.transferFrom(owner,dst,wad,e,s,b) : R.Receipt<W.WrappedEther>}:
  {==}
def direct(+dst: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.transfer{dst,wad}),e,s,b) == R.tree(W.WrappedEther,answer.transfer(dst,wad,e,s,b)) : F.Run<W.WrappedEther>}:
  %direct_answer(dst,wad,e,s,b) : {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.transfer{dst,wad}),e,s,b) == R.tree(W.WrappedEther,_) : F.Run<W.WrappedEther>}
  P.transfer(T.Direct{dst,wad},e,s,b)
def delegated(+owner: F.Address,+dst: F.Address,+wad: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.transferFrom{owner,dst,wad}),e,s,b) == R.tree(W.WrappedEther,answer.transferFrom(owner,dst,wad,e,s,b)) : F.Run<W.WrappedEther>}:
  %delegated_answer(owner,dst,wad,e,s,b) : {U.run(W.WrappedEther,U.step(W.WrappedEther,W.Call,W.method,W.Call.transferFrom{owner,dst,wad}),e,s,b) == R.tree(W.WrappedEther,_) : F.Run<W.WrappedEther>}
  P.transfer(T.Delegated{owner,dst,wad},e,s,b)
def row_transfer(+dst: F.Address,+wad: N.U256) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.transfer{dst,wad},answer.transfer(dst,wad)):
  +e => +s => +b => direct(dst,wad,e,s,b)
def row_transferFrom(+owner: F.Address,+dst: F.Address,+wad: N.U256) -> R.row(W.WrappedEther,W.Call,W.method,W.Call.transferFrom{owner,dst,wad},answer.transferFrom(owner,dst,wad)):
  +e => +s => +b => delegated(owner,dst,wad,e,s,b)
def raw_transfer(+dst: F.Address,+wad: N.U256) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.transfer{dst,wad},answer.transfer(dst,wad)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.transfer{dst,wad},answer.transfer(dst,wad),row_transfer(dst,wad))
def raw_transferFrom(+owner: F.Address,+dst: F.Address,+wad: N.U256) -> R.Bound(W.WrappedEther,W.Call,W.decode,W.method,W.Call.transferFrom{owner,dst,wad},answer.transferFrom(owner,dst,wad)):
  R.establish(W.WrappedEther,W.Call,W.decode,W.method,W.Call.transferFrom{owner,dst,wad},answer.transferFrom(owner,dst,wad),row_transferFrom(owner,dst,wad))
