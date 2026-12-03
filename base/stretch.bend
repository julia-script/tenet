import Base
import ./trace.bend as F
import ./chain.bend as C
import ./numbers.bend as N

# The last element of History is the entry call. Each reply records the
# preceding request, handoff account and logs and points farther backward.
type Edge is Data:
  Call{request: F.Request}
  Query{request: F.Query}
type History<-S: Data> is Data:
  First{}
  Resume{earlier: History<S>, start: S, balance: N.U256, logs: List<&2,F.Log>, handoff: S, edge: Edge, reply: F.Reply}

type Span<-S: Data> is Data:
  Span{env: C.Env,input: F.Bytes,initial: S,funds: N.U256,start: S,balance: N.U256,
       history: History<S>,logs: List<&2,F.Log>}
type End<-S: Data> is Data:
  Returned{state: S,data: F.Bytes}
  Reverted{data: F.Bytes}
  Issued{state: S,edge: Edge}
def Law(S: Data) -> Type: Span<S> -> End<S> -> Type
def open(-S: Data,e: C.Env,d: F.Bytes,+s: S,+b: N.U256) -> Span<S>:
  Span{e,d,s,b,s,b,First{},Nil{}}
def append_log(ls: List<&2,F.Log>,event: F.Log) -> List<&2,F.Log>:
  match ls:
    case Nil{}: Con{event,Nil{}}
    case Con{first,rest}: Con{first,append_log(rest,event)}
def log(-S: Data,c: Span<S>,l: F.Log) -> Span<S>:
  match c:
    case Span{e,d,i,f,s,b,h,logs}: Span{e,d,i,f,s,b,h,append_log(logs,l)}
def resume(-S: Data,c: Span<S>,st: S,edge: Edge,r: F.Reply,back: S,funds: N.U256) -> Span<S>:
  match c:
    case Span{e,d,i,f,s,b,h,logs}: Span{e,d,i,f,back,funds,Resume{h,s,b,logs,st,edge,r},Nil{}}

# Every endpoint is checked, including successful completion and Stop. At
# a successful CALL, the nested execution must establish the same invariant
# and protected projection; the global theorem derives them from C.Valid.
# The visible log list is local to this frame and stretch, in emission order.
def Local(-S: Data,-T: Data,I: S -> N.U256 -> Type,g: S -> T,L: Law(S),t: F.Run<S>,c: Span<S>,b: N.U256) -> Type:
  match t:
    case F.Over{s,x}: L(c,Returned{s,x})
    case F.Stop{x}: L(c,Reverted{x})
    case F.Logged{x,rest}: Local(S,T,I,g,L,rest,log(S,c,x),b)
    case F.Yield{+s,+q,k}:
      (L(c,Issued{s,Call{q}}) &
       ((F.CanPay(q,b) -> I(s,Word.sub(256n,b,F.Request.pay(q)))) &
       ((F.CanPay(q,b) -> @back: S -> @funds: N.U256 -> I(back,funds) -> {g(back) == g(s) : T} ->
         @x: F.Bytes -> Local(S,T,I,g,L,k(back,funds,F.Good{x}),resume(S,c,s,Call{q},F.Good{x},back,funds),funds)) &
        (@x: F.Bytes -> Local(S,T,I,g,L,k(s,b,F.Bad{x}),resume(S,c,s,Call{q},F.Bad{x},s,b),b)))))
    case F.InspectCode{target,k}: @bit: Bool -> Local(S,T,I,g,L,k(bit),c,b)
    case F.Ask{+s,+q,k}:
      (L(c,Issued{s,Query{q}}) & (I(s,b) & (@r: F.Reply ->
        Local(S,T,I,g,L,k(s,b,r),resume(S,c,s,Query{q},r,s,b),b))))

