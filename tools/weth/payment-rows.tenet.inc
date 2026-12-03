# Independent checked statements use the original raw decoder and preserve
# solvent storage across forced gifts and incoming value.
def opening_entry(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+raw: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(raw) : Maybe<&2,W.Call>},inv: V.solvent(s,b)) ->
    {PR.first(W.WrappedEther,W.observed_entry(s,b,e,raw),Nil{}) == answer.withdraw.open(v,e,s,b) : PR.Observation<W.WrappedEther>}:
  %Equal.sym(F.Run<W.WrappedEther>,W.observed_entry(s,b,e,raw),PM.source(G.permit(G.fee(C.pay(e)),U.static(e),G.credit(v,s,U.caller(e))),v,s,e),PM.agreement(v,s,b,e,raw,selected,inv)) : {PR.first(W.WrappedEther,_,Nil{}) == answer.withdraw.open(v,e,s,b) : PR.Observation<W.WrappedEther>}
  PM.first(v,s,e)
def raw_open(+v: N.U256) -> PR.Opening(W.WrappedEther,W.Call,V.solvent,W.decode,W.observed_entry,W.Call.withdraw{v},answer.withdraw.open(v)):
  +s => +pre => +e => +raw => +fit => inv => selected =>
    opening_entry(v,s,N.U256.add_wrap(pre,C.pay(e)),e,raw,selected,G.credited_funds(s,pre,C.pay(e),fit,inv))

# A concrete emitted payment reaches the authored one-edge history. Checking
# this separately prevents misspelled recipients or amounts being vacuous.
def payment_history(+v: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256) ->
    {PR.visible(F.Stipend{U.caller(e),v,Nil{}}) == history.withdraw.resume(v,e,s,b) : PR.Payment}: {==}
# Check the failure payload directly on a nonempty in-bounds reply.
def relays_raw(+v: N.U256,+e: C.Env,+s: W.WrappedEther,+b: N.U256,+byte: Word(8n)) ->
    {R.tree(W.WrappedEther,answer.withdraw.resume(v,e,s,b,F.Bad{Con{byte,Nil{}}})) == F.Stop{Con{byte,Nil{}}} : F.Run<W.WrappedEther>}: {==}
def accepted_bytes(ok: Bool,+x: F.Bytes,+a: F.Address,+v: N.U256,+back: W.WrappedEther) ->
    {V.expected(ok,F.Good{x},a,v,back) == R.tree(W.WrappedEther,PR.adjudicate(W.WrappedEther,ok,F.Good{x},Nil{},
       R.Emitted{W.event.Withdrawal(a,v),R.Returned{back,Nil{}}},PR.Echo{})) : F.Run<W.WrappedEther>}:
  match ok:
    case True{}: {==}
    case False{}: {==}
def rejected_bytes(ok: Bool,+x: F.Bytes,+a: F.Address,+v: N.U256,+back: W.WrappedEther) ->
    {V.expected(ok,F.Bad{x},a,v,back) == R.tree(W.WrappedEther,PR.adjudicate(W.WrappedEther,ok,F.Bad{x},Nil{},
       R.Emitted{W.event.Withdrawal(a,v),R.Returned{back,Nil{}}},PR.Echo{})) : F.Run<W.WrappedEther>}:
  match ok:
    case True{}: {==}
    case False{}: {==}
def after_good(+a: F.Address,+v: N.U256,+s: W.WrappedEther,+back: W.WrappedEther,+funds: N.U256,+x: F.Bytes,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256) ->
    {V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),back,funds,F.Good{x}) ==
      R.tree(W.WrappedEther,answer.withdraw.resume(v,V.wallet(a,t,n,self,id),back,funds,F.Good{x})) : F.Run<W.WrappedEther>}:
  Equal.trans(F.Run<W.WrappedEther>,V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),back,funds,F.Good{x}),
    V.expected(B.allowed(B.limit(),x),F.Good{x},a,v,back),R.tree(W.WrappedEther,answer.withdraw.resume(v,V.wallet(a,t,n,self,id),back,funds,F.Good{x})),
    V.all_replies(a,v,V.credited(s,a),s,back,funds,F.Good{x},t,n,self,id),accepted_bytes(B.allowed(B.limit(),x),x,a,v,back))
