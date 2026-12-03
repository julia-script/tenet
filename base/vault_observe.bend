import Base
import ./debits.bend as D
import ./trace.bend as F
import ./numbers.bend as N

# Collect precisely the observable parts of one vault frame, including the
# debited account visible to its recipient. A reverted frame restores its
# initial account and discards logs. Replies here have no nested transactions.
type Payment<-S: Data> is Data:
  Payment{to: F.Address, amount: N.U256, input: F.Bytes, exposed: S, balance: N.U256}
  StipendPayment{to: F.Address, amount: N.U256, input: F.Bytes, exposed: S, balance: N.U256}

type Snapshot<-S: Data> is Data:
  Exhausted{}
  Snapshot{ok: Bool, bytes: F.Bytes, state: S, balance: N.U256, logs: List<&2,F.Log>, calls: List<&2,Payment<S>>}

def prepend(-S: Data,log: F.Log,r: Snapshot<S>) -> Snapshot<S>:
  match r:
    case Exhausted{}: Exhausted{}
    case Snapshot{True{},bytes,s,b,logs,calls}: Snapshot{True{},bytes,s,b,Con{log,logs},calls}
    case Snapshot{False{},bytes,s,b,logs,calls}: Snapshot{False{},bytes,s,b,logs,calls}

def called(-S: Data,p: Payment<S>,r: Snapshot<S>) -> Snapshot<S>:
  match r:
    case Exhausted{}: Exhausted{}
    case Snapshot{ok,bytes,s,b,logs,calls}: Snapshot{ok,bytes,s,b,logs,Con{p,calls}}

def effective(-pay: N.U256,-b: N.U256,can: Maybe<&2,D.WordLE(pay,b)>,reply: F.Reply) -> F.Reply:
  match can:
    case None{}: F.Bad{Nil{}}
    case Some{ok}: reply

def resume_balance(b: N.U256,pay: N.U256,r: F.Reply) -> N.U256:
  match r:
    case F.Good{d}: D.minus(b,pay)
    case F.Bad{d}: b

def record(-S: Data,-pay: N.U256,-b: N.U256,can: Maybe<&2,D.WordLE(pay,b)>,p: Payment<S>,r: Snapshot<S>) -> Snapshot<S>:
  match can:
    case None{}: r
    case Some{ok}: called(S,p,r)

def collect(-S: Data,fuel: Nat,t: F.Run<S>,+initial: S,+prior: N.U256,+b: N.U256,+answer: F.Reply) -> Snapshot<S>:
  match fuel:
    case 0n: Exhausted{}
    case 1n+p:
      match t:
        case F.Stop{why}: Snapshot{False{},why,initial,prior,Nil{},Nil{}}
        case F.Over{s,data}: Snapshot{True{},data,s,b,Nil{},Nil{}}
        case F.Logged{log,rest}: prepend(S,log,collect(S,p,rest,initial,prior,b,answer))
        case F.Yield{+s,F.Request{to,+pay,input},next}:
          +can = D.check_le(pay,b)
          +r = effective(pay,b,can,answer)
          +after = resume_balance(b,pay,r)
          record(S,pay,b,can,Payment{to,pay,input,s,D.minus(b,pay)},collect(S,p,next(s,after,r),initial,prior,after,answer))
        case F.Yield{+s,F.Stipend{to,+pay,input},next}:
          +can = D.check_le(pay,b)
          +r = effective(pay,b,can,answer)
          +after = resume_balance(b,pay,r)
          record(S,pay,b,can,StipendPayment{to,pay,input,s,D.minus(b,pay)},collect(S,p,next(s,after,r),initial,prior,after,answer))
        # This vault-specific observer has no world-code schedule.
        case F.InspectCode{target,k}: Exhausted{}
        case F.Ask{+s,query,next}: collect(S,p,next(s,b,answer),initial,prior,b,answer)
