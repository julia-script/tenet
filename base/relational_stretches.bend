import Base
import ./numbers.bend as N
import ./trace.bend as F
import ./chain.bend as C
import ./segments.bend as M
import ./affine_segments.bend as A
import ./stretch.bend as L

# Evaluate a state-to-state transition on the same nested frame paths used
# by receipt laws. A failed payment preserves the prior transition start.
def At(-S: Data,R: M.Law(S),entry: C.Entry(S),p: L.Path<S>,+b: N.U256,t: F.Run<S>,e: C.Env,d: F.Bytes,a: S) -> Type:
  match p t:
    case L.CheckedCode{bit,rest} F.InspectCode{target,k}: At(S,R,entry,rest,b,k(bit),e,d,a)
    case L.Here{} F.Over{s,data}: R(e,d,a,s,F.Ended{})
    case L.Here{} F.Yield{s,q,k}: F.CanPay(q,b) -> R(e,d,a,s,F.Called{q})
    case L.Here{} F.Ask{s,q,k}: R(e,d,a,s,F.Asked{q})
    case L.AfterLog{rest} F.Logged{l,k}: At(S,R,entry,rest,b,k,e,d,a)
    case L.Paid{sc,+mid,+bal,+gift,+x,rest} F.Yield{+s,+q,k}:
      F.CanPay(q,b) -> C.Valid_body(S,entry,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},mid,bal) ->
      N.U256.Fits(bal,gift) -> At(S,R,entry,rest,N.U256.add_wrap(bal,gift),k(mid,N.U256.add_wrap(bal,gift),F.Good{x}),e,d,mid)
    case L.Refused{+x,rest} F.Yield{+s,q,k}: At(S,R,entry,rest,b,k(s,b,F.Bad{x}),e,d,a)
    case L.Answered{+r,rest} F.Ask{+s,q,k}: At(S,R,entry,rest,b,k(s,b,r),e,d,s)
    case L.Fork{sc,+mid,+bal,+env,+data,rest} F.Yield{+s,+q,k}:
      F.CanPay(q,b) -> C.Valid_body(S,entry,sc,s,Word.sub(256n,b,F.Request.pay(q)),C.Batch{},mid,bal) ->
      N.U256.Fits(bal,C.pay(env)) -> At(S,R,entry,rest,N.U256.add_wrap(bal,C.pay(env)),entry(mid,N.U256.add_wrap(bal,C.pay(env)),env,data),env,data,mid)
    case L.StaticEnter{+env,+data,rest} F.Ask{+s,q,k}:
      N.U256.Fits(b,C.pay(L.readonly(env))) ->
      At(S,R,entry,rest,N.U256.add_wrap(b,C.pay(L.readonly(env))),entry(s,N.U256.add_wrap(b,C.pay(L.readonly(env))),L.readonly(env),data),L.readonly(env),data,s)
    case any tree: Unit

# Each replay of a finite operational prefix supplies fresh affine evidence.
# Fork spends one level each for handing out a balance, advancing a committed
# child batch and entering the next call. A static read needs only the first
# and last of those operations.
def depth(-S: Data,p: L.Path<S>) -> Nat:
  match p:
    case L.CheckedCode{bit,rest}: 1n+depth(S,rest)
    case L.Here{}: 0n
    case L.AfterLog{rest}: 1n+depth(S,rest)
    case L.Paid{sc,s,b,g,d,rest}: 1n+depth(S,rest)
    case L.Refused{d,rest}: 1n+depth(S,rest)
    case L.Answered{r,rest}: 1n+depth(S,rest)
    case L.Fork{sc,s,b,e,d,rest}: 1n+1n+1n+depth(S,rest)
    case L.StaticEnter{e,d,rest}: 1n+1n+depth(S,rest)

def handed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~R: M.Law(S),
       n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-key: T,+mid: S,+q: F.Query,-k: S -> N.U256 -> F.Reply -> F.Run<S>,
       proofs: A.Copies(1n+n,M.Ready(S,T,I,g,R,s,b,C.Frame{F.Ask{mid,q,k}},key,e,d,a))) -> A.Copies(n,I(mid,b)):
  match n:
    case 0n:
      (one,two) = proofs
      (keeps,moves) = one
      (inv,rest) = keeps
      inv
    case 1n++p:
      (left,right) = proofs
      (handed(S,T,I,g,R,p,s,b,e,d,a,key,mid,q,k,left),handed(S,T,I,g,R,p,s,b,e,d,a,key,mid,q,k,right))

