import Base
import ./uniform.bend as U
import ./chain.bend as C
import ./trace.bend as F
import ./numbers.bend as N

# The two closed branches of a nonpayable view determine its entire run:
# an empty revert for value, otherwise an unchanged state, no logs and the
# declared ABI answer. Quantify over all raw inputs selecting the bound call.
def expected(-S: Data,answer: F.Bytes) -> C.Tx(S,F.Bytes):
  U.nonpayable(S,F.Bytes,C.Tx.pure(S,F.Bytes,answer))
def View(-S: Data,-Call: Data,decode: F.Bytes -> Maybe<&2,Call>,method: Call -> U.Method<S>,selected: Call,answer: F.Bytes) -> Type:
  @s: S -> @b: N.U256 -> @e: C.Env -> @d: F.Bytes -> {decode(d) == Some{selected} : Maybe<&2,Call>} ->
  {U.run(S,U.entry(S,Call,decode,method,d),e,s,b) == U.run(S,expected(S,answer),e,s,b) : F.Run<S>}
def establish(-S: Data,-Call: Data,-decode: F.Bytes -> Maybe<&2,Call>,-method: Call -> U.Method<S>,-selected: Call,-answer: F.Bytes,
              agrees: @s: S -> @b: N.U256 -> @e: C.Env ->
                {U.run(S,U.step(S,Call,method,selected),e,s,b) == U.run(S,expected(S,answer),e,s,b) : F.Run<S>}) ->
              View(S,Call,decode,method,selected,answer):
  +s => +b => +e => +d => witness =>
    %Equal.sym(Maybe<&2,Call>,decode(d),Some{selected},witness) : {U.run(S,U.decoded(S,Call,_,method),e,s,b) == U.run(S,expected(S,answer),e,s,b) : F.Run<S>}
    agrees(s,b,e)

def returned(-S: Data,run: F.Run<S>) -> F.Bytes:
  match run:
    case F.Over{st,d}: d
    case F.Stop{reason}: Nil{}
    case F.Logged{event,rest}: Nil{}
    case F.Yield{st,req,next}: Nil{}
    case F.Ask{st,req,next}: Nil{}
    case F.InspectCode{target,next}: Nil{}
def sample(-S: Data,-Call: Data,method: Call -> U.Method<S>,c: Call,s: S) -> F.Bytes:
  +z = Word.zero(256n)
  +a = Word.zero(160n)
  returned(S,U.run(S,U.step(S,Call,method,c),C.Env{a,z,z,z,a,z,False{}},s,z))

def Checked(-S: Data,-Call: Data,-method: Call -> U.Method<S>,-answer: Call -> F.Bytes) -> Type:
  @c: Call -> @s: S -> @b: N.U256 -> @e: C.Env ->
  {U.run(S,U.step(S,Call,method,c),e,s,b) == U.run(S,expected(S,answer(c)),e,s,b) : F.Run<S>}
