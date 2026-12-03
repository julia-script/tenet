import Base
import ./numbers.bend as N
import ./trace.bend as F
import ./chain.bend as C

# Choose any observation along a finite prefix, including execution inside
# a call which later reverts. No suffix or successful top-level commit is
# required. A completed batch used to advance the prefix uses C.Valid.
type Point<-S: Data> is Data:
  Between{}
  After{done: C.Script<S>, mid: S, bal: N.U256, rest: Point<S>}
  Enter{env: C.Env, input: F.Bytes, rest: Point<S>}
  AtReturn{}
  AfterLog{rest: Point<S>}
  InsideCall{rest: Point<S>}
  AfterCall{inner: C.Script<S>, mid: S, bal: N.U256, gift: N.U256, data: F.Bytes, rest: Point<S>}
  AfterFailure{bytes: F.Bytes, rest: Point<S>}
  CheckedCode{present: Bool,rest: Point<S>}
  AtRead{}
  AfterRead{reply: F.Reply, rest: Point<S>}

# A successful payment is already debited at the beginning of InsideCall.
# Between selects this state itself. Descend further to select a nested
# invocation. AtRead selects the exact account shown to a static callee.
def Located_body(-S: Data, -entry: C.Entry(S), p: Point<S>, s: S, +b: N.U256, job: C.Job<S>, t: S, v: N.U256) -> Type:
  match p job:
    case Between{} C.Batch{}: C.Ends(S,s,b,t,v)
    case After{done,+mid,+bal,rest} C.Batch{}:
      (C.Valid_body(S,entry,done,s,b,C.Batch{},mid,bal) & Located_body(S,entry,rest,mid,bal,C.Batch{},t,v))
    case Enter{+env,data,rest} C.Batch{}:
      (N.U256.Fits(b,C.pay(env)) & Located_body(S,entry,rest,s,N.U256.add_wrap(b,C.pay(env)),C.Frame{entry(s,N.U256.add_wrap(b,C.pay(env)),env,data)},t,v))
    case AtReturn{} C.Frame{F.Over{state,bytes}}: C.Ends(S,state,b,t,v)
    case AfterLog{rest} C.Frame{F.Logged{log,next}}: Located_body(S,entry,rest,s,b,C.Frame{next},t,v)
    case InsideCall{rest} C.Frame{F.Yield{st,+req,next}}:
      (F.CanPay(req,b) & Located_body(S,entry,rest,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},t,v))
    case AfterCall{inner,+mid,+bal,+gift,data,rest} C.Frame{F.Yield{st,+req,next}}:
      (F.CanPay(req,b)
       & (C.Valid_body(S,entry,inner,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},mid,bal)
       & (N.U256.Fits(bal,gift) & Located_body(S,entry,rest,mid,N.U256.add_wrap(bal,gift),C.Frame{next(mid,N.U256.add_wrap(bal,gift),F.Good{data})},t,v))))
    case AfterFailure{bytes,rest} C.Frame{F.Yield{+st,req,next}}: Located_body(S,entry,rest,st,b,C.Frame{next(st,b,F.Bad{bytes})},t,v)
    case CheckedCode{bit,rest} C.Frame{F.InspectCode{target,next}}: Located_body(S,entry,rest,s,b,C.Frame{next(bit)},t,v)
    case AtRead{} C.Frame{F.Ask{st,query,next}}: C.Ends(S,st,b,t,v)
    case AfterRead{r,rest} C.Frame{F.Ask{+st,query,next}}: Located_body(S,entry,rest,st,b,C.Frame{next(st,b,r)},t,v)
    case any work: Empty

def Located(~S: Data, ~entry: C.Entry(S), p: Point<S>, s: S, +b: N.U256, job: C.Job<S>, t: S, v: N.U256) -> Type:
  Located_body(S,entry,p,s,b,job,t,v)

def move_inv(-S: Data,-I: S -> N.U256 -> Type,-s: S,-b: N.U256,-t: S,-v: N.U256,h: I(s,b),ends: C.Ends(S,s,b,t,v)) -> I(t,v):
  (es,eb) = ends
  %es : I(_,v)
  %eb : I(s,_)
  h