def at(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~R: M.Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,g,entry),~moves: M.MoveRule(S,T,I,g,R,entry),
       +p: L.Path<S>,+s: S,+b: N.U256,t: F.Run<S>,-key: T,+e: C.Env,+d: F.Bytes,+a: S,
       h: A.Copies(depth(S,p),M.Ready(S,T,I,g,R,s,b,C.Frame{t},key,e,d,a))) -> At(S,R,entry,p,b,t,e,d,a):
  match p t:
    case L.Here{} F.Over{st,bytes}:
      (keep,move) = h
      move
    case L.Here{} F.Yield{st,q,k}:
      (keep,seen,ok,bad) = h
      seen
    case L.Here{} F.Ask{st,q,k}:
      (keep,seen,reply) = h
      seen
    case L.AfterLog{+rest} F.Logged{l,k}:
      (one,two) = h
      at(S,T,I,g,R,entry,gifts,keeps,moves,rest,s,b,k,key,e,d,a,one)
    case L.Paid{+sc,+mid,+bal,+gift,+x,+rest} F.Yield{+st,+q,k}:
      can => valid => fit =>
        +credit = N.U256.add_wrap(bal,gift)
        at(S,T,I,g,R,entry,gifts,keeps,moves,rest,mid,credit,k(mid,credit,F.Good{x}),key,e,d,mid,
          A.resume(S,T,I,g,R,entry,gifts,keeps,moves,depth(S,rest),s,b,e,d,a,key,st,q,k,sc,mid,bal,gift,x,can,valid,fit,h))
    case L.Refused{+x,+rest} F.Yield{+st,+q,k}:
      at(S,T,I,g,R,entry,gifts,keeps,moves,rest,st,b,k(st,b,F.Bad{x}),key,e,d,a,
        A.failed(S,T,I,g,R,depth(S,rest),s,b,e,d,a,key,st,q,k,x,h))
    case L.Answered{+r,+rest} F.Ask{+st,+q,k}:
      at(S,T,I,g,R,entry,gifts,keeps,moves,rest,st,b,k(st,b,r),key,e,d,st,
        A.answered(S,T,I,g,R,depth(S,rest),s,b,e,d,a,key,st,q,k,r,h))
    case L.Fork{+sc,+mid,+bal,+env,+data,+rest} F.Yield{+st,+q,k}:
      can => valid => fit =>
        +n = depth(S,rest)
        +debit = Word.sub(256n,b,F.Request.pay(q))
        +credit = N.U256.add_wrap(bal,C.pay(env))
        handed_out = A.below(S,T,I,g,R,1n+1n+n,s,b,e,d,a,key,st,q,k,can,h)
        at_entry = A.later(S,T,I,g,entry,gifts,keeps,1n+n,st,debit,sc,mid,bal,valid,handed_out)
        at(S,T,I,g,R,entry,gifts,keeps,moves,rest,mid,credit,entry(mid,credit,env,data),g(mid),env,data,mid,
          A.enter(S,T,I,g,R,entry,gifts,keeps,moves,n,mid,bal,env,data,fit,at_entry))
    case L.StaticEnter{+env,+data,+rest} F.Ask{+st,+q,k}:
      fit =>
        +n = depth(S,rest)
        +ro = L.readonly(env)
        +credit = N.U256.add_wrap(b,C.pay(ro))
        at_entry = handed(S,T,I,g,R,1n+n,s,b,e,d,a,key,st,q,k,h)
        at(S,T,I,g,R,entry,gifts,keeps,moves,rest,st,credit,entry(st,credit,ro,data),g(st),ro,data,st,
          A.enter(S,T,I,g,R,entry,gifts,keeps,moves,n,st,b,ro,data,fit,at_entry))
    case L.Here{} F.Stop{x}: Unit{}
    case L.Here{} F.Logged{l,k}: Unit{}
    case L.AfterLog{rest} F.Over{s,x}: Unit{}
    case L.AfterLog{rest} F.Stop{x}: Unit{}
    case L.AfterLog{rest} F.Yield{s,q,k}: Unit{}
    case L.AfterLog{rest} F.Ask{s,q,k}: Unit{}
    case L.Paid{sc,s,b,g,x,rest} F.Over{s,x}: Unit{}
    case L.Paid{sc,s,b,g,x,rest} F.Stop{x}: Unit{}
    case L.Paid{sc,s,b,g,x,rest} F.Logged{l,k}: Unit{}
    case L.Paid{sc,s,b,g,x,rest} F.Ask{s,q,k}: Unit{}
    case L.Refused{x,rest} F.Over{s,x}: Unit{}
    case L.Refused{x,rest} F.Stop{x}: Unit{}
    case L.Refused{x,rest} F.Logged{l,k}: Unit{}
    case L.Refused{x,rest} F.Ask{s,q,k}: Unit{}
    case L.Answered{r,rest} F.Over{s,x}: Unit{}
    case L.Answered{r,rest} F.Stop{x}: Unit{}
    case L.Answered{r,rest} F.Logged{l,k}: Unit{}
    case L.Answered{r,rest} F.Yield{s,q,k}: Unit{}
    case L.Fork{sc,s,b,e,d,rest} F.Over{s,x}: Unit{}
    case L.Fork{sc,s,b,e,d,rest} F.Stop{x}: Unit{}
    case L.Fork{sc,s,b,e,d,rest} F.Logged{l,k}: Unit{}
    case L.Fork{sc,s,b,e,d,rest} F.Ask{s,q,k}: Unit{}
    case L.StaticEnter{e,d,rest} F.Over{s,x}: Unit{}
    case L.StaticEnter{e,d,rest} F.Stop{x}: Unit{}
    case L.StaticEnter{e,d,rest} F.Logged{l,k}: Unit{}
    case L.StaticEnter{e,d,rest} F.Yield{s,q,k}: Unit{}
    case L.Here{} F.InspectCode{target,next}: Unit{}
    case L.AfterLog{rest} F.InspectCode{target,next}: Unit{}
    case L.Paid{sc,s,b,g,x,rest} F.InspectCode{target,next}: Unit{}
    case L.Refused{x,rest} F.InspectCode{target,next}: Unit{}
    case L.Answered{r,rest} F.InspectCode{target,next}: Unit{}
    case L.Fork{sc,s,b,e,d,rest} F.InspectCode{target,next}: Unit{}
    case L.StaticEnter{e,d,rest} F.InspectCode{target,next}: Unit{}
    case L.CheckedCode{+bit,+rest} F.InspectCode{target,k}:
      at(S,T,I,g,R,entry,gifts,keeps,moves,rest,s,b,k(bit),key,e,d,a,
        A.checked_code(S,T,I,g,R,depth(S,rest),s,b,e,d,a,key,target,k,bit,h))
    case L.CheckedCode{bit,rest} F.Over{st,data}: Unit{}
    case L.CheckedCode{bit,rest} F.Stop{data}: Unit{}
    case L.CheckedCode{bit,rest} F.Logged{log,next}: Unit{}
    case L.CheckedCode{bit,rest} F.Yield{st,q,k}: Unit{}
    case L.CheckedCode{bit,rest} F.Ask{st,q,k}: Unit{}

