import Base
import ./debits.bend as D
import ./trace.bend as F
import ./vault.bend as V

# Collect precisely the observable parts of one vault frame, including the
# debited account visible to its recipient. A reverted frame restores its
# initial account and discards logs. Replies here have no nested transactions.
type Payment is Data:
  Payment{to: F.Address, amount: V.W, input: F.Bytes, exposed: V.Vault, balance: V.W}

type Snapshot is Data:
  Exhausted{}
  Snapshot{ok: Bool, bytes: F.Bytes, state: V.Vault, balance: V.W, logs: List<&2,F.Log>, calls: List<&2,Payment>}

def prepend(log: F.Log,r: Snapshot) -> Snapshot:
  match r:
    case Exhausted{}: Exhausted{}
    case Snapshot{True{},bytes,s,b,logs,calls}: Snapshot{True{},bytes,s,b,Con{log,logs},calls}
    case Snapshot{False{},bytes,s,b,logs,calls}: Snapshot{False{},bytes,s,b,logs,calls}

def called(p: Payment,r: Snapshot) -> Snapshot:
  match r:
    case Exhausted{}: Exhausted{}
    case Snapshot{ok,bytes,s,b,logs,calls}: Snapshot{ok,bytes,s,b,logs,Con{p,calls}}

def effective(-pay: V.W,-b: V.W,can: Maybe<&2,D.WordLE(pay,b)>,reply: F.Reply) -> F.Reply:
  match can:
    case None{}: F.Bad{Nil{}}
    case Some{ok}: reply

def resume_balance(b: V.W,pay: V.W,r: F.Reply) -> V.W:
  match r:
    case F.Good{d}: V.debit(b,pay)
    case F.Bad{d}: b

def record(-pay: V.W,-b: V.W,can: Maybe<&2,D.WordLE(pay,b)>,p: Payment,r: Snapshot) -> Snapshot:
  match can:
    case None{}: r
    case Some{ok}: called(p,r)

def collect(fuel: Nat,t: F.Run<V.Vault>,+initial: V.Vault,+prior: V.W,+b: V.W,+answer: F.Reply) -> Snapshot:
  match fuel:
    case 0n: Exhausted{}
    case 1n+p:
      match t:
        case F.Stop{why}: Snapshot{False{},why,initial,prior,Nil{},Nil{}}
        case F.Over{s,data}: Snapshot{True{},data,s,b,Nil{},Nil{}}
        case F.Logged{log,rest}: prepend(log,collect(p,rest,initial,prior,b,answer))
        case F.Yield{+s,F.Request{to,+pay,input},next}:
          +can = D.check_le(pay,b)
          +r = effective(pay,b,can,answer)
          +after = resume_balance(b,pay,r)
          record(pay,b,can,Payment{to,pay,input,s,V.debit(b,pay)},collect(p,next(s,after,r),initial,prior,after,answer))
        case F.Ask{+s,query,next}: collect(p,next(s,b,answer),initial,prior,b,answer)
