import Base
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/reply_bounds.bend as B
import ../certificate/uniform.bend as U
import ../../base/stretch.bend as L
import ./guarded-pair.bend as G
import ./premises.bend as P
import ../../base/deep_observations.bend as O

def initial(c: L.Span<G.Pool>) -> G.Mark:
  match c:
    case L.Span{e,d,s,f,start,b,h,logs}: G.mark(s)
def protected(m: G.Mark,s: G.Pool) -> Type:
  match m:
    case G.Open{}: Unit
    case G.Held{r}: {G.mark(s) == G.Held{r} : G.Mark}
def check(end: L.End<G.Pool>,m: G.Mark) -> Type:
  match end:
    case L.Returned{s,d}: (G.healthy(s) & protected(m,s))
    case L.Issued{s,edge}: protected(m,s)
    case L.Reverted{err}: Unit
def property(c: L.Span<G.Pool>,end: L.End<G.Pool>) -> Type: check(end,initial(c))
def Good(t: F.Run<G.Pool>,c: L.Span<G.Pool>,b: N.U256) -> Type:
  L.Local(G.Pool,G.Mark,G.inv,G.mark,property,t,c,b)

def bounded(ok: Bool,r: F.Reply,k: F.Reply -> F.Run<G.Pool>,c: L.Span<G.Pool>,b: N.U256,
            h: Good(k(r),c,b)) -> Good(B.choose(G.Pool,ok,r,k),c,b):
  match ok:
    case True{}: h
    case False{}: Unit{}

def local(+s: G.Pool,ro: Bool,+b: N.U256,+e: C.Env,+d: F.Bytes,h: G.healthy(s)) ->
    Good(G.work(s,ro,False{},b,G.done),L.open(G.Pool,e,d,s,b),b):
  match s ro:
    case G.Free{r} True{}: Unit{}
    case G.Free{+r} False{}:
      +c = L.open(G.Pool,e,d,G.Free{r},b)
      (Unit{},can => Unit{},
       can => +back => +bal => inv => same => +d =>
         bounded(B.acceptable(B.limit(),F.Good{d}),F.Good{d},v => G.finish(r,back,bal,v,G.done),
           L.resume(G.Pool,c,G.Busy{r},L.Call{F.Request{Word.zero(160n),Word.zero(256n),Nil{}}},F.Good{d},back,bal),bal,(G.saved(back,r,same),Unit{})),
       +d => bounded(B.acceptable(B.limit(),F.Bad{d}),F.Bad{d},v => G.finish(r,G.Busy{r},b,v,G.done),
           L.resume(G.Pool,c,G.Busy{r},L.Call{F.Request{Word.zero(160n),Word.zero(256n),Nil{}}},F.Bad{d},G.Busy{r},b),b,Unit{}))
    case G.Busy{r} True{}: (Unit{},{==})
    case G.Busy{r} False{}: (Unit{},{==})
    case G.Settled{x,y} static: (h,Unit{})

def local_step(+s: G.Pool,+b: N.U256,+e: C.Env,+d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: G.inv(s,b)) ->
    Good(G.entry(s,N.U256.add_wrap(b,C.pay(e)),e,d),L.open(G.Pool,e,d,s,N.U256.add_wrap(b,C.pay(e))),N.U256.add_wrap(b,C.pay(e))):
  local(s,U.static(e),N.U256.add_wrap(b,C.pay(e)),e,d,h)
def rule(s: G.Pool,b: N.U256,e: C.Env,d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: G.inv(s,b)) ->
    Good(G.entry(s,N.U256.add_wrap(b,C.pay(e)),e,d),L.open(G.Pool,e,d,s,N.U256.add_wrap(b,C.pay(e))),N.U256.add_wrap(b,C.pay(e))):
  local_step(s,b,e,d,fit,h)

def every(p: L.Path<G.Pool>,+s: G.Pool,+b: N.U256,+e: C.Env,+d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: G.healthy(s)) ->
    L.At(G.Pool,property,G.entry,p,L.open(G.Pool,e,d,s,N.U256.add_wrap(b,C.pay(e))),N.U256.add_wrap(b,C.pay(e)),G.entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  +credit = N.U256.add_wrap(b,C.pay(e))
  L.at(G.Pool,G.Mark,G.inv,G.mark,property,G.entry,G.gifts,G.entry_keeps,rule,p,
    L.open(G.Pool,e,d,s,credit),credit,G.entry(s,credit,e,d),rule(s,b,e,d,fit,h))

# A reentrant frame can restore the right mark on return yet expose a
# different reserve to a second callback. The boundary claim rejects it.
def leaks() -> F.Run<G.Pool>:
  F.Yield{G.Busy{False{}},F.Request{Word.zero(160n),Word.zero(256n),Nil{}},
    back => funds => reply => F.Over{G.Busy{True{}},Nil{}}}
def rejects_temporary_change(e: C.Env,d: F.Bytes,b: N.U256,h: Good(leaks(),L.open(G.Pool,e,d,G.Busy{True{}},b),b)) -> Empty:
  (boundary,rest) = h
  G.contradict((Unit{},boundary))

# Independent review tried to deduce equality of two unlocked reserves
# from equality of the guard, and to turn a refused reply into a return.
def free_does_not_freeze(claim: {G.mark(G.Free{False{}}) == G.mark(G.Free{True{}}) : G.Mark} ->
                                  {False{} == True{} : Bool}) -> Empty:
  P.incompatible(Equal.sym(Bool,False{},True{},claim({==})))
def is_stop(t: F.Run<G.Pool>) -> Bool:
  match t:
    case F.Stop{err}: True{}
    case other: False{}
def no_commit_on_bad(claim:
    {B.deliver(G.Pool,B.limit(),F.Bad{Nil{}},r => G.finish(True{},G.Free{False{}},Word.zero(256n),r,G.done))
      == F.Over{G.Settled{True{},False{}},Nil{}} : F.Run<G.Pool>}) -> Empty:
  P.incompatible(Equal.cong(F.Run<G.Pool>,Bool,is_stop,
    B.deliver(G.Pool,B.limit(),F.Bad{Nil{}},r => G.finish(True{},G.Free{False{}},Word.zero(256n),r,G.done)),
    F.Over{G.Settled{True{},False{}},Nil{}},claim))


def every_observation(p: O.Point<G.Pool>,+s: G.Pool,+b: N.U256,-t: G.Pool,-v: N.U256,h: G.inv(s,b),
                      loc: O.Located(G.Pool,G.entry,p,s,b,C.Batch{},t,v)) -> G.inv(t,v):
  O.every(G.Pool,G.Mark,G.inv,G.mark,G.entry,G.gifts,G.entry_keeps,p,s,b,C.Batch{},G.mark(s),t,v,(h,{==}),loc)
