import Base
import ./chain.bend as C
import ./trace.bend as F
import ./numbers.bend as N
import ./segments.bend as M

# A finite observation determines in advance how many independent proofs
# may be needed. Leaves are fresh affine values, including when A is Type.
def Copies(n: Nat,A: Type) -> Type:
  match n:
    case 0n: A
    case 1n++p: (Copies(p,A) & Copies(p,A))

def depth(-S: Data,p: M.Focus<S>) -> Nat:
  match p:
    case M.Later{done,mid,b,rest}: 1n+depth(S,rest)
    case M.Enter{e,d,rest}: 1n+depth(S,rest)
    case M.Log{rest}: 1n+depth(S,rest)
    case M.Below{rest}: 1n+depth(S,rest)
    case M.Resume{done,mid,b,g,d,rest}: 1n+depth(S,rest)
    case M.Failed{d,rest}: 1n+depth(S,rest)
    case M.CheckedCode{bit,rest}: 1n+depth(S,rest)
    case M.Reply{r,rest}: 1n+depth(S,rest)
    case other: 0n

# Replay a committed batch for each independently supplied invariant.
def later(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~entry: C.Entry(S),
    ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),
    n: Nat,+s: S,+b: N.U256,+done: C.Script<S>,+mid: S,+bal: N.U256,+valid: C.Valid(S,entry,done,s,b,C.Batch{},mid,bal),h: Copies(1n+n,I(s,b))) -> Copies(n,I(mid,bal)):
  match n:
    case 0n:
      (one,two) = h
      C.hand_back(S,T,I,tr,mid,bal,tr(s),I(mid,bal),C.sound(S,T,I,tr,entry,gifts,keeps,done,s,b,C.Batch{},tr(s),mid,bal,(one,{==}),valid),inv => same => inv)
    case 1n++p:
      (left,right) = h
      (later(S,T,I,tr,entry,gifts,keeps,p,s,b,done,mid,bal,valid,left),
       later(S,T,I,tr,entry,gifts,keeps,p,s,b,done,mid,bal,valid,right))

# Give each local rule its own live invariant.
def enter(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    ~entry: C.Entry(S),~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: M.MoveRule(S,T,I,tr,R,entry),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+fit: N.U256.Fits(b,C.pay(e)),h: Copies(1n+n,I(s,b))) -> Copies(n,M.Ready(S,T,I,tr,R,s,N.U256.add_wrap(b,C.pay(e)),C.Frame{entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)},tr(s),e,d,s)):
  match n:
    case 0n:
      (hi,hm) = h
      (keeps(s,b,e,d,fit,hi),moves(s,b,e,d,fit,hm))
    case 1n++p:
      (left,right) = h
      (enter(S,T,I,tr,R,entry,gifts,keeps,moves,p,s,b,e,d,fit,left),
       enter(S,T,I,tr,R,entry,gifts,keeps,moves,p,s,b,e,d,fit,right))

# The callee sees the state after the debit.
def below(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-t0: T,+st: S,+req: F.Request,-next: S -> N.U256 -> F.Reply -> F.Run<S>,+can: F.CanPay(req,b),h: Copies(1n+n,M.Ready(S,T,I,tr,R,s,b,C.Frame{F.Yield{st,req,next}},t0,e,d,a))) -> Copies(n,I(st,Word.sub(256n,b,F.Request.pay(req)))):
  match n:
    case 0n:
      (one,two) = h
      (k,m) = one
      (seen,resume,fail) = k
      seen(can)
    case 1n++p:
      (left,right) = h
      (below(S,T,I,tr,R,p,s,b,e,d,a,t0,st,req,next,can,left),
       below(S,T,I,tr,R,p,s,b,e,d,a,t0,st,req,next,can,right))

