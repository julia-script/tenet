import Base
import ./trace.bend as F
import ./numbers.bend as N

type Env is Data:
  Env{caller: F.Address, value: N.U256, timestamp: N.U256, block: N.U256, self: F.Address, chain: N.U256, static: Bool}

def pay(e: Env) -> N.U256:
  match e:
    case Env{caller, value, time, block, self, chain, static}: value

def Entry(S: Data) -> Type: S -> N.U256 -> Env -> F.Bytes -> F.Run<S>

type Job<-S: Data> is Type:
  Batch{}
  Frame{tree: F.Run<S>}

# A finite derivation of a committed account. An arbitrary reverted frame
# can be inserted anywhere in a batch and leaves the account unchanged.
# Intermediate accounts in this witness are claims checked by Valid.
type Script<-S: Data> is Data:
  EndBatch{}
  Forced{amount: N.U256, rest: Script<S>}
  RolledBack{rest: Script<S>}
  Invoke{env: Env, input: F.Bytes, mid: S, balance: N.U256, frame: Script<S>, rest: Script<S>}
  ReturnFrame{}
  SkipLog{rest: Script<S>}
  PaidBack{mid: S, balance: N.U256, gift: N.U256, bytes: F.Bytes, inner: Script<S>, rest: Script<S>}
  Refused{bytes: F.Bytes, rest: Script<S>}
  ReadBack{reply: F.Reply, rest: Script<S>}
  SawCode{present: Bool, rest: Script<S>}

# All operational evidence is copyable data. Contract invariants can have
# arbitrary kind Type and are consumed separately by the soundness proofs.
def Facts(-A: Data,-B: Data) -> Data: Sigma<&2,&2,A,x => B>

def Ends(-S: Data, s: S, b: N.U256, t: S, v: N.U256) -> Data:
  Facts({s == t : S},{b == v : N.U256})

# The operational relation contains no invariant, transition, or proof that
# a callback is safe. A successful payment justifies its returned account
# by another batch of real transactions and an optional bounded gift.
def Valid_body(-S: Data, -entry: Entry(S), sc: Script<S>, s: S, +b: N.U256, job: Job<S>, t: S, v: N.U256) -> Data:
  match sc job:
    case EndBatch{} Batch{}: Ends(S, s, b, t, v)
    case Forced{+amount, rest} Batch{}:
      Facts(N.U256.Fits(b, amount),Valid_body(S, entry, rest, s, N.U256.add_wrap(b, amount), Batch{}, t, v))
    case RolledBack{rest} Batch{}:
      Valid_body(S, entry, rest, s, b, Batch{}, t, v)
    case Invoke{+env, data, +mid, +bal, frame, rest} Batch{}:
      Facts(N.U256.Fits(b, pay(env)),
        Facts(Valid_body(S, entry, frame, s, N.U256.add_wrap(b, pay(env)), Frame{entry(s, N.U256.add_wrap(b, pay(env)), env, data)}, mid, bal),
        Valid_body(S, entry, rest, mid, bal, Batch{}, t, v)))
    case ReturnFrame{} Frame{F.Over{state, data}}: Ends(S, state, b, t, v)
    case SkipLog{rest} Frame{F.Logged{log, next}}:
      Valid_body(S, entry, rest, s, b, Frame{next}, t, v)
    case PaidBack{+mid, +bal, +gift, bytes, inner, rest} Frame{F.Yield{st, +req, next}}:
      Facts(F.CanPay(req, b),
        Facts(Valid_body(S, entry, inner, st, Word.sub(256n, b, F.Request.pay(req)), Batch{}, mid, bal),
        Facts(N.U256.Fits(bal, gift),
        Valid_body(S, entry, rest, mid, N.U256.add_wrap(bal, gift), Frame{next(mid, N.U256.add_wrap(bal, gift), F.Good{bytes})}, t, v))))
    case Refused{bytes, rest} Frame{F.Yield{+st, req, next}}:
      Valid_body(S, entry, rest, st, b, Frame{next(st, b, F.Bad{bytes})}, t, v)
    case SawCode{present, rest} Frame{F.InspectCode{target, next}}:
      Valid_body(S, entry, rest, s, b, Frame{next(present)}, t, v)
    case ReadBack{r, rest} Frame{F.Ask{+st, query, next}}:
      Valid_body(S, entry, rest, st, b, Frame{next(st, b, r)}, t, v)
    case any work: Empty