def Rule(-S: Data,-T: Data,-I: S -> N.U256 -> Type,-g: S -> T,-L: Law(S),-entry: C.Entry(S)) -> Type:
  @s: S -> @b: N.U256 -> @e: C.Env -> @d: F.Bytes -> N.U256.Fits(b,C.pay(e)) -> I(s,b) ->
  Local(S,T,I,g,L,entry(s,N.U256.add_wrap(b,C.pay(e)),e,d),open(S,e,d,s,N.U256.add_wrap(b,C.pay(e))),N.U256.add_wrap(b,C.pay(e)))

# A focus selects a finite prefix. Fork supplies the actual C.Valid prefix
# between a payment and entry into this contract. StaticEnter selects the
# corresponding view within a static call, previously missing from Focus.
type Path<-S: Data> is Data:
  Here{}
  CheckedCode{present: Bool,rest: Path<S>}
  AfterLog{rest: Path<S>}
  Paid{inner: C.Script<S>,mid: S,bal: N.U256,gift: N.U256,data: F.Bytes,rest: Path<S>}
  Refused{bytes: F.Bytes,rest: Path<S>}
  Answered{r: F.Reply,rest: Path<S>}
  Fork{before: C.Script<S>,mid: S,bal: N.U256,env: C.Env,data: F.Bytes,rest: Path<S>}
  StaticEnter{env: C.Env,data: F.Bytes,rest: Path<S>}

# Descendants of a STATICCALL have a zero call value and inherit static
# mode. The other environment fields cover the same overapproximation as
# C.StepRule. A prefix does not require a successful enclosing frame.
def readonly(e: C.Env) -> C.Env:
  match e:
    case C.Env{caller,v,time,height,self,id,ro}: C.Env{caller,Word.zero(256n),time,height,self,id,True{}}
def At(-S: Data,L: Law(S),entry: C.Entry(S),p: Path<S>,c: Span<S>,+b: N.U256,t: F.Run<S>) -> Type:
  match p t:
    case CheckedCode{bit,rest} F.InspectCode{target,k}: At(S,L,entry,rest,c,b,k(bit))
    case Here{} F.Over{s,d}: L(c,Returned{s,d})
    case Here{} F.Stop{d}: L(c,Reverted{d})
    case Here{} F.Yield{s,q,k}: L(c,Issued{s,Call{q}})
    case Here{} F.Ask{s,q,k}: L(c,Issued{s,Query{q}})
    case AfterLog{rest} F.Logged{l,k}: At(S,L,entry,rest,log(S,c,l),b,k)
    case Paid{sc,+mid,+bal,+gift,+d,rest} F.Yield{+s,+q,k}:
      F.CanPay(q,b) -> C.Valid_body(S,entry,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},mid,bal) ->
      N.U256.Fits(bal,gift) ->
      At(S,L,entry,rest,resume(S,c,s,Call{q},F.Good{d},mid,N.U256.add_wrap(bal,gift)),N.U256.add_wrap(bal,gift),k(mid,N.U256.add_wrap(bal,gift),F.Good{d}))
    case Refused{+d,rest} F.Yield{+s,+q,k}:
      At(S,L,entry,rest,resume(S,c,s,Call{q},F.Bad{d},s,b),b,k(s,b,F.Bad{d}))
    case Answered{+r,rest} F.Ask{+s,+q,k}:
      At(S,L,entry,rest,resume(S,c,s,Query{q},r,s,b),b,k(s,b,r))
    case Fork{sc,+mid,+bal,+e,+d,rest} F.Yield{+s,+q,k}:
      F.CanPay(q,b) -> C.Valid_body(S,entry,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},mid,bal) ->
      N.U256.Fits(bal,C.pay(e)) ->
      At(S,L,entry,rest,open(S,e,d,mid,N.U256.add_wrap(bal,C.pay(e))),N.U256.add_wrap(bal,C.pay(e)),entry(mid,N.U256.add_wrap(bal,C.pay(e)),e,d))
    case StaticEnter{+e,+d,rest} F.Ask{+s,q,k}:
      N.U256.Fits(b,C.pay(readonly(e))) ->
      At(S,L,entry,rest,open(S,readonly(e),d,s,N.U256.add_wrap(b,C.pay(readonly(e)))),N.U256.add_wrap(b,C.pay(readonly(e))),entry(s,N.U256.add_wrap(b,C.pay(readonly(e))),readonly(e),d))
    case any tree: Unit