def after_bad(+a: F.Address,+v: N.U256,+s: W.WrappedEther,+back: W.WrappedEther,+funds: N.U256,+x: F.Bytes,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256) ->
    {V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),back,funds,F.Bad{x}) ==
      R.tree(W.WrappedEther,answer.withdraw.resume(v,V.wallet(a,t,n,self,id),back,funds,F.Bad{x})) : F.Run<W.WrappedEther>}:
  Equal.trans(F.Run<W.WrappedEther>,V.resume(V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s),back,funds,F.Bad{x}),
    V.expected(B.allowed(B.limit(),x),F.Bad{x},a,v,back),R.tree(W.WrappedEther,answer.withdraw.resume(v,V.wallet(a,t,n,self,id),back,funds,F.Bad{x})),
    V.all_replies(a,v,V.credited(s,a),s,back,funds,F.Bad{x},t,n,self,id),rejected_bytes(B.allowed(B.limit(),x),x,a,v,back))
def After(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,r: F.Run<W.WrappedEther>) -> Type:
  PR.After(W.WrappedEther,V.solvent,r,b,history.withdraw.resume(v,e,s,b),answer.withdraw.resume(v,e))
def paid(+a: F.Address,+v: N.U256,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256) ->
    After(v,s,b,V.wallet(a,t,n,self,id),V.issued(V.wallet(a,t,n,self,id),a,v,V.credited(s,a),s)):
  witness =>
    (can => +back => +funds => invariant => +x => after_good(a,v,s,back,funds,x,t,n,self,id),
     +x => after_bad(a,v,s,V.debited(s,a,v,V.credited(s,a)),b,x,t,n,self,id))
def affordability(enough: Bool,+a: F.Address,+v: N.U256,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256) ->
    After(v,s,b,V.wallet(a,t,n,self,id),PM.source(enough,v,s,V.wallet(a,t,n,self,id))):
  match enough:
    case False{}: Unit{}
    case True{}: paid(a,v,s,b,t,n,self,id)
def no_fee(ro: Bool,+a: F.Address,+v: N.U256,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256) ->
    After(v,s,b,C.Env{a,V.zero(),t,n,self,id,ro},PM.source(G.permit(True{},ro,G.credit(v,s,a)),v,s,C.Env{a,V.zero(),t,n,self,id,ro})):
  match ro:
    case True{}: Unit{}
    case False{}: affordability(G.credit(v,s,a),a,v,s,b,t,n,self,id)
def value_guard(ok: Bool,+p: N.U256,+ro: Bool,+a: F.Address,+v: N.U256,+s: W.WrappedEther,+b: N.U256,+t: N.U256,+n: N.U256,+self: F.Address,+id: N.U256,
    eq: {ok == G.fee(p) : Bool}) ->
    After(v,s,b,C.Env{a,p,t,n,self,id,ro},PM.source(G.permit(ok,ro,G.credit(v,s,a)),v,s,C.Env{a,p,t,n,self,id,ro})):
  match ok:
    case False{}: Unit{}
    case True{}:
      %Equal.sym(N.U256,p,V.zero(),G.no_value(p,eq)) : After(v,s,b,C.Env{a,_,t,n,self,id,ro},PM.source(G.permit(True{},ro,G.credit(v,s,a)),v,s,C.Env{a,_,t,n,self,id,ro}))
      no_fee(ro,a,v,s,b,t,n,self,id)
def after_model(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env) ->
    After(v,s,b,e,PM.source(G.permit(G.fee(C.pay(e)),U.static(e),G.credit(v,s,U.caller(e))),v,s,e)):
  match e:
    case C.Env{a,+p,t,n,self,id,ro}: value_guard(G.fee(p),p,ro,a,v,s,b,t,n,self,id,{==})
def resumed_entry(+v: N.U256,+s: W.WrappedEther,+b: N.U256,+e: C.Env,+raw: F.Bytes,
    selected: {Some{W.Call.withdraw{v}} == W.decode(raw) : Maybe<&2,W.Call>},inv: V.solvent(s,b)) ->
    After(v,s,b,e,W.observed_entry(s,b,e,raw)):
  %Equal.sym(F.Run<W.WrappedEther>,W.observed_entry(s,b,e,raw),PM.source(G.permit(G.fee(C.pay(e)),U.static(e),G.credit(v,s,U.caller(e))),v,s,e),PM.agreement(v,s,b,e,raw,selected,inv)) : After(v,s,b,e,_)
  after_model(v,s,b,e)
def raw_resume(+v: N.U256) -> PR.Resumption(W.WrappedEther,W.Call,V.solvent,W.decode,W.observed_entry,W.Call.withdraw{v},history.withdraw.resume(v),answer.withdraw.resume(v)):
  +s => +pre => +e => +raw => +fit => inv => selected =>
    resumed_entry(v,s,N.U256.add_wrap(pre,C.pay(e)),e,raw,selected,G.credited_funds(s,pre,C.pay(e),fit,inv))
