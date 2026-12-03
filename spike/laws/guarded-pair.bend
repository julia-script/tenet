import Base
import ../certificate/uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/observations.bend as O
import ../../base/segments.bend as M
import ../../base/affine_segments.bend as A
import ../../base/reply_bounds.bend as B
import ./premises.bend as P

# A one-bit reserve makes the incorrect reentrant write decidable. The
# soundness rule applies to a projection of any copyable reserve type.
type Pool is Data:
  Free{reserve: Bool}
  Busy{reserve: Bool}
  Settled{saved: Bool, recovered: Bool}

type Mark is Data:
  Open{}
  Held{reserve: Bool}

# This pool has no other transient fields. For a contract that has them,
# use their physical projection paired with this protected projection.
def mark(s: Pool) -> Mark:
  match s:
    case Busy{r}: Held{r}
    case other: Open{}
def read_mark(m: Mark) -> Bool:
  match m:
    case Held{r}: r
    case Open{}: False{}
def healthy(s: Pool) -> Type:
  match s:
    case Settled{r,t}: {r == t : Bool}
    case other: Unit
def inv(s: Pool,b: N.U256) -> Type: healthy(s)
def property(e: C.Env,d: F.Bytes,a: Pool,s: Pool,o: F.Out) -> Type:
  match o:
    case F.Ended{}: healthy(s)
    case other: Unit

def finish(saved: Bool,back: Pool,bal: N.U256,r: F.Reply,k: F.Bytes -> Pool -> N.U256 -> F.Run<Pool>) -> F.Run<Pool>:
  match r:
    case F.Good{data}: k(Nil{},Settled{saved,read_mark(mark(back))},bal)
    case F.Bad{reason}: F.Stop{reason}
def work(s: Pool,ro: Bool,broken: Bool,b: N.U256,k: F.Bytes -> Pool -> N.U256 -> F.Run<Pool>) -> F.Run<Pool>:
  match s ro broken:
    case Free{r} True{} any: F.Stop{Nil{}}
    case Free{+r} False{} any:
      F.Yield{Busy{r},F.Request{Word.zero(160n),P.zero(),Nil{}},
        back => liquid => reply => B.deliver(Pool,B.limit(),reply,ack => finish(r,back,liquid,ack,k))}
    case Busy{r} False{} True{}: k(Nil{},Busy{False{}},b)
    case Busy{r} static any: k(Nil{},Busy{r},b)
    case Settled{x,y} static any: k(Nil{},Settled{x,y},b)
def method(+broken: Bool,call: Unit) -> C.Tx(Pool,F.Bytes):
  e => s => b => k => work(s,U.static(e),broken,b,k)
