import Base
import ./numbers.bend as N
import ./trace.bend as F
import ./chain.bend as C

# A focus selects one stretch of one particular frame. Enter changes the
# active context; a successful callback begins a new stretch at the returned
# account, while a failed payment rolls back into the same stretch.
type Focus<-S: Data> is Data:
  Later{done: C.Script<S>, mid: S, balance: N.U256, rest: Focus<S>}
  Enter{env: C.Env, bytes: F.Bytes, rest: Focus<S>}
  End{}
  Log{rest: Focus<S>}
  Call{}
  Below{rest: Focus<S>}
  Resume{done: C.Script<S>, mid: S, balance: N.U256, gift: N.U256, bytes: F.Bytes, rest: Focus<S>}
  Failed{bytes: F.Bytes, rest: Focus<S>}
  CheckedCode{present: Bool,rest: Focus<S>}
  Read{}
  Reply{r: F.Reply, rest: Focus<S>}

def Law(S: Data) -> Type: C.Env -> F.Bytes -> S -> S -> F.Out -> Type

# The conclusion for each possible focus. The arguments introduced along
# the walk are ordinary operational premises (C.Valid, fits, can pay).
def At_body(-S: Data,R: Law(S),-entry: C.Entry(S),p: Focus<S>,s: S,+b: N.U256,job: C.Job<S>,e: C.Env,d: F.Bytes,a: S) -> Type:
  match p job:
    case Later{done,+mid,+bal,rest} C.Batch{}:
      C.Valid_body(S,entry,done,s,b,C.Batch{},mid,bal) -> At_body(S,R,entry,rest,mid,bal,C.Batch{},e,d,a)
    case Enter{+env,+bytes,rest} C.Batch{}:
      N.U256.Fits(b,C.pay(env)) -> At_body(S,R,entry,rest,s,N.U256.add_wrap(b,C.pay(env)),C.Frame{entry(s,N.U256.add_wrap(b,C.pay(env)),env,bytes)},env,bytes,s)
    case CheckedCode{bit,rest} C.Frame{F.InspectCode{target,next}}: At_body(S,R,entry,rest,s,b,C.Frame{next(bit)},e,d,a)
    case End{} C.Frame{F.Over{st,bytes}}: R(e,d,a,st,F.Ended{})
    case Log{rest} C.Frame{F.Logged{log,next}}: At_body(S,R,entry,rest,s,b,C.Frame{next},e,d,a)
    case Call{} C.Frame{F.Yield{st,+req,next}}: F.CanPay(req,b) -> R(e,d,a,st,F.Called{req})
    case Below{rest} C.Frame{F.Yield{st,+req,next}}:
      F.CanPay(req,b) -> At_body(S,R,entry,rest,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},e,d,a)
    case Resume{done,+mid,+bal,+gift,bytes,rest} C.Frame{F.Yield{st,+req,next}}:
      F.CanPay(req,b) -> C.Valid_body(S,entry,done,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},mid,bal) ->
      N.U256.Fits(bal,gift) -> At_body(S,R,entry,rest,mid,N.U256.add_wrap(bal,gift),C.Frame{next(mid,N.U256.add_wrap(bal,gift),F.Good{bytes})},e,d,mid)
    case Failed{+bytes,rest} C.Frame{F.Yield{+st,req,next}}: At_body(S,R,entry,rest,st,b,C.Frame{next(st,b,F.Bad{bytes})},e,d,a)
    case Read{} C.Frame{F.Ask{st,q,next}}: R(e,d,a,st,F.Asked{q})
    case Reply{+r,rest} C.Frame{F.Ask{+st,q,next}}: At_body(S,R,entry,rest,st,b,C.Frame{next(st,b,r)},e,d,st)
    case any work: Unit

def At(~S: Data,~R: Law(S),~entry: C.Entry(S),p: Focus<S>,s: S,+b: N.U256,job: C.Job<S>,e: C.Env,d: F.Bytes,a: S) -> Type:
  At_body(S,R,entry,p,s,b,job,e,d,a)

def MoveRule_body(-S: Data,-T: Data,-I: S -> N.U256 -> Type,-tr: S -> T,-R: Law(S),-entry: C.Entry(S)) -> Type:
  @s: S -> @b: N.U256 -> @e: C.Env -> @d: F.Bytes -> N.U256.Fits(b,C.pay(e)) -> I(s,b) ->
  F.Moves(S,T,I,tr,R(e,d),s,N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d))

def MoveRule(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: Law(S),~entry: C.Entry(S)) -> Type:
  MoveRule_body(S,T,I,tr,R,entry)

def Ready_body(-S: Data,-T: Data,I: S -> N.U256 -> Type,-tr: S -> T,-R: Law(S),s: S,b: N.U256,job: C.Job<S>,t0: T,e: C.Env,d: F.Bytes,a: S) -> Type:
  match job:
    case C.Batch{}: I(s,b)
    case C.Frame{tree}: (F.Keeps(S,T,I,tr,t0,b,tree) & F.Moves(S,T,I,tr,R(e,d),a,b,tree))