# Replay the nested derivation twice using copyable operational facts.
def resume(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    ~entry: C.Entry(S),~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: M.MoveRule(S,T,I,tr,R,entry),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-t0: T,+st: S,+req: F.Request,-next: S -> N.U256 -> F.Reply -> F.Run<S>,+done: C.Script<S>,+mid: S,+bal: N.U256,+gift: N.U256,+bytes: F.Bytes,+can: F.CanPay(req,b),+valid: C.Valid(S,entry,done,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},mid,bal),+fit: N.U256.Fits(bal,gift),h: Copies(1n+n,M.Ready(S,T,I,tr,R,s,b,C.Frame{F.Yield{st,req,next}},t0,e,d,a))) -> Copies(n,M.Ready(S,T,I,tr,R,mid,N.U256.add_wrap(bal,gift),C.Frame{next(mid,N.U256.add_wrap(bal,gift),F.Good{bytes})},t0,e,d,mid)):
  match n:
    case 0n:
      (one,two) = h
      (k1,m1) = one
      (seen1,rk,fk) = k1
      (ms,rm,fm) = m1
      (k2,m2) = two
      (seen2,rk2,fk2) = k2
      +debit = Word.sub(256n,b,F.Request.pay(req))
      +credit = N.U256.add_wrap(bal,gift)
      C.hand_back(S,T,I,tr,mid,bal,tr(st),M.Ready(S,T,I,tr,R,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},t0,e,d,mid),
        C.sound(S,T,I,tr,entry,gifts,keeps,done,st,debit,C.Batch{},tr(st),mid,bal,(seen1(can),{==}),valid),ik => sk =>
          C.hand_back(S,T,I,tr,mid,bal,tr(st),M.Ready(S,T,I,tr,R,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},t0,e,d,mid),
            C.sound(S,T,I,tr,entry,gifts,keeps,done,st,debit,C.Batch{},tr(st),mid,bal,(seen2(can),{==}),valid),im => sm =>
              (rk(can,mid,credit,gifts(mid,bal,gift,fit,ik),sk,bytes),rm(can,mid,credit,gifts(mid,bal,gift,fit,im),sm,bytes))))
    case 1n++p:
      (left,right) = h
      (resume(S,T,I,tr,R,entry,gifts,keeps,moves,p,s,b,e,d,a,t0,st,req,next,done,mid,bal,gift,bytes,can,valid,fit,left),
       resume(S,T,I,tr,R,entry,gifts,keeps,moves,p,s,b,e,d,a,t0,st,req,next,done,mid,bal,gift,bytes,can,valid,fit,right))

# A failed child resumes the original stretch.
def failed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-t0: T,+st: S,+req: F.Request,-next: S -> N.U256 -> F.Reply -> F.Run<S>,+bytes: F.Bytes,h: Copies(1n+n,M.Ready(S,T,I,tr,R,s,b,C.Frame{F.Yield{st,req,next}},t0,e,d,a))) -> Copies(n,M.Ready(S,T,I,tr,R,st,b,C.Frame{next(st,b,F.Bad{bytes})},t0,e,d,a)):
  match n:
    case 0n:
      (one,two) = h
      (k,m) = one
      (ks,rk,fk) = k
      (ms,rm,fm) = m
      (fk(bytes),fm(bytes))
    case 1n++p:
      (left,right) = h
      (failed(S,T,I,tr,R,p,s,b,e,d,a,t0,st,req,next,bytes,left),
       failed(S,T,I,tr,R,p,s,b,e,d,a,t0,st,req,next,bytes,right))

# A read-only reply resumes with the same account.
def answered(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-t0: T,+st: S,+q: F.Query,-next: S -> N.U256 -> F.Reply -> F.Run<S>,+reply: F.Reply,h: Copies(1n+n,M.Ready(S,T,I,tr,R,s,b,C.Frame{F.Ask{st,q,next}},t0,e,d,a))) -> Copies(n,M.Ready(S,T,I,tr,R,st,b,C.Frame{next(st,b,reply)},t0,e,d,st)):
  match n:
    case 0n:
      (one,two) = h
      (k,m) = one
      (ks,rk) = k
      (ms,rm) = m
      (rk(reply),rm(reply))
    case 1n++p:
      (left,right) = h
      (answered(S,T,I,tr,R,p,s,b,e,d,a,t0,st,q,next,reply,left),
       answered(S,T,I,tr,R,p,s,b,e,d,a,t0,st,q,next,reply,right))

def checked_code(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),
    n: Nat,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,+a: S,-t0: T,-target: F.Address,-next: Bool -> F.Run<S>,+bit: Bool,
    h: Copies(1n+n,M.Ready(S,T,I,tr,R,s,b,C.Frame{F.InspectCode{target,next}},t0,e,d,a))) -> Copies(n,M.Ready(S,T,I,tr,R,s,b,C.Frame{next(bit)},t0,e,d,a)):
  match n:
    case 0n:
      (one,two) = h
      M.checked_code(S,T,I,tr,R,s,b,e,d,a,t0,target,next,bit,one)
    case 1n++p:
      (left,right) = h
      (checked_code(S,T,I,tr,R,p,s,b,e,d,a,t0,target,next,bit,left),
       checked_code(S,T,I,tr,R,p,s,b,e,d,a,t0,target,next,bit,right))