def every(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~entry: C.Entry(S),
          ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,tr,entry),
          p: Point<S>,+s: S,+b: N.U256,job: C.Job<S>,-t0: T,-t: S,-v: N.U256,
          h: C.Pre(S,T,I,tr,t0,s,b,job),ok: Located(S,entry,p,s,b,job,t,v)) -> I(t,v):
  match p job:
    case Between{} C.Batch{}:
      (inv, same) = h
      move_inv(S,I,s,b,t,v,inv,ok)
    case After{done,+mid,+bal,rest} C.Batch{}:
      (batch, tail) = ok
      every(S,T,I,tr,entry,gifts,steps,rest,mid,bal,C.Batch{},t0,t,v,
        C.sound(S,T,I,tr,entry,gifts,steps,done,s,b,C.Batch{},t0,mid,bal,h,batch),tail)
    case Enter{+env,+data,rest} C.Batch{}:
      (inv,same) = h
      (fits,tail) = ok
      +credit = N.U256.add_wrap(b,C.pay(env))
      every(S,T,I,tr,entry,gifts,steps,rest,s,credit,C.Frame{entry(s,credit,env,data)},tr(s),t,v,steps(s,b,env,data,fits,inv),tail)
    case AtReturn{} C.Frame{F.Over{state,data}}:
      (inv,same) = h
      move_inv(S,I,state,b,t,v,inv,ok)
    case AfterLog{rest} C.Frame{F.Logged{log,next}}:
      every(S,T,I,tr,entry,gifts,steps,rest,s,b,C.Frame{next},t0,t,v,h,ok)
    case InsideCall{rest} C.Frame{F.Yield{+st,+req,next}}:
      (seen,resume,failed) = h
      (can,tail) = ok
      every(S,T,I,tr,entry,gifts,steps,rest,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},tr(st),t,v,(seen(can),{==}),tail)
    case AfterCall{inner,+mid,+bal,+gift,+data,rest} C.Frame{F.Yield{+st,+req,next}}:
      (seen,resume,failed) = h
      (+can,inside,fits,tail) = ok
      +credit = N.U256.add_wrap(bal,gift)
      back = C.sound(S,T,I,tr,entry,gifts,steps,inner,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},tr(st),mid,bal,(seen(can),{==}),inside)
      every(S,T,I,tr,entry,gifts,steps,rest,mid,credit,C.Frame{next(mid,credit,F.Good{data})},t0,t,v,
        C.hand_back(S,T,I,tr,mid,bal,tr(st),F.Keeps(S,T,I,tr,t0,credit,next(mid,credit,F.Good{data})),back,
          returned => same => resume(can,mid,credit,gifts(mid,bal,gift,fits,returned),same,data)),tail)
    case AfterFailure{+bytes,rest} C.Frame{F.Yield{+st,req,next}}:
      (seen,resume,failed) = h
      every(S,T,I,tr,entry,gifts,steps,rest,st,b,C.Frame{next(st,b,F.Bad{bytes})},t0,t,v,failed(bytes),ok)
    case AtRead{} C.Frame{F.Ask{st,query,next}}:
      (seen,resume) = h
      move_inv(S,I,st,b,t,v,seen,ok)
    case AfterRead{+r,rest} C.Frame{F.Ask{+st,query,next}}:
      (seen,resume) = h
      every(S,T,I,tr,entry,gifts,steps,rest,st,b,C.Frame{next(st,b,r)},t0,t,v,resume(r),ok)
    case Between{} C.Frame{tree}: C.absurd(I(t,v),ok)
    case After{done,mid,bal,rest} C.Frame{tree}: C.absurd(I(t,v),ok)
    case Enter{env,input,rest} C.Frame{tree}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Batch{}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Frame{F.Yield{st,req,next}}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Frame{F.Ask{st,q,next}}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Batch{}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Frame{F.Yield{st,req,next}}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Frame{F.Ask{st,q,next}}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Batch{}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Frame{F.Ask{st,q,next}}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Batch{}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Frame{F.Ask{st,q,next}}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Batch{}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Frame{F.Ask{st,q,next}}: C.absurd(I(t,v),ok)
    case AtRead{} C.Batch{}: C.absurd(I(t,v),ok)
    case AtRead{} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case AtRead{} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AtRead{} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case AtRead{} C.Frame{F.Yield{st,req,next}}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Batch{}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Frame{F.Over{st,d}}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Frame{F.Stop{d}}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Frame{F.Yield{st,req,next}}: C.absurd(I(t,v),ok)
    case AtReturn{} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case AfterLog{rest} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case InsideCall{rest} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case AfterCall{inner,mid,bal,gift,data,rest} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case AfterFailure{b,rest} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case AtRead{} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case AfterRead{r,rest} C.Frame{F.InspectCode{target,next}}: C.absurd(I(t,v),ok)
    case CheckedCode{+bit,rest} C.Frame{F.InspectCode{target,next}}:
      every(S,T,I,tr,entry,gifts,steps,rest,s,b,C.Frame{next(bit)},t0,t,v,
        F.on_code(x => F.Keeps(S,T,I,tr,t0,b,next(x)),h,bit),ok)
    case CheckedCode{bit,rest} C.Batch{}: C.absurd(I(t,v),ok)
    case CheckedCode{bit,rest} C.Frame{F.Over{st,data}}: C.absurd(I(t,v),ok)
    case CheckedCode{bit,rest} C.Frame{F.Stop{data}}: C.absurd(I(t,v),ok)
    case CheckedCode{bit,rest} C.Frame{F.Logged{log,next}}: C.absurd(I(t,v),ok)
    case CheckedCode{bit,rest} C.Frame{F.Yield{st,q,k}}: C.absurd(I(t,v),ok)
    case CheckedCode{bit,rest} C.Frame{F.Ask{st,q,k}}: C.absurd(I(t,v),ok)

def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~entry: C.Entry(S),
             ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,tr,entry),~clear: T,~empty: S,
             ~init: C.Ctor(S),~initializes: C.InitRule(S,T,I,tr,clear,empty,init),
             ctor: C.Script<S>,p: Point<S>,+pre: N.U256,+env: C.Env,+args: F.Bytes,+mid: S,+mb: N.U256,-t: S,-v: N.U256,
             fits: N.U256.Fits(pre,C.pay(env)),
             created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(env)),C.Frame{C.Tx.run(S,init(args),env,empty,N.U256.add_wrap(pre,C.pay(env)))},mid,mb),
             observed: Located(S,entry,p,mid,mb,C.Batch{},t,v)) -> I(t,v):
  every(S,T,I,tr,entry,gifts,steps,p,mid,mb,C.Batch{},clear,t,v,
    C.deployed(S,T,I,tr,entry,gifts,steps,clear,empty,init,initializes,ctor,C.EndBatch{},pre,env,args,mid,mb,mid,mb,fits,created,({==},{==})),observed)