def at(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~L: Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,g,entry),~local_rule: Rule(S,T,I,g,L,entry),
       p: Path<S>,+c: Span<S>,+b: N.U256,t: F.Run<S>,h: Local(S,T,I,g,L,t,c,b)) -> At(S,L,entry,p,c,b,t):
  match p t:
    case Here{} F.Over{s,d}: h
    case Here{} F.Stop{d}: h
    case Here{} F.Yield{s,q,k}:
      (boundary,later) = h
      boundary
    case Here{} F.Ask{s,q,k}:
      (boundary,later) = h
      boundary
    case AfterLog{rest} F.Logged{+l,k}: at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,log(S,c,l),b,k,h)
    case Paid{+sc,+mid,+bal,+gift,+d,rest} F.Yield{+s,+q,k}:
      (boundary,seen,good,bad) = h
      +can => valid => fit =>
        +credit = N.U256.add_wrap(bal,gift)
        C.hand_back(S,T,I,g,mid,bal,g(s),
          At(S,L,entry,rest,resume(S,c,s,Call{q},F.Good{d},mid,credit),credit,k(mid,credit,F.Good{d})),
          C.sound(S,T,I,g,entry,gifts,steps,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},g(s),mid,bal,(seen(can),{==}),valid),
          inv => same => at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,resume(S,c,s,Call{q},F.Good{d},mid,credit),credit,k(mid,credit,F.Good{d}),good(can,mid,credit,gifts(mid,bal,gift,fit,inv),same,d)))
    case Refused{+d,rest} F.Yield{+s,+q,k}:
      (boundary,seen,good,bad) = h
      at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,resume(S,c,s,Call{q},F.Bad{d},s,b),b,k(s,b,F.Bad{d}),bad(d))
    case Answered{+r,rest} F.Ask{+s,+q,k}:
      (boundary,seen,answer) = h
      at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,resume(S,c,s,Query{q},r,s,b),b,k(s,b,r),answer(r))
    case Fork{+sc,+mid,+bal,+e,+d,rest} F.Yield{+s,+q,k}:
      (boundary,seen,good,bad) = h
      +can => valid => fit =>
        +credit = N.U256.add_wrap(bal,C.pay(e))
        C.hand_back(S,T,I,g,mid,bal,g(s),At(S,L,entry,rest,open(S,e,d,mid,credit),credit,entry(mid,credit,e,d)),
          C.sound(S,T,I,g,entry,gifts,steps,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},g(s),mid,bal,(seen(can),{==}),valid),
          inv => same => at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,open(S,e,d,mid,credit),credit,entry(mid,credit,e,d),local_rule(mid,bal,e,d,fit,inv)))
    case StaticEnter{+e,+d,rest} F.Ask{+s,q,k}:
      (boundary,seen,answer) = h
      fit =>
        +env = readonly(e)
        +credit = N.U256.add_wrap(b,C.pay(env))
        at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,open(S,env,d,s,credit),credit,entry(s,credit,env,d),local_rule(s,b,env,d,fit,seen))
    case Here{} F.Logged{l,k}: Unit{}
    case AfterLog{p} F.Over{s,d}: Unit{}
    case AfterLog{p} F.Stop{d}: Unit{}
    case AfterLog{p} F.Yield{s,q,k}: Unit{}
    case AfterLog{p} F.Ask{s,q,k}: Unit{}
    case Paid{sc,s,b,g,d,p} F.Over{s,d}: Unit{}
    case Paid{sc,s,b,g,d,p} F.Stop{d}: Unit{}
    case Paid{sc,s,b,g,d,p} F.Logged{l,k}: Unit{}
    case Paid{sc,s,b,g,d,p} F.Ask{s,q,k}: Unit{}
    case Refused{d,p} F.Over{s,d}: Unit{}
    case Refused{d,p} F.Stop{d}: Unit{}
    case Refused{d,p} F.Logged{l,k}: Unit{}
    case Refused{d,p} F.Ask{s,q,k}: Unit{}
    case Answered{r,p} F.Over{s,d}: Unit{}
    case Answered{r,p} F.Stop{d}: Unit{}
    case Answered{r,p} F.Logged{l,k}: Unit{}
    case Answered{r,p} F.Yield{s,q,k}: Unit{}
    case Fork{sc,s,b,e,d,p} F.Over{s,d}: Unit{}
    case Fork{sc,s,b,e,d,p} F.Stop{d}: Unit{}
    case Fork{sc,s,b,e,d,p} F.Logged{l,k}: Unit{}
    case Fork{sc,s,b,e,d,p} F.Ask{s,q,k}: Unit{}
    case StaticEnter{e,d,p} F.Over{s,d}: Unit{}
    case StaticEnter{e,d,p} F.Stop{d}: Unit{}
    case StaticEnter{e,d,p} F.Logged{l,k}: Unit{}
    case StaticEnter{e,d,p} F.Yield{s,q,k}: Unit{}
    case Here{} F.InspectCode{target,next}: Unit{}
    case AfterLog{p} F.InspectCode{target,next}: Unit{}
    case Paid{sc,s,b,g,d,p} F.InspectCode{target,next}: Unit{}
    case Refused{d,p} F.InspectCode{target,next}: Unit{}
    case Answered{r,p} F.InspectCode{target,next}: Unit{}
    case Fork{sc,s,b,e,d,p} F.InspectCode{target,next}: Unit{}
    case StaticEnter{e,d,p} F.InspectCode{target,next}: Unit{}
    case CheckedCode{+bit,rest} F.InspectCode{target,k}:
      at(S,T,I,g,L,entry,gifts,steps,local_rule,rest,c,b,k(bit),F.on_code(x => Local(S,T,I,g,L,k(x),c,b),h,bit))
    case CheckedCode{bit,rest} F.Over{st,data}: Unit{}
    case CheckedCode{bit,rest} F.Stop{data}: Unit{}
    case CheckedCode{bit,rest} F.Logged{log,next}: Unit{}
    case CheckedCode{bit,rest} F.Yield{st,q,k}: Unit{}
    case CheckedCode{bit,rest} F.Ask{st,q,k}: Unit{}