# Replay the constructor for each required leaf. Only facts are copied.
def initial(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~entry: C.Entry(S),
    ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~clear: T,~empty: S,~init: C.Ctor(S),~initializes: C.InitRule(S,T,I,tr,clear,empty,init),
    n: Nat,+ctor: C.Script<S>,+pre: N.U256,+e: C.Env,+d: F.Bytes,+mid: S,+mb: N.U256,+fit: N.U256.Fits(pre,C.pay(e)),+created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(e)),C.Frame{C.Tx.run(S,init(d),e,empty,N.U256.add_wrap(pre,C.pay(e)))},mid,mb)) -> Copies(n,I(mid,mb)):
  match n:
    case 0n:
      C.hand_back(S,T,I,tr,mid,mb,clear,I(mid,mb),
        C.deployed(S,T,I,tr,entry,gifts,keeps,clear,empty,init,initializes,ctor,C.EndBatch{},pre,e,d,mid,mb,mid,mb,fit,created,({==},{==})),
        inv => same => inv)
    case 1n++p:
      (initial(S,T,I,tr,entry,gifts,keeps,clear,empty,init,initializes,p,ctor,pre,e,d,mid,mb,fit,created),
       initial(S,T,I,tr,entry,gifts,keeps,clear,empty,init,initializes,p,ctor,pre,e,d,mid,mb,fit,created))


