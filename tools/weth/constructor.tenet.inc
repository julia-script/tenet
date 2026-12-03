def row_init() -> R.CreateRow(W.WrappedEther,W.InitArgs,W.empty_state(),W.init_method,W.InitArgs.Build{},answer.init):
  +e => +b => R.nonpayable(W.WrappedEther,RT.zero(C.pay(R.creation(e))),
    R.body(W.WrappedEther,W.init_method(W.InitArgs.Build{})),R.creation(e),W.empty_state(),b,R.Returned{W.empty_state(),Nil{}},{==})
def raw_init() -> R.Created(W.WrappedEther,W.InitArgs,W.empty_state(),W.init,W.init_decode,W.InitArgs.Build{},answer.init):
  R.created_from(W.WrappedEther,W.InitArgs,W.empty_state(),W.init_decode,W.init_method,W.InitArgs.Build{},answer.init,row_init())

# The original ABI accepts every creation suffix at arity zero.
def every_creation(+pre: N.U256,+e: C.Env,+data: F.Bytes,fit: N.U256.Fits(pre,C.pay(e))) ->
    {W.observed_init(W.empty_state(),N.U256.add_wrap(pre,C.pay(e)),R.creation(e),data) == R.tree(W.WrappedEther,answer.init(R.creation(e),W.empty_state(),N.U256.add_wrap(pre,C.pay(e)))) : F.Run<W.WrappedEther>}:
  claim = raw_init()
  claim(pre,e,data,fit,{==})
