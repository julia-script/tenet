# A single predicate dispatches every stretch through the actual input
# decoder, including nested entries reached while a withdrawal is suspended.
def frozen(c: Z.Span<W.WrappedEther>,end: Z.End<W.WrappedEther>) -> Type:
  PR.predicate(W.WrappedEther,W.Call,W.decode,L.receipts.policies,c,end)
def starts(+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes) -> Type:
  Z.Local(W.WrappedEther,Unit,V.solvent,H.mark,frozen,W.observed_entry(s,b,e,data),Z.open(W.WrappedEther,e,data,s,b),b)
def chosen_facts(+choice: Maybe<&2,W.Call>,+e: C.Env,+data: F.Bytes,+s: W.WrappedEther,+b: N.U256,+start: W.WrappedEther,+funds: N.U256,
    +h: Z.History<W.WrappedEther>,+logs: List<&2,F.Log>,+end: Z.End<W.WrappedEther>,selected: {choice == W.decode(data) : Maybe<&2,W.Call>},
    proof: PR.endpoint(W.WrappedEther,PR.select(W.WrappedEther,W.Call,L.receipts.policies,choice),e,s,b,start,funds,h,end,logs)) ->
    frozen(Z.Span{e,data,s,b,start,funds,h,logs},end):
  %selected : PR.endpoint(W.WrappedEther,PR.select(W.WrappedEther,W.Call,L.receipts.policies,_),e,s,b,start,funds,h,end,logs)
  proof
def terminal_span(+choice: Maybe<&2,W.Call>,+r: R.Receipt<W.WrappedEther>,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,
    selected: {choice == W.decode(data) : Maybe<&2,W.Call>},actual: {W.observed_entry(s,b,e,data) == R.tree(W.WrappedEther,r) : F.Run<W.WrappedEther>},
    proof: PR.endpoint(W.WrappedEther,PR.select(W.WrappedEther,W.Call,L.receipts.policies,choice),e,s,b,s,b,Z.First{},R.end(W.WrappedEther,r),R.events(W.WrappedEther,r,Nil{}))) ->
    starts(s,b,e,data):
  PR.observed(W.WrappedEther,Unit,V.solvent,H.mark,frozen,r,W.observed_entry(s,b,e,data),e,data,s,b,s,b,Z.First{},actual,
    chosen_facts(choice,e,data,s,b,s,b,Z.First{},R.events(W.WrappedEther,r,Nil{}),R.end(W.WrappedEther,r),selected,proof))
def chosen_terminal(+call: W.Call,predict: C.Env -> W.WrappedEther -> N.U256 -> R.Receipt<W.WrappedEther>,
    +s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,+selected: {Some{call} == W.decode(data) : Maybe<&2,W.Call>},
    covered: R.Bound(W.WrappedEther,W.Call,W.decode,W.method,call,predict),
    proof: PR.endpoint(W.WrappedEther,PR.select(W.WrappedEther,W.Call,L.receipts.policies,Some{call}),e,s,b,s,b,Z.First{},R.end(W.WrappedEther,predict(e,s,b)),R.events(W.WrappedEther,predict(e,s,b),Nil{}))) ->
    starts(s,b,e,data):
  terminal_span(Some{call},predict(e,s,b),s,b,e,data,selected,covered(e,s,b,data,Equal.sym(Maybe<&2,W.Call>,Some{call},W.decode(data),selected)),proof)
def unknown(+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,witness: {None{} == W.decode(data) : Maybe<&2,W.Call>}) ->
    {W.observed_entry(s,b,e,data) == F.Stop{Nil{}} : F.Run<W.WrappedEther>}:
  %witness : {V.chosen(_,s,b,e) == F.Stop{Nil{}} : F.Run<W.WrappedEther>}
  {==}
def agree_seen(+end: Z.End<W.WrappedEther>,+logs: List<&2,F.Log>,+wanted: PR.Observation<W.WrappedEther>,
    eq: {PR.Seen{end,logs} == wanted : PR.Observation<W.WrappedEther>}) -> PR.agrees(W.WrappedEther,end,logs,wanted):
  %eq : PR.agrees(W.WrappedEther,end,logs,_)
  ({==},{==})