# Consuming a bounded supply never duplicates an invariant or a continuation.
# Only the selected path is examined. Invalid focuses return Unit as in At.
def at(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: M.MoveRule(S,T,I,tr,R,entry),
       +p: M.Focus<S>,+s: S,+b: N.U256,job: C.Job<S>,-t0: T,+e: C.Env,+d: F.Bytes,+a: S,
       h: Copies(depth(S,p),M.Ready(S,T,I,tr,R,s,b,job,t0,e,d,a))) -> M.At(S,R,entry,p,s,b,job,e,d,a):
  match p job:
    case M.Later{+done,+mid,+bal,+rest} C.Batch{}:
      valid => at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,mid,bal,C.Batch{},tr(mid),e,d,a,
        later(S,T,I,tr,entry,gifts,keeps,depth(S,rest),s,b,done,mid,bal,valid,h))
    case M.Enter{+env,+bytes,+rest} C.Batch{}:
      fit =>
        +credit = N.U256.add_wrap(b,C.pay(env))
        at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,s,credit,C.Frame{entry(s,credit,env,bytes)},tr(s),env,bytes,s,
          enter(S,T,I,tr,R,entry,gifts,keeps,moves,depth(S,rest),s,b,env,bytes,fit,h))
    case M.End{} C.Frame{F.Over{st,bytes}}:
      (k,m) = h
      m
    case M.Log{+rest} C.Frame{F.Logged{log,next}}:
      (one,two) = h
      at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,s,b,C.Frame{next},t0,e,d,a,one)
    case M.Call{} C.Frame{F.Yield{st,req,next}}:
      (k,seen,resume,failed) = h
      seen
    case M.Below{+rest} C.Frame{F.Yield{+st,+req,next}}:
      can => at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,st,Word.sub(256n,b,F.Request.pay(req)),C.Batch{},tr(st),e,d,a,
        below(S,T,I,tr,R,depth(S,rest),s,b,e,d,a,t0,st,req,next,can,h))
    case M.Resume{+done,+mid,+bal,+gift,+bytes,+rest} C.Frame{F.Yield{+st,+req,next}}:
      can => valid => fit =>
        +credit = N.U256.add_wrap(bal,gift)
        at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,mid,credit,C.Frame{next(mid,credit,F.Good{bytes})},t0,e,d,mid,
          resume(S,T,I,tr,R,entry,gifts,keeps,moves,depth(S,rest),s,b,e,d,a,t0,st,req,next,done,mid,bal,gift,bytes,can,valid,fit,h))
    case M.Failed{+bytes,+rest} C.Frame{F.Yield{+st,+req,next}}:
      at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,st,b,C.Frame{next(st,b,F.Bad{bytes})},t0,e,d,a,
        failed(S,T,I,tr,R,depth(S,rest),s,b,e,d,a,t0,st,req,next,bytes,h))
    case M.Read{} C.Frame{F.Ask{st,q,next}}:
      (k,seen,resume) = h
      seen
    case M.Reply{+r,+rest} C.Frame{F.Ask{+st,+q,next}}:
      at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,st,b,C.Frame{next(st,b,r)},t0,e,d,st,
        answered(S,T,I,tr,R,depth(S,rest),s,b,e,d,a,t0,st,q,next,r,h))
    case M.Later{done,mid,bal,rest} C.Frame{tree}: Unit{}
    case M.Enter{env,data,rest} C.Frame{tree}: Unit{}
    case M.End{} C.Batch{}: Unit{}
    case M.End{} C.Frame{F.Stop{d}}: Unit{}
    case M.End{} C.Frame{F.Logged{log,next}}: Unit{}
    case M.End{} C.Frame{F.Yield{st,req,next}}: Unit{}
    case M.End{} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Log{rest} C.Batch{}: Unit{}
    case M.Log{rest} C.Frame{F.Over{st,d}}: Unit{}
    case M.Log{rest} C.Frame{F.Stop{d}}: Unit{}
    case M.Log{rest} C.Frame{F.Yield{st,req,next}}: Unit{}
    case M.Log{rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Call{} C.Batch{}: Unit{}
    case M.Call{} C.Frame{F.Over{st,d}}: Unit{}
    case M.Call{} C.Frame{F.Stop{d}}: Unit{}
    case M.Call{} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Call{} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Below{rest} C.Batch{}: Unit{}
    case M.Below{rest} C.Frame{F.Over{st,d}}: Unit{}
    case M.Below{rest} C.Frame{F.Stop{d}}: Unit{}
    case M.Below{rest} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Below{rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Batch{}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Over{st,d}}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Stop{d}}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Failed{bytes,rest} C.Batch{}: Unit{}
    case M.Failed{bytes,rest} C.Frame{F.Over{st,d}}: Unit{}
    case M.Failed{bytes,rest} C.Frame{F.Stop{d}}: Unit{}
    case M.Failed{bytes,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Failed{bytes,rest} C.Frame{F.Ask{st,q,next}}: Unit{}
    case M.Read{} C.Batch{}: Unit{}
    case M.Read{} C.Frame{F.Over{st,d}}: Unit{}
    case M.Read{} C.Frame{F.Stop{d}}: Unit{}
    case M.Read{} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Read{} C.Frame{F.Yield{st,req,next}}: Unit{}
    case M.Reply{r,rest} C.Batch{}: Unit{}
    case M.Reply{r,rest} C.Frame{F.Over{st,d}}: Unit{}
    case M.Reply{r,rest} C.Frame{F.Stop{d}}: Unit{}
    case M.Reply{r,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case M.Reply{r,rest} C.Frame{F.Yield{st,req,next}}: Unit{}
    case M.End{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Log{rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Call{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Below{rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Resume{done,mid,bal,gift,bytes,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Failed{bytes,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Read{} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.Reply{r,rest} C.Frame{F.InspectCode{target,next}}: Unit{}
    case M.CheckedCode{+bit,+rest} C.Frame{F.InspectCode{target,next}}:
      at(S,T,I,tr,R,entry,gifts,keeps,moves,rest,s,b,C.Frame{next(bit)},t0,e,d,a,
        checked_code(S,T,I,tr,R,depth(S,rest),s,b,e,d,a,t0,target,next,bit,h))
    case M.CheckedCode{bit,rest} C.Batch{}: Unit{}
    case M.CheckedCode{bit,rest} C.Frame{F.Over{st,data}}: Unit{}
    case M.CheckedCode{bit,rest} C.Frame{F.Stop{data}}: Unit{}
    case M.CheckedCode{bit,rest} C.Frame{F.Logged{log,next}}: Unit{}
    case M.CheckedCode{bit,rest} C.Frame{F.Yield{st,q,k}}: Unit{}
    case M.CheckedCode{bit,rest} C.Frame{F.Ask{st,q,k}}: Unit{}

def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~tr: S -> T,~R: M.Law(S),~entry: C.Entry(S),
       ~gifts: C.GiftRule(S,I),~keeps: C.StepRule(S,T,I,tr,entry),~moves: M.MoveRule(S,T,I,tr,R,entry),
       ~clear: T,~empty: S,~init: C.Ctor(S),~initializes: C.InitRule(S,T,I,tr,clear,empty,init),
       ctor: C.Script<S>,+p: M.Focus<S>,+pre: N.U256,+e: C.Env,+d: F.Bytes,+mid: S,+mb: N.U256,
       fit: N.U256.Fits(pre,C.pay(e)),
       created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(e)),C.Frame{C.Tx.run(S,init(d),e,empty,N.U256.add_wrap(pre,C.pay(e)))},mid,mb)) ->
       M.At(S,R,entry,p,mid,mb,C.Batch{},e,d,mid):
  at(S,T,I,tr,R,entry,gifts,keeps,moves,p,mid,mb,C.Batch{},clear,e,d,mid,
    initial(S,T,I,tr,entry,gifts,keeps,clear,empty,init,initializes,depth(S,p),ctor,pre,e,d,mid,mb,fit,created))