def Ready(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: Law(S),s: S,b: N.U256,job: C.Job<S>,t0: T,e: C.Env,d: F.Bytes,a: S) -> Type:
  Ready_body(S,T,I,tr,R,s,b,job,t0,e,d,a)

def use_pair(-A: Type,-P: Type,h: A & A,f: A -> A -> P) -> P:
  (x,y) = h
  f(x,y)

def checked_code(-S: Data,-T: Data,-I: S -> N.U256 -> Type,-tr: S -> T,-R: Law(S),
    -s: S,-b: N.U256,-e: C.Env,-d: F.Bytes,-a: S,-t0: T,-target: F.Address,-next: Bool -> F.Run<S>,+bit: Bool,
    h: Ready_body(S,T,I,tr,R,s,b,C.Frame{F.InspectCode{target,next}},t0,e,d,a)) -> Ready_body(S,T,I,tr,R,s,b,C.Frame{next(bit)},t0,e,d,a):
  (keep,move) = h
  (F.on_code(x => F.Keeps(S,T,I,tr,t0,b,next(x)),keep,bit),F.on_code(x => F.Moves(S,T,I,tr,R(e,d),a,b,next(x)),move,bit))

def at(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: MoveRule(S,T,I,tr,R,entry),
       ~share: @s: S -> @b: N.U256 -> I(s,b) -> (I(s,b) & I(s,b)),
       p: Focus<S>,+s: S,+b: N.U256,job: C.Job<S>,-t0: T,+e: C.Env,+d: F.Bytes,+a: S,
       h: Ready(S,T,I,tr,R,s,b,job,t0,e,d,a)) -> At(S,R,entry,p,s,b,job,e,d,a):
  match p job:
    case Later{done,+mid,+bal,rest} C.Batch{}:
      valid =>
        C.hand_back(S,T,I,tr,mid,bal,tr(s),At(S,R,entry,rest,mid,bal,C.Batch{},e,d,a),
          C.sound(S,T,I,tr,entry,gifts,keeps,done,s,b,C.Batch{},tr(s),mid,bal,(h,{==}),valid),
          inv => same => at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,mid,bal,C.Batch{},tr(mid),e,d,a,inv))
    case Enter{+env,+bytes,rest} C.Batch{}:
      +fit =>
        +credit = N.U256.add_wrap(b,C.pay(env))
        use_pair(I(s,b),At(S,R,entry,rest,s,credit,C.Frame{entry(s,credit,env,bytes)},env,bytes,s),share(s,b,h),hi => hm =>
          at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,s,credit,C.Frame{entry(s,credit,env,bytes)},tr(s),env,bytes,s,
            (keeps(s,b,env,bytes,fit,hi),moves(s,b,env,bytes,fit,hm))))
    case End{} C.Frame{F.Over{st,bytes}}:
      (k,m) = h
      m
    case Log{rest} C.Frame{F.Logged{log,next}}:
      at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,s,b,C.Frame{next},t0,e,d,a,h)
    case Call{} C.Frame{F.Yield{st,req,next}}:
      (k,seen,resume,failed) = h
      seen
    case Below{rest} C.Frame{F.Yield{+st,+req,next}}:
      (k,m) = h
      (seen,resume,failed) = k
      can => at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},tr(st),e,d,a,seen(can))
    case Resume{done,+mid,+bal,+gift,+bytes,rest} C.Frame{F.Yield{+st,+req,next}}:
      (k,m) = h
      (seen,rk,fk) = k
      (ms,rm,fm) = m
      +can => valid => fit =>
        +credit = N.U256.add_wrap(bal,gift)
        C.hand_back(S,T,I,tr,mid,bal,tr(st),At(S,R,entry,rest,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},e,d,mid),
          C.sound(S,T,I,tr,entry,gifts,keeps,done,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},tr(st),mid,bal,(seen(can),{==}),valid),
          returned => +same =>
            use_pair(I(mid,credit),At(S,R,entry,rest,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},e,d,mid),
              share(mid,credit,gifts(mid,bal,gift,fit,returned)),hi => hm =>
              at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},t0,e,d,mid,
                (rk(can,mid,credit,hi,same,bytes),rm(can,mid,credit,hm,same,bytes)))))
    case Failed{+bytes,rest} C.Frame{F.Yield{+st,req,next}}:
      (k,m) = h
      (ks,rk,fk) = k
      (ms,rm,fm) = m
      at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,st,b,C.Frame{next(st,b,F.Bad{bytes})},t0,e,d,a,(fk(bytes),fm(bytes)))
    case Read{} C.Frame{F.Ask{st,q,next}}:
      (k,seen,resume) = h
      seen
    case Reply{+r,rest} C.Frame{F.Ask{+st,q,next}}:
      (k,m) = h
      (ks,rk) = k
      (ms,rm) = m
      at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,st,b,C.Frame{next(st,b,r)},t0,e,d,st,(rk(r),rm(r)))
    case Later{done,mid,bal,rest} C.Frame{tree}: Unit{}
    case Enter{env,data,rest} C.Frame{tree}: Unit{}
    case End{} C.Batch{}: Unit{}
    case End{} C.Frame{F.Stop{d}}: Unit{}
    case End{} C.Frame{F.Logged{log,next}}: Unit{}
    case End{} C.Frame{F.Yield{st,req,next}}: Unit{}
    case End{} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Log{rest} C.Batch{}: Unit{}
    case Log{rest} C.Frame{F.Over{st,d}}: Unit{}
    case Log{rest} C.Frame{F.Stop{d}}: Unit{}
    case Log{rest} C.Frame{F.Yield{st,req,next}}: Unit{}
    case Log{rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Call{} C.Batch{}: Unit{}
    case Call{} C.Frame{F.Over{st,d}}: Unit{}
    case Call{} C.Frame{F.Stop{d}}: Unit{}
    case Call{} C.Frame{F.Logged{log,next}}: Unit{}
    case Call{} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Below{rest} C.Batch{}: Unit{}
    case Below{rest} C.Frame{F.Over{st,d}}: Unit{}
    case Below{rest} C.Frame{F.Stop{d}}: Unit{}
    case Below{rest} C.Frame{F.Logged{log,next}}: Unit{}
    case Below{rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Batch{}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Over{st,d}}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Stop{d}}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Failed{bytes,rest} C.Batch{}: Unit{}
    case Failed{bytes,rest} C.Frame{F.Over{st,d}}: Unit{}
    case Failed{bytes,rest} C.Frame{F.Stop{d}}: Unit{}
    case Failed{bytes,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case Failed{bytes,rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case Read{} C.Batch{}: Unit{}
    case Read{} C.Frame{F.Over{st,d}}: Unit{}
    case Read{} C.Frame{F.Stop{d}}: Unit{}
    case Read{} C.Frame{F.Logged{log,next}}: Unit{}
    case Read{} C.Frame{F.Yield{st,req,next}}: Unit{}
    case Reply{r,rest} C.Batch{}: Unit{}
    case Reply{r,rest} C.Frame{F.Over{st,d}}: Unit{}
    case Reply{r,rest} C.Frame{F.Stop{d}}: Unit{}
    case Reply{r,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case Reply{r,rest} C.Frame{F.Yield{st,req,next}}: Unit{}
    case End{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Log{rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Call{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Below{rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Failed{bytes,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Read{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case Reply{r,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case CheckedCode{+bit,rest} C.Frame{F.InspectCode{target,next}}:
      at(S,T,I,tr,R,entry,gifts,keeps,moves,share,rest,s,b,C.Frame{next(bit)},t0,e,d,a,
        checked_code(S,T,I,tr,R,s,b,e,d,a,t0,target,next,bit,h))
    case CheckedCode{bit,rest} C.Batch{}: Unit{}
    case CheckedCode{bit,rest} C.Frame{F.Over{st,data}}: Unit{}
    case CheckedCode{bit,rest} C.Frame{F.Stop{data}}: Unit{}
    case CheckedCode{bit,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case CheckedCode{bit,rest} C.Frame{F.Yield{st,q,k}}: Unit{}
    case CheckedCode{bit,rest} C.Frame{F.Ask{st,q,k}}: Unit{}

# Constructor arguments seed the dummy context at Batch. The first Enter
# supplies the actual frame environment, calldata, and starting state.
def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: MoveRule(S,T,I,tr,R,entry),
       ~share: @s: S -> @b: N.U256 -> I(s,b) -> (I(s,b) & I(s,b)),
       ~clear: T,~empty: S,~init: C.Ctor(S),~initializes: C.InitRule(S,T,I,tr,clear,empty,init),
       ctor: C.Script<S>,p: Focus<S>,+pre: N.U256,+e: C.Env,+args: F.Bytes,+mid: S,+mb: N.U256,
       fits: N.U256.Fits(pre,C.pay(e)),
       created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(e)),C.Frame{C.Tx.run(S,init(args),e,empty,N.U256.add_wrap(pre,C.pay(e)))},mid,mb)) ->
       At(S,R,entry,p,mid,mb,C.Batch{},e,args,mid):
  C.hand_back(S,T,I,tr,mid,mb,clear,At(S,R,entry,p,mid,mb,C.Batch{},e,args,mid),
    C.deployed(S,T,I,tr,entry,gifts,keeps,clear,empty,init,initializes,ctor,C.EndBatch{},pre,e,args,mid,mb,mid,mb,fits,created,({==},{==})),
    h => same => at(S,T,I,tr,R,entry,gifts,keeps,moves,share,p,mid,mb,C.Batch{},clear,e,args,mid,h))
