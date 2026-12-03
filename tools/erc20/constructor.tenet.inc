# OZ installs the deployer's address as owner and starts with zero supply,
# balances and allowances, including when the address already has Ether.
def init_row(+e: C.Env,+b: N.U256) ->
    {U.run(T.Token,U.step(T.Token,T.InitArgs,T.init_method,T.InitArgs.Build{}),R.creation(e),T.empty_state(),b) ==
     R.tree(T.Token,answer.init(R.creation(e),T.empty_state(),b)) : F.Run<T.Token>}:
  match e:
    case C.Env{a,p,t,n,self,id,ro}:
      R.nonpayable(T.Token,RT.zero(p),R.body(T.Token,T.init_method(T.InitArgs.Build{})),C.Env{a,p,t,n,self,id,False{}},
        T.empty_state(),b,R.Returned{T.Token.write.admin(a,T.empty_state()),Nil{}},{==})
def row_init() -> R.CreateRow(T.Token,T.InitArgs,T.empty_state(),T.init_method,T.InitArgs.Build{},answer.init):
  +e => +b => init_row(e,b)
def raw_init() -> R.Created(T.Token,T.InitArgs,T.empty_state(),T.init,T.init_decode,T.InitArgs.Build{},answer.init):
  R.created_from(T.Token,T.InitArgs,T.empty_state(),T.init_decode,T.init_method,T.InitArgs.Build{},answer.init,row_init())
def all_creation_bytes(+pre: N.U256,+e: C.Env,+d: F.Bytes,fits: N.U256.Fits(pre,C.pay(e))) ->
    {T.observed_init(T.empty_state(),N.U256.add_wrap(pre,C.pay(e)),R.creation(e),d) ==
     R.tree(T.Token,answer.init(R.creation(e),T.empty_state(),N.U256.add_wrap(pre,C.pay(e)))) : F.Run<T.Token>}:
  rule = raw_init()
  rule(pre,e,d,fits,{==})