def at_open(+s: W.WrappedEther,+b: N.U256,+e: C.Env,+raw: F.Bytes,t: F.Run<W.WrappedEther>) -> Type:
  Z.Local(W.WrappedEther,Unit,V.solvent,H.mark,frozen,t,Z.open(W.WrappedEther,e,raw,s,b),b)
def Covered(ok: Bool,+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+d: F.Bytes) -> Type:
  {PR.first(W.WrappedEther,PM.source(ok,v,s,e),Nil{}) == L.answer.withdraw.open(v,e,s,b) : PR.Observation<W.WrappedEther>} ->
    at_open(s,b,e,d,PM.source(ok,v,s,e))
def head_fact(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,+end: Z.End<W.WrappedEther>,
    selected: {Some{W.Call.withdraw{v}} == W.decode(data) : Maybe<&2,W.Call>},
    seen: {PR.Seen{end,Nil{}} == L.answer.withdraw.open(v,e,s,b) : PR.Observation<W.WrappedEther>}) ->
    frozen(Z.open(W.WrappedEther,e,data,s,b),end):
  chosen_facts(Some{W.Call.withdraw{v}},e,data,s,b,s,b,Z.First{},Nil{},end,selected,agree_seen(end,Nil{},L.answer.withdraw.open(v,e,s,b),seen))
def refused(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(data) : Maybe<&2,W.Call>}) -> Covered(False{},v,s,b,e,data):
  h => head_fact(v,s,b,e,data,Z.Reverted{Nil{}},selected,h)
def trail(s: W.WrappedEther,b: N.U256,out: W.WrappedEther,q: F.Request,r: F.Reply) -> Z.History<W.WrappedEther>:
  Z.Resume{Z.First{},s,b,Nil{},out,Z.Call{q},r}
def callback_fact(+v: N.U256,+s: W.WrappedEther,+bal: N.U256,+e: C.Env,+data: F.Bytes,+out: W.WrappedEther,+q: F.Request,+r: F.Reply,+back: W.WrappedEther,+funds: N.U256,
    selected: {Some{W.Call.withdraw{v}} == W.decode(data) : Maybe<&2,W.Call>}) ->
    frozen(Z.Span{e,data,s,bal,back,funds,trail(s,bal,out,q,r),R.events(W.WrappedEther,L.answer.withdraw.resume(v,e,back,funds,r),Nil{})},R.end(W.WrappedEther,L.answer.withdraw.resume(v,e,back,funds,r))):
  +received = L.answer.withdraw.resume(v,e,back,funds,r)
  chosen_facts(Some{W.Call.withdraw{v}},e,data,s,bal,back,funds,trail(s,bal,out,q,r),R.events(W.WrappedEther,received,Nil{}),R.end(W.WrappedEther,received),selected,
    previous => ({==},{==}))
def callback_span(+v: N.U256,+s: W.WrappedEther,+bal: N.U256,+e: C.Env,+data: F.Bytes,+out: W.WrappedEther,+q: F.Request,+r: F.Reply,+back: W.WrappedEther,+funds: N.U256,-run: F.Run<W.WrappedEther>,
    selected: {Some{W.Call.withdraw{v}} == W.decode(data) : Maybe<&2,W.Call>},
    matches: {run == R.tree(W.WrappedEther,L.answer.withdraw.resume(v,e,back,funds,r)) : F.Run<W.WrappedEther>}) ->
    Z.Local(W.WrappedEther,Unit,V.solvent,H.mark,frozen,run,Z.Span{e,data,s,bal,back,funds,Z.Resume{Z.First{},s,bal,Nil{},out,Z.Call{q},r},Nil{}},funds):
  +received = L.answer.withdraw.resume(v,e,back,funds,r)
  PR.observed(W.WrappedEther,Unit,V.solvent,H.mark,frozen,received,run,e,data,s,bal,back,funds,trail(s,bal,out,q,r),matches,
    callback_fact(v,s,bal,e,data,out,q,r,back,funds,selected))
