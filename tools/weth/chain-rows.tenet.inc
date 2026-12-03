def selected_receipt(+selected: W.Call,predict: C.Env -> W.WrappedEther -> N.U256 -> R.Receipt<W.WrappedEther>,
    +s: W.WrappedEther,+bal: N.U256,+e: C.Env,+data: F.Bytes,choice: {Some{selected} == W.decode(data) : Maybe<&2,W.Call>},
    covered: R.Bound(W.WrappedEther,W.Call,W.decode,W.method,selected,predict),preserved: KP.Needs(bal,predict(e,s,bal))) ->
    KP.Keeps(bal,W.observed_entry(s,bal,e,data)):
  KP.finished(bal,W.observed_entry(s,bal,e,data),predict(e,s,bal),
    covered(e,s,bal,data,Equal.sym(Maybe<&2,W.Call>,Some{selected},W.decode(data),choice)),preserved)
def credit_solvent(+s: W.WrappedEther,+pre: N.U256,+e: C.Env,+fit: N.U256.Fits(pre,C.pay(e)),inv: V.solvent(s,pre)) ->
    KP.Needs(N.U256.add_wrap(pre,C.pay(e)),answer.deposit(e,s,N.U256.add_wrap(pre,C.pay(e)))):
  match e:
    case C.Env{a,p,t,n,self,id,True{}}: Unit{}
    case C.Env{a,p,t,n,self,id,False{}}: LB.deposit(W.WrappedEther.read.balances(s),a,pre,p,fit,inv)
def approval_unpaid(ro: Bool,+a: F.Address,+guy: F.Address,+wad: N.U256,+s: W.WrappedEther,+bal: N.U256,
    t: N.U256,n: N.U256,self: F.Address,id: N.U256,inv: V.solvent(s,bal)) ->
    KP.Needs(bal,answer.approve(guy,wad,C.Env{a,V.zero(),t,n,self,id,ro},s,bal)):
  match ro:
    case True{}: Unit{}
    case False{}: inv
def approval_solvent(+guy: F.Address,+wad: N.U256,+s: W.WrappedEther,+bal: N.U256,+e: C.Env,inv: V.solvent(s,bal)) ->
    KP.Needs(bal,answer.approve(guy,wad,e,s,bal)):
  match e:
    case C.Env{+a,+p,+t,+n,+self,+id,+ro}:
      KP.when(Bool.not(RT.zero(p)),bal,answer.approve(guy,wad,C.Env{a,V.zero(),t,n,self,id,ro},s,bal),approval_unpaid(ro,a,guy,wad,s,bal,t,n,self,id,inv))
def parse_none(+s: W.WrappedEther,+bal: N.U256,+e: C.Env,+data: F.Bytes,empty: {None{} == W.decode(data) : Maybe<&2,W.Call>}) ->
    KP.Keeps(bal,W.observed_entry(s,bal,e,data)):
  %empty : KP.Keeps(bal,V.chosen(_,s,bal,e))
  Unit{}
def step_case(+chosen: Maybe<&2,W.Call>,+s: W.WrappedEther,+pre: N.U256,+e: C.Env,+data: F.Bytes,
    +fit: N.U256.Fits(pre,C.pay(e)),+inv: V.solvent(s,pre),+entered: V.solvent(s,N.U256.add_wrap(pre,C.pay(e))),eq: {chosen == W.decode(data) : Maybe<&2,W.Call>}) ->
    KP.Keeps(N.U256.add_wrap(pre,C.pay(e)),W.observed_entry(s,N.U256.add_wrap(pre,C.pay(e)),e,data)):
  match chosen:
    case None{}: parse_none(s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq)
    case Some{W.Call.name{}}: selected_receipt(W.Call.name{},answer.name,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_name(),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.name(zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.symbol{}}: selected_receipt(W.Call.symbol{},answer.symbol,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_symbol(),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.symbol(zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.decimals{}}: selected_receipt(W.Call.decimals{},answer.decimals,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_decimals(),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.decimals(zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.totalSupply{}}: selected_receipt(W.Call.totalSupply{},answer.totalSupply,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_totalSupply(),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.totalSupply(zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.balanceOf{+src}}: selected_receipt(W.Call.balanceOf{src},answer.balanceOf(src),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_balanceOf(src),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.balanceOf(src,zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.allowance{+src,+guy}}: selected_receipt(W.Call.allowance{src,guy},answer.allowance(src,guy),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_allowance(src,guy),KP.when(Bool.not(RT.zero(C.pay(e))),N.U256.add_wrap(pre,C.pay(e)),answer.allowance(src,guy,zero_env(),s,N.U256.add_wrap(pre,C.pay(e))),entered))
    case Some{W.Call.receive{}}: selected_receipt(W.Call.receive{},answer.receive,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_receive(),credit_solvent(s,pre,e,fit,inv))
    case Some{W.Call.deposit{}}: selected_receipt(W.Call.deposit{},answer.deposit,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_deposit(),credit_solvent(s,pre,e,fit,inv))
    case Some{W.Call.fallback{+original}}: selected_receipt(W.Call.fallback{original},answer.fallback(original),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_fallback(original),credit_solvent(s,pre,e,fit,inv))
    case Some{W.Call.approve{+guy,+wad}}: selected_receipt(W.Call.approve{guy,wad},answer.approve(guy,wad),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_approve(guy,wad),approval_solvent(guy,wad,s,N.U256.add_wrap(pre,C.pay(e)),e,entered))
    case Some{W.Call.transfer{+dst,+wad}}: selected_receipt(W.Call.transfer{dst,wad},answer.transfer(dst,wad),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_transfer(dst,wad),KP.transfer(T.movement(T.Direct{dst,wad},U.caller(e)),s,e,N.U256.add_wrap(pre,C.pay(e)),entered))
    case Some{W.Call.transferFrom{+owner,+dst,+wad}}: selected_receipt(W.Call.transferFrom{owner,dst,wad},answer.transferFrom(owner,dst,wad),s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,raw_transferFrom(owner,dst,wad),KP.transfer(T.movement(T.Delegated{owner,dst,wad},U.caller(e)),s,e,N.U256.add_wrap(pre,C.pay(e)),entered))
    case Some{W.Call.withdraw{+wad}}: KP.withdrawal(wad,s,N.U256.add_wrap(pre,C.pay(e)),e,data,eq,entered)
def step() -> C.StepRule(W.WrappedEther,Unit,V.solvent,H.mark,W.observed_entry):
  +s => +pre => +e => +data => +fit => +inv => step_case(W.decode(data),s,pre,e,data,fit,inv,G.credited_funds(s,pre,C.pay(e),fit,inv),{==})
def init_holds() -> C.InitRule(W.WrappedEther,Unit,V.solvent,H.mark,Unit{},W.empty_state(),W.init):
  KP.initialized()
def gift_holds() -> C.GiftRule(W.WrappedEther,V.solvent):
  +s => +b => +value => fit => h => G.credited_funds(s,b,value,fit,h)
