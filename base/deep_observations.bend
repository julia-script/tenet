import Base
import ./trace.bend as F
import ./chain.bend as C
import ./numbers.bend as N
import ./observations.bend as O
import ./stretch.bend as L

# Reuse all existing observation prefixes. A deeper static observation
# must actually end at an Ask before it may enter the nested read-only
# frame. Mere equality with some observed account would not prove that.
def at_read(-S: Data,p: O.Point<S>) -> Type:
  match p:
    case O.AtRead{}: Unit
    case O.After{sc,s,b,rest}: at_read(S,rest)
    case O.Enter{e,d,rest}: at_read(S,rest)
    case O.AfterLog{rest}: at_read(S,rest)
    case O.InsideCall{rest}: at_read(S,rest)
    case O.AfterCall{sc,s,b,g,d,rest}: at_read(S,rest)
    case O.AfterFailure{d,rest}: at_read(S,rest)
    case O.AfterRead{r,rest}: at_read(S,rest)
    case O.CheckedCode{present,rest}: at_read(S,rest)
    case other: Empty

type Point<-S: Data> is Data:
  Original{p: O.Point<S>}
  InsideRead{p: O.Point<S>,handed: S,balance: N.U256,env: C.Env,data: F.Bytes,rest: Point<S>}
def Located(-S: Data,-entry: C.Entry(S),p: Point<S>,s: S,+b: N.U256,job: C.Job<S>,t: S,v: N.U256) -> Type:
  match p:
    case Original{old}: O.Located_body(S,entry,old,s,b,job,t,v)
    case InsideRead{+old,+mid,+bal,+e,+d,rest}:
      (at_read(S,old) & (O.Located_body(S,entry,old,s,b,job,mid,bal) &
       (N.U256.Fits(bal,C.pay(L.readonly(e))) & Located(S,entry,rest,mid,N.U256.add_wrap(bal,C.pay(L.readonly(e))),
        C.Frame{entry(mid,N.U256.add_wrap(bal,C.pay(L.readonly(e))),L.readonly(e),d)},t,v))))
def every(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~entry: C.Entry(S),
          ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,g,entry),p: Point<S>,+s: S,+b: N.U256,job: C.Job<S>,-key: T,-t: S,-v: N.U256,
          h: C.Pre(S,T,I,g,key,s,b,job),loc: Located(S,entry,p,s,b,job,t,v)) -> I(t,v):
  match p:
    case Original{old}: O.every(S,T,I,g,entry,gifts,steps,old,s,b,job,key,t,v,h,loc)
    case InsideRead{+old,+mid,+bal,+e,+d,rest}:
      (is_read,observed,fit,tail) = loc
      at_boundary = O.every(S,T,I,g,entry,gifts,steps,old,s,b,job,key,mid,bal,h,observed)
      +env = L.readonly(e)
      +credit = N.U256.add_wrap(bal,C.pay(env))
      every(S,T,I,g,entry,gifts,steps,rest,mid,credit,C.Frame{entry(mid,credit,env,d)},g(mid),t,v,steps(mid,bal,env,d,fit,at_boundary),tail)

def deployed(~S: Data,~T: Data,~I: S -> N.U256 -> Type,~g: S -> T,~entry: C.Entry(S),
          ~gifts: C.GiftRule(S,I),~steps: C.StepRule(S,T,I,g,entry),
          ~clear: T,~empty: S,~init: C.Ctor(S),~init_rule: C.InitRule(S,T,I,g,clear,empty,init),
          ctor: C.Script<S>,p: Point<S>,+pre: N.U256,+env: C.Env,+data: F.Bytes,+mid: S,+bal: N.U256,-t: S,-v: N.U256,
          fit: N.U256.Fits(pre,C.pay(env)),
          created: C.Valid(S,entry,ctor,empty,N.U256.add_wrap(pre,C.pay(env)),C.Frame{C.Tx.run(S,init(data),env,empty,N.U256.add_wrap(pre,C.pay(env)))},mid,bal),
          loc: Located(S,entry,p,mid,bal,C.Batch{},t,v)) -> I(t,v):
  every(S,T,I,g,entry,gifts,steps,p,mid,bal,C.Batch{},clear,t,v,
    C.deployed(S,T,I,g,entry,gifts,steps,clear,empty,init,init_rule,ctor,C.EndBatch{},pre,env,data,mid,bal,mid,bal,fit,created,({==},{==})),loc)