def request(a: F.Address,v: N.U256) -> F.Request: F.Stipend{a,v,Nil{}}
def good_callback(+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    +back: W.WrappedEther,+funds: N.U256,+x: F.Bytes,selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>}) ->
    Z.Local(W.WrappedEther,Unit,V.solvent,H.mark,frozen,V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),back,funds,F.Good{x}),
      H.resumed(a,v,V.wallet(a,t,n,self,id),d,s,b,F.Good{x},back,funds),funds):
  +e = V.wallet(a,t,n,self,id)
  callback_span(v,s,b,e,d,H.paid(s,a,v),request(a,v),F.Good{x},back,funds,V.resume(V.issued(e,a,v,V.credited(s,a),s),back,funds,F.Good{x}),selected,
    after_good(a,v,s,back,funds,x,t,n,self,id))
def bad_callback(+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    +x: F.Bytes,selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>}) ->
    Z.Local(W.WrappedEther,Unit,V.solvent,H.mark,frozen,V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),H.paid(s,a,v),b,F.Bad{x}),
      H.resumed(a,v,V.wallet(a,t,n,self,id),d,s,b,F.Bad{x},H.paid(s,a,v),b),b):
  +e = V.wallet(a,t,n,self,id)
  +out = H.paid(s,a,v)
  callback_span(v,s,b,e,d,out,request(a,v),F.Bad{x},out,b,V.resume(V.issued(e,a,v,V.credited(s,a),s),out,b,F.Bad{x}),selected,
    after_bad(a,v,s,out,b,x,t,n,self,id))
def transferred(+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    +selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},cover: {True{} == G.credit(v,s,a) : Bool},inv: V.solvent(s,b)) ->
    Covered(True{},v,s,b,V.wallet(a,t,n,self,id),d):
  seen =>
    (head_fact(v,s,b,V.wallet(a,t,n,self,id),d,Z.Issued{H.paid(s,a,v),Z.Call{request(a,v)}},selected,seen),
     can => H.state_after(s,a,v,b,inv,cover,can),
     can => back => funds => h => same => x => good_callback(v,a,s,b,t,n,self,id,d,back,funds,x,selected),
     x => bad_callback(v,a,s,b,t,n,self,id,d,x,selected))
def can_withdraw(ok: Bool,+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},cover: {ok == G.credit(v,s,a) : Bool},inv: V.solvent(s,b)) ->
    Covered(ok,v,s,b,V.wallet(a,t,n,self,id),d):
  match ok:
    case False{}: refused(v,s,b,V.wallet(a,t,n,self,id),d,selected)
    case True{}: transferred(v,a,s,b,t,n,self,id,d,selected,cover,inv)
def writable_frame(ro: Bool,+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},inv: V.solvent(s,b)) ->
    Covered(G.permit(True{},ro,G.credit(v,s,a)),v,s,b,C.Env{a,V.zero(),t,n,self,id,ro},d):
  match ro:
    case True{}: refused(v,s,b,V.readonly(a,t,n,self,id),d,selected)
    case False{}: can_withdraw(G.credit(v,s,a),v,a,s,b,t,n,self,id,d,selected,{==},inv)
def no_value_frame(free: Bool,+p: N.U256,+ro: Bool,+v: N.U256,+a: F.Address,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,+d: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},inv: V.solvent(s,b),zero: {free == G.fee(p) : Bool}) ->
    Covered(G.permit(free,ro,G.credit(v,s,a)),v,s,b,C.Env{a,p,t,n,self,id,ro},d):
  match free:
    case False{}: refused(v,s,b,C.Env{a,p,t,n,self,id,ro},d,selected)
    case True{}:
      %Equal.sym(N.U256,p,V.zero(),G.no_value(p,zero)) : Covered(G.permit(True{},ro,G.credit(v,s,a)),v,s,b,C.Env{a,_,t,n,self,id,ro},d)
      writable_frame(ro,v,a,s,b,t,n,self,id,d,selected,inv)
def allowed_frame(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+d: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},inv: V.solvent(s,b)) ->
    Covered(G.permit(G.fee(C.pay(e)),U.static(e),G.credit(v,s,U.caller(e))),v,s,b,e,d):
  match e:
    case C.Env{a,+p,t,n,self,id,ro}: no_value_frame(G.fee(p),p,ro,v,a,s,b,t,n,self,id,d,selected,inv,{==})