def enter(broken: Bool,s: Pool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Pool>:
  U.run(Pool,U.entry(Pool,Unit,raw => Some{Unit{}},u => U.Payable{method(broken,u)},d),e,s,b)
def entry(s: Pool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Pool>: enter(False{},s,b,e,d)
def evil(s: Pool,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Pool>: enter(True{},s,b,e,d)
def done(d: F.Bytes,s: Pool,b: N.U256) -> F.Run<Pool>: F.Over{s,d}

def saved(-s: Pool,-r: Bool,same: {mark(s) == Held{r} : Mark}) -> {r == read_mark(mark(s)) : Bool}:
  Equal.cong(Mark,Bool,read_mark,Held{r},mark(s),Equal.sym(Mark,mark(s),Held{r},same))
def keeps(+s: Pool,ro: Bool,+b: N.U256,h: healthy(s)) ->
    F.Keeps(Pool,Mark,inv,mark,mark(s),b,work(s,ro,False{},b,done)):
  match s ro:
    case Free{r} True{}: Unit{}
    case Free{+r} False{}:
      (can => Unit{},
       can => +back => +bal => h => same => +bytes =>
         B.keeps_delivered(Pool,Mark,inv,mark,Open{},bal,F.Good{bytes},ack => finish(r,back,bal,ack,done),(saved(back,r,same),{==})),
       +bytes => B.keeps_delivered(Pool,Mark,inv,mark,Open{},b,F.Bad{bytes},ack => finish(r,Busy{r},b,ack,done),Unit{}))
    case Busy{r} True{}: (Unit{},{==})
    case Busy{r} False{}: (Unit{},{==})
    case Settled{x,y} static: (h,{==})

def moves(+s: Pool,ro: Bool,+b: N.U256,+e: C.Env,+d: F.Bytes,h: healthy(s)) ->
    F.Moves(Pool,Mark,inv,mark,property(e,d),s,b,work(s,ro,False{},b,done)):
  match s ro:
    case Free{r} True{}: Unit{}
    case Free{+r} False{}:
      (can => Unit{},
       can => +back => +bal => h => same => +bytes =>
         B.moves_delivered(Pool,Mark,inv,mark,property(e,d),back,bal,F.Good{bytes},ack => finish(r,back,bal,ack,done),saved(back,r,same)),
       +bytes => B.moves_delivered(Pool,Mark,inv,mark,property(e,d),Free{r},b,F.Bad{bytes},ack => finish(r,Busy{r},b,ack,done),Unit{}))
    case Busy{r} True{}: Unit{}
    case Busy{r} False{}: Unit{}
    case Settled{x,y} static: h
def step(s: Pool,b: N.U256,+e: C.Env,d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: inv(s,b)) ->
    F.Keeps(Pool,Mark,inv,mark,mark(s),N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  keeps(s,U.static(e),N.U256.add_wrap(b,C.pay(e)),h)
def transition(s: Pool,b: N.U256,+e: C.Env,+d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: inv(s,b)) ->
    F.Moves(Pool,Mark,inv,mark,property(e,d),s,N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  moves(s,U.static(e),N.U256.add_wrap(b,C.pay(e)),e,d,h)
def gifts(s: Pool,b: N.U256,g: N.U256,fit: N.U256.Fits(b,g),h: inv(s,b)) -> inv(s,N.U256.add_wrap(b,g)): h

def entry_keeps(s: Pool,b: N.U256,e: C.Env,d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: inv(s,b)) ->
    F.Keeps(Pool,Mark,inv,mark,mark(s),N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  step(s,b,e,d,fit,h)
def entry_moves(s: Pool,b: N.U256,e: C.Env,d: F.Bytes,fit: N.U256.Fits(b,C.pay(e)),h: inv(s,b)) ->
    F.Moves(Pool,Mark,inv,mark,property(e,d),s,N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)):
  transition(s,b,e,d,fit,h)

def sound(sc: C.Script<Pool>,+s: Pool,+b: N.U256,-t: Pool,-v: N.U256,h: inv(s,b),
          valid: C.Valid(Pool,entry,sc,s,b,C.Batch{},t,v)) -> C.Good(Pool,Mark,inv,mark,mark(s),t,v):
  C.sound(Pool,Mark,inv,mark,entry,gifts,entry_keeps,sc,s,b,C.Batch{},mark(s),t,v,(h,{==}),valid)
def observe(p: O.Point<Pool>,+s: Pool,+b: N.U256,-t: Pool,-v: N.U256,h: inv(s,b),
          point: O.Located(Pool,entry,p,s,b,C.Batch{},t,v)) -> inv(t,v):
  O.every(Pool,Mark,inv,mark,entry,gifts,entry_keeps,p,s,b,C.Batch{},mark(s),t,v,(h,{==}),point)
def stretch(+p: M.Focus<Pool>,+s: Pool,+b: N.U256,+e: C.Env,+d: F.Bytes,
            h: A.Copies(A.depth(Pool,p),healthy(s))) -> M.At(Pool,property,entry,p,s,b,C.Batch{},e,d,s):
  A.at(Pool,Mark,inv,mark,property,entry,gifts,entry_keeps,entry_moves,p,s,b,C.Batch{},mark(s),e,d,s,h)

def contradict(h: Unit & {Held{False{}} == Held{True{}} : Mark}) -> Empty:
  (i,eq) = h
  P.incompatible(Equal.cong(Mark,Bool,read_mark,Held{True{}},Held{False{}},Equal.sym(Mark,Held{False{}},Held{True{}},eq)))
def evil_unprovable(rule: C.StepRule(Pool,Mark,inv,mark,evil)) -> Empty:
  contradict(rule(Busy{True{}},P.zero(),P.ordinary(),Nil{},{==},Unit{}))

def nested() -> C.Script<Pool>:
  C.Invoke{P.ordinary(),Nil{},Busy{True{}},P.zero(),C.ReturnFrame{},C.EndBatch{}}
def callback() -> C.Script<Pool>:
  C.PaidBack{Busy{True{}},P.zero(),P.zero(),Nil{},nested(),C.ReturnFrame{}}
def execution() -> C.Script<Pool>:
  C.Invoke{P.ordinary(),Nil{},Settled{True{},True{}},P.zero(),callback(),C.EndBatch{}}
def executes() -> C.Valid(Pool,entry,execution(),Free{True{}},P.zero(),C.Batch{},Settled{True{},True{}},P.zero()):
  ({==},({==},({==},({==},{==}),({==},{==})),{==},({==},{==})),({==},{==}))

# The bad entry is reachable from the same unlocked start, with the same
# environment, zero call value, empty replies and one real nested call.
def changes() -> C.Script<Pool>:
  C.Invoke{P.ordinary(),Nil{},Busy{False{}},P.zero(),C.ReturnFrame{},C.EndBatch{}}
def bad_execution() -> C.Script<Pool>:
  C.Invoke{P.ordinary(),Nil{},Settled{True{},False{}},P.zero(),
    C.PaidBack{Busy{False{}},P.zero(),P.zero(),Nil{},changes(),C.ReturnFrame{}},C.EndBatch{}}
def changed() -> C.Valid(Pool,evil,bad_execution(),Free{True{}},P.zero(),C.Batch{},Settled{True{},False{}},P.zero()):
  ({==},({==},({==},({==},{==}),({==},{==})),{==},({==},{==})),({==},{==}))
