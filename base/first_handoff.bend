import Base
import ./chain.bend as C
import ./trace.bend as F
import ./numbers.bend as N

# Evidence concerns the first mutable external call reached on this entry.
# Logs are observable but do not change the current balance or disprove a law.
def Failed(-S: Data,-I: S -> N.U256 -> Type,+b: N.U256,tree: F.Run<S>) -> Type:
  match tree:
    case F.Over{s,data}: Empty
    case F.Stop{reason}: Empty
    case F.Logged{log,rest}: Failed(S,I,b,rest)
    case F.InspectCode{target,next}: @bit: Bool -> Failed(S,I,b,next(bit))
    case F.Ask{s,query,next}: Empty
    case F.Yield{s,+req,next}: (F.CanPay(req,b) & (I(s,Word.sub(256n,b,F.Request.pay(req))) -> Empty))

def Evidence(-S: Data,-Call: Data,-I: S -> N.U256 -> Type,-entry: C.Entry(S),
             -decode: F.Bytes -> Maybe<&2,Call>,+s: S,+b: N.U256,+e: C.Env,+d: F.Bytes,selected: Call) -> Type:
  (I(s,b) & N.U256.Fits(b,C.pay(e)) & {decode(d) == Some{selected} : Maybe<&2,Call>}
   & Failed(S,I,N.U256.add_wrap(b,C.pay(e)),entry(s,N.U256.add_wrap(b,C.pay(e)),e,d)))