def withdrawal_span(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+d: F.Bytes,
    +selected: {Some{W.Call.withdraw{v}} == W.decode(d) : Maybe<&2,W.Call>},+inv: V.solvent(s,b)) -> starts(s,b,e,d):
  %Equal.sym(F.Run<W.WrappedEther>,W.observed_entry(s,b,e,d),PM.source(G.permit(G.fee(C.pay(e)),U.static(e),G.credit(v,s,U.caller(e))),v,s,e),PM.agreement(v,s,b,e,d,selected,inv)) : at_open(s,b,e,d,_)
  allowed_frame(v,s,b,e,d,selected,inv)(PM.first(v,s,e))
def decide(+choice: Maybe<&2,W.Call>,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+data: F.Bytes,+selected: {choice == W.decode(data) : Maybe<&2,W.Call>},inv: V.solvent(s,b)) ->
    starts(s,b,e,data):
  match choice:
    case None{}: terminal_span(None{},R.Reverted{Nil{}},s,b,e,data,selected,unknown(s,b,e,data,selected),({==},{==}))
    case Some{W.Call.name{}}: chosen_terminal(W.Call.name{},L.answer.name,s,b,e,data,selected,raw_name(),({==},{==}))
    case Some{W.Call.symbol{}}: chosen_terminal(W.Call.symbol{},L.answer.symbol,s,b,e,data,selected,raw_symbol(),({==},{==}))
    case Some{W.Call.decimals{}}: chosen_terminal(W.Call.decimals{},L.answer.decimals,s,b,e,data,selected,raw_decimals(),({==},{==}))
    case Some{W.Call.totalSupply{}}: chosen_terminal(W.Call.totalSupply{},L.answer.totalSupply,s,b,e,data,selected,raw_totalSupply(),({==},{==}))
    case Some{W.Call.balanceOf{+src}}: chosen_terminal(W.Call.balanceOf{src},L.answer.balanceOf(src),s,b,e,data,selected,raw_balanceOf(src),({==},{==}))
    case Some{W.Call.allowance{+src,+guy}}: chosen_terminal(W.Call.allowance{src,guy},L.answer.allowance(src,guy),s,b,e,data,selected,raw_allowance(src,guy),({==},{==}))
    case Some{W.Call.receive{}}: chosen_terminal(W.Call.receive{},L.answer.receive,s,b,e,data,selected,raw_receive(),({==},{==}))
    case Some{W.Call.deposit{}}: chosen_terminal(W.Call.deposit{},L.answer.deposit,s,b,e,data,selected,raw_deposit(),({==},{==}))
    case Some{W.Call.fallback{+original}}: chosen_terminal(W.Call.fallback{original},L.answer.fallback(original),s,b,e,data,selected,raw_fallback(original),({==},{==}))
    case Some{W.Call.approve{+who,+v}}: chosen_terminal(W.Call.approve{who,v},L.answer.approve(who,v),s,b,e,data,selected,raw_approve(who,v),({==},{==}))
    case Some{W.Call.transfer{+dst,+wad}}: chosen_terminal(W.Call.transfer{dst,wad},L.answer.transfer(dst,wad),s,b,e,data,selected,raw_transfer(dst,wad),({==},{==}))
    case Some{W.Call.transferFrom{+src,+dst,+wad}}: chosen_terminal(W.Call.transferFrom{src,dst,wad},L.answer.transferFrom(src,dst,wad),s,b,e,data,selected,raw_transferFrom(src,dst,wad),({==},{==}))
    case Some{W.Call.withdraw{+v}}: withdrawal_span(v,s,b,e,data,selected,inv)
def deployed_local() -> Z.Rule(W.WrappedEther,Unit,V.solvent,H.mark,frozen,W.observed_entry):
  +s => +pre => +e => +data => fit => inv => decide(W.decode(data),s,N.U256.add_wrap(pre,C.pay(e)),e,data,{==},G.credited_funds(s,pre,C.pay(e),fit,inv))
def L.receipts.local(): deployed_local()
