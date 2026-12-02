import Base
import ./numbers.bend as N
import ./trace.bend as F
import ./chain.bend as C

# A frame that enters with a guard must keep the lock and its ghost fact
# throughout its calls, even when the fact has kind Type and cannot be copied.
def Held(~S: Data, ~P: Data, ~locked: S -> Bool, ~guard: P -> S -> Type, +p: P, +s: S, b: N.U256) -> Type:
  ({locked(s) == True{} : Bool} & guard(p, s))

def gift(~S: Data, ~P: Data, ~locked: S -> Bool, ~guard: P -> S -> Type, ~p: P,
         s: S, b: N.U256, g: N.U256, fits: N.U256.Fits(b, g), h: Held(S, P, locked, guard, p, s, b)) ->
    Held(S, P, locked, guard, p, s, N.U256.add_wrap(b, g)):
  h

def first(-A: Type, -B: Type, pair: A & B) -> A:
  (a, b) = pair
  a

# Instantiate the chain theorem with the same ghost p throughout *all*
# frames of the callback. Valid does not assume a lock or any guard fact.
def back(~S: Data, ~T: Data, ~I: S -> N.U256 -> Type, ~tr: S -> T, ~entry: C.Entry(S),
         ~gifts: C.GiftRule(S, I), ~steps: C.StepRule(S, T, I, tr, entry),
         inner: C.Script<S>, +s: S, +b: N.U256, -t: S, -v: N.U256, h: I(s,b),
         ok: C.Valid(S,entry,inner,s,b,C.Batch{},t,v)) -> I(t,v):
  first(I(t,v), {tr(t) == tr(s) : T}, C.sound(S,T,I,tr,entry,gifts,steps,
    inner,s,b,C.Batch{},tr(s),t,v,(h,{==}),ok))