# Replay deployment and any intervening commits, then the requested frame
# prefix. The invariant witness may have kind Type. Exactly one path is
# selected, so each affine witness is consumed once.
def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~L: Law(S),~entry: C.Entry(S),
      ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,g,entry),~local_rule: Rule(S,T,I,g,L,entry),
      ~clear: T,~empty: S,~init: C.Ctor(S),~init_rule: C.InitRule(S,T,I,g,clear,empty,init),
      ctor: C.Script<S>,after: C.Script<S>,+pre: N.U256,+ce: C.Env,+args: F.Bytes,+mid: S,+mb: N.U256,
      +s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,p: Path<S>,fits: N.U256.Fits(pre,C.pay(ce)),
      created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(ce)),C.Frame{C.Tx.run(S,init(args),ce,empty,N.U256.add_wrap(pre,C.pay(ce)))},mid,mb),
      intervening: C.Valid(S,entry,after,mid,mb,C.Batch{},s,b),can_enter: N.U256.Fits(b,C.pay(e))) ->
      At(S,L,entry,p,open(S,e,d,s,N.U256.add_wrap(b,C.pay(e))),N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  +credit = N.U256.add_wrap(b,C.pay(e))
  C.hand_back(S,T,I,g,s,b,clear,At(S,L,entry,p,open(S,e,d,s,credit),credit,entry(s,credit,e,d)),
    C.deployed(S,T,I,g,entry,gifts,steps,clear,empty,init,init_rule,ctor,after,pre,ce,args,mid,mb,s,b,fits,created,intervening),
    inv => same => at(S,T,I,g,L,entry,gifts,steps,local_rule,p,open(S,e,d,s,credit),credit,entry(s,credit,e,d),local_rule(s,b,e,d,can_enter,inv)))