def Valid(~S: Data, ~entry: Entry(S), sc: Script<S>, s: S, +b: N.U256, job: Job<S>, t: S, v: N.U256) -> Data:
  Valid_body(S,entry,sc,s,b,job,t,v)

def Good(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, t0: T, s: S, b: N.U256) -> Type:
  (I(s, b) & {tr(s) == t0 : T})

def Pre(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, t0: T, s: S, b: N.U256, job: Job<S>) -> Type:
  match job:
    case Batch{}: Good(S, T, I, tr, t0, s, b)
    case Frame{tree}: F.Keeps(S, T, I, tr, t0, b, tree)

def move_good(-S: Data, -T: Data, -I: S -> N.U256 -> Type, -tr: S -> T, -t0: T,
              -s: S, -b: N.U256, -t: S, -v: N.U256, h: Good(S, T, I, tr, t0, s, b), eq: Ends(S, s, b, t, v)) -> Good(S, T, I, tr, t0, t, v):
  (es, eb) = eq
  %es : Good(S, T, I, tr, t0, _, v)
  %eb : Good(S, T, I, tr, t0, s, _)
  h

def GiftRule(S: Data, I: S -> N.U256 -> Type) -> Type:
  @s: S -> @b: N.U256 -> @g: N.U256 -> N.U256.Fits(b, g) -> I(s, b) -> I(s, N.U256.add_wrap(b, g))

def StepRule(S: Data, T: Data, I: S -> N.U256 -> Type, tr: S -> T, entry: Entry(S)) -> Type:
  @s: S -> @b: N.U256 -> @e: Env -> @d: F.Bytes -> N.U256.Fits(b, pay(e)) -> I(s, b) ->
  F.Keeps(S, T, I, tr, tr(s), N.U256.add_wrap(b, pay(e)), entry(s, N.U256.add_wrap(b, pay(e)), e, d))

def absurd(-P: Type, e: Empty) -> P:
  match e:

def restore(-S: Data, -T: Data, -I: S -> N.U256 -> Type, -tr: S -> T, -s: S, -b: N.U256, -from: T, -to: T,
            h: Good(S, T, I, tr, from, s, b), eq: {from == to : T}) -> Good(S, T, I, tr, to, s, b):
  (inv, same) = h
  (inv, Equal.trans(T, tr(s), from, to, same, eq))

def hand_back(-S: Data, -T: Data, -I: S -> N.U256 -> Type, -tr: S -> T, -s: S, -b: N.U256, -from: T, -P: Type,
              h: Good(S, T, I, tr, from, s, b), f: I(s, b) -> {tr(s) == from : T} -> P) -> P:
  (inv, same) = h
  f(inv, same)