def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~R: M.Law(S),~entry: C.Entry(S),
      ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,g,entry),~moves: M.MoveRule(S,T,I,g,R,entry),
      ~clear: T,~empty: S,~init: C.Ctor(S),~initializes: C.InitRule(S,T,I,g,clear,empty,init),
      +ctor: C.Script<S>,+after: C.Script<S>,+pre: N.U256,+ce: C.Env,+args: F.Bytes,+mid: S,+mb: N.U256,+s: S,+b: N.U256,
      +e: C.Env,+d: F.Bytes,+p: L.Path<S>,+fits: N.U256.Fits(pre,C.pay(ce)),
      +created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(ce)),C.Frame{C.Tx.run(S,init(args),ce,empty,N.U256.add_wrap(pre,C.pay(ce)))},mid,mb),
      +intervening: C.Valid(S,entry,after,mid,mb,C.Batch{},s,b),+can_enter: N.U256.Fits(b,C.pay(e))) ->
      At(S,R,entry,p,N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d),e,d,s):
  +n = depth(S,p)
  +credit = N.U256.add_wrap(b,C.pay(e))
  initial = A.initial(S,T,I,g,entry,gifts,keeps,clear,empty,init,initializes,1n+1n+n,ctor,pre,ce,args,mid,mb,fits,created)
  later = A.later(S,T,I,g,entry,gifts,keeps,1n+n,mid,mb,after,s,b,intervening,initial)
  at(S,T,I,g,R,entry,gifts,keeps,moves,p,s,credit,entry(s,credit,e,d),g(s),e,d,s,
    A.enter(S,T,I,g,R,entry,gifts,keeps,moves,n,s,b,e,d,can_enter,later))