def sound(~S: Data, ~T: Data, ~I: S -> N.U256 -> Type, ~tr: S -> T, ~entry: Entry(S),
          ~gift_rule: GiftRule(S, I), ~step_rule: StepRule(S, T, I, tr, entry), sc: Script<S>, +s: S, +b: N.U256, job: Job<S>, -t0: T, -t: S, -v: N.U256,
          h: Pre(S, T, I, tr, t0, s, b, job), ok: Valid(S, entry, sc, s, b, job, t, v)) -> Good(S, T, I, tr, t0, t, v):
  match sc job:
    case EndBatch{} Batch{}: move_good(S, T, I, tr, t0, s, b, t, v, h, ok)
    case Forced{+g, rest} Batch{}:
      (inv, same) = h
      (fits, tail) = ok
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, s, N.U256.add_wrap(b, g), Batch{}, t0, t, v, (gift_rule(s, b, g, fits, inv), same), tail)
    case RolledBack{rest} Batch{}:
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, s, b, Batch{}, t0, t, v, h, ok)
    case Invoke{+e, +data, +mid, +bal, frame, rest} Batch{}:
      (inv, same) = h
      (fits, inside, after) = ok
      committed = sound(S, T, I, tr, entry, gift_rule, step_rule, frame, s, N.U256.add_wrap(b, pay(e)), Frame{entry(s, N.U256.add_wrap(b, pay(e)), e, data)}, tr(s), mid, bal, step_rule(s, b, e, data, fits, inv), inside)
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, mid, bal, Batch{}, t0, t, v,
        restore(S, T, I, tr, mid, bal, tr(s), t0, committed, same), after)
    case ReturnFrame{} Frame{F.Over{state, data}}: move_good(S, T, I, tr, t0, state, b, t, v, h, ok)
    case SkipLog{rest} Frame{F.Logged{log, next}}:
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, s, b, Frame{next}, t0, t, v, h, ok)
    case PaidBack{+mid, +bal, +gift, +bytes, inner, rest} Frame{F.Yield{+st, +req, next}}:
      (seen, resume, failed) = h
      (+can, inside, fits, after) = ok
      committed = sound(S, T, I, tr, entry, gift_rule, step_rule, inner, st, Word.sub(256n, b, F.Request.pay(req)), Batch{}, tr(st), mid, bal, (seen(can), {==}), inside)
      +credit = N.U256.add_wrap(bal, gift)
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, mid, credit, Frame{next(mid, credit, F.Good{bytes})}, t0, t, v,
        hand_back(S, T, I, tr, mid, bal, tr(st), F.Keeps(S, T, I, tr, t0, credit, next(mid, credit, F.Good{bytes})), committed,
          returned => same => resume(can, mid, credit, gift_rule(mid, bal, gift, fits, returned), same, bytes)), after)
    case Refused{+bytes, rest} Frame{F.Yield{+st, req, next}}:
      (seen, resume, failed) = h
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, st, b, Frame{next(st, b, F.Bad{bytes})}, t0, t, v, failed(bytes), ok)
    case ReadBack{+r, rest} Frame{F.Ask{+st, query, next}}:
      (seen, resume) = h
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, st, b, Frame{next(st, b, r)}, t0, t, v, resume(r), ok)
    case SawCode{+present, rest} Frame{F.InspectCode{target, next}}:
      sound(S, T, I, tr, entry, gift_rule, step_rule, rest, s, b, Frame{next(present)}, t0, t, v, F.on_code(bit => F.Keeps(S,T,I,tr,t0,b,next(bit)),h,present), ok)
    case ReturnFrame{} Frame{F.InspectCode{target, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Frame{F.InspectCode{target, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Frame{F.InspectCode{target, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Frame{F.InspectCode{target, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{r, rest} Frame{F.InspectCode{target, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Frame{F.Over{st, data}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Frame{F.Logged{log, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Frame{F.Yield{st, req, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SawCode{present, rest} Frame{F.Ask{st, query, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case EndBatch{} Frame{tree}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Forced{amount, rest} Frame{tree}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case RolledBack{rest} Frame{tree}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Invoke{env, input, mid, bal, frame, rest} Frame{tree}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReturnFrame{} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReturnFrame{} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReturnFrame{} Frame{F.Logged{log, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReturnFrame{} Frame{F.Yield{st, req, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReturnFrame{} Frame{F.Ask{st, query, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Frame{F.Over{st, data}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Frame{F.Yield{st, req, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case SkipLog{rest} Frame{F.Ask{st, query, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Frame{F.Over{st, data}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Frame{F.Logged{log, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case PaidBack{mid, bal, gift, bytes, inner, rest} Frame{F.Ask{st, query, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Frame{F.Over{st, data}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Frame{F.Logged{log, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case Refused{bytes, rest} Frame{F.Ask{st, query, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{reply, rest} Batch{}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{reply, rest} Frame{F.Over{st, data}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{reply, rest} Frame{F.Stop{error}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{reply, rest} Frame{F.Logged{log, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)
    case ReadBack{reply, rest} Frame{F.Yield{st, req, next}}: absurd(Good(S, T, I, tr, t0, t, v), ok)

def Tx(S: Data, A: Type) -> Type:
  Env -> S -> N.U256 -> (A -> S -> N.U256 -> F.Run<S>) -> F.Run<S>

def Tx.pure(-S: Data, -A: Type, a: A) -> Tx(S, A):
  env => s => b => k => k(a, s, b)

def Tx.bind(-S: Data, -A: Type, -B: Type, m: Tx(S, A), f: A -> Tx(S, B)) -> Tx(S, B):
  +env => s => b => k => m(env, s, b, a => s2 => b2 => f(a)(env, s2, b2, k))

def Tx.run(-S: Data, m: Tx(S, F.Bytes), env: Env, s: S, b: N.U256) -> F.Run<S>:
  m(env, s, b, bytes => state => bal => F.Over{state, bytes})

def LocalInit(-S: Data, tree: F.Run<S>) -> Type:
  match tree:
    case F.Over{s, bytes}: Unit
    case F.Stop{error}: Unit
    case F.Logged{log, rest}: LocalInit(S, rest)
    case F.Yield{s, req, next}: Empty
    case F.Ask{s, query, next}: Empty
    case F.InspectCode{target, next}: @bit: Bool -> LocalInit(S, next(bit))

def Ctor(S: Data) -> Type: F.Bytes -> Tx(S, F.Bytes)

def InitRule(S: Data, T: Data, I: S -> N.U256 -> Type, tr: S -> T, clear: T, empty: S, init: Ctor(S)) -> Type:
  @pre: N.U256 -> @e: Env -> @data: F.Bytes -> N.U256.Fits(pre, pay(e)) ->
    (LocalInit(S, Tx.run(S, init(data), e, empty, N.U256.add_wrap(pre, pay(e))))
     & F.Keeps(S, T, I, tr, clear, N.U256.add_wrap(pre, pay(e)), Tx.run(S, init(data), e, empty, N.U256.add_wrap(pre, pay(e)))))

def second(-A: Type, -B: Type, pair: A & B) -> B:
  (a, b) = pair
  b

# Every account reachable by a successful deployment and a subsequent
# finite batch satisfies the invariant and restores the clear transient
# projection. No assumption about the invariant at empty storage or about
# the pre-funded balance occurs in the theorem.
def deployed(~S: Data, ~T: Data, ~I: S -> N.U256 -> Type, ~tr: S -> T, ~entry: Entry(S),
             ~gift_rule: GiftRule(S, I), ~step_rule: StepRule(S, T, I, tr, entry), ~clear: T, ~empty: S,
             ~init: Ctor(S), ~init_rule: InitRule(S, T, I, tr, clear, empty, init),
             ctor: Script<S>, after: Script<S>, +pre: N.U256, +e: Env, +data: F.Bytes, +mid: S, +mb: N.U256, -t: S, -v: N.U256,
             fits: N.U256.Fits(pre, pay(e)),
             created: Valid(S, entry, ctor, empty, N.U256.add_wrap(pre, pay(e)), Frame{Tx.run(S, init(data), e, empty, N.U256.add_wrap(pre, pay(e)))}, mid, mb),
             rest: Valid(S, entry, after, mid, mb, Batch{}, t, v)) -> Good(S, T, I, tr, clear, t, v):
  +credit = N.U256.add_wrap(pre, pay(e))
  after_init = sound(S, T, I, tr, entry, gift_rule, step_rule, ctor, empty, credit, Frame{Tx.run(S, init(data), e, empty, credit)}, clear, mid, mb,
    second(LocalInit(S, Tx.run(S, init(data), e, empty, credit)), F.Keeps(S, T, I, tr, clear, credit, Tx.run(S, init(data), e, empty, credit)), init_rule(pre, e, data, fits)), created)
  sound(S, T, I, tr, entry, gift_rule, step_rule, after, mid, mb, Batch{}, clear, t, v, after_init, rest)
