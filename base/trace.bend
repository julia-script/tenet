import Base
import ./numbers.bend as N
import ./debits.bend as D

def Bytes() -> Data:
  List<&2, Word(8n)>

def Address() -> Data:
  Word(160n)

type Reply is Data:
  Good{data: Bytes}
  Bad{data: Bytes}

type Request is Data:
  # The ordinary CALL forwards available gas. Stipend is a fixed recipient
  # budget of 2300 for both zero and positive value.
  Request{target: Address, pay: N.U256, input: Bytes}
  Stipend{target: Address, pay: N.U256, input: Bytes}

type Query is Data:
  Query{target: Address, input: Bytes}

type Log is Data:
  Log{topics: List<&2, N.U256>, data: Bytes}

def Request.pay(r: Request) -> N.U256:
  match r:
    case Request{to, pay, data}: pay
    case Stipend{to, pay, data}: pay

def CanPay(r: Request, bal: N.U256) -> Data:
  D.WordLE(Request.pay(r), bal)

type Run<-S: Data> is Type:
  Over{state: S, data: Bytes}
  Stop{error: Bytes}
  Logged{log: Log, rest: Run<S>}
  Yield{state: S, req: Request, next: S -> N.U256 -> Reply -> Run<S>}
  Ask{state: S, query: Query, next: S -> N.U256 -> Reply -> Run<S>}
  # A local account inspection observes the current world's runtime code at a target.
  # Its continuation accepts only that bit. It exposes no state and transfers no control.
  InspectCode{target: Address, next: Bool -> Run<S>}

type Out is Data:
  Ended{}
  Called{req: Request}
  Asked{query: Query}

# A finite schedule for one frame. A callback's returned state is supplied
# here. Admissible below states precisely what the enclosing chain must prove
# about it. Tick advances a log without ending the current stretch.
type Schedule<-S: Data> is Data:
  EndSchedule{}
  Tick{rest: Schedule<S>}
  Succeed{back: S, balance: N.U256, data: Bytes, rest: Schedule<S>}
  Reject{data: Bytes, rest: Schedule<S>}
  Answer{reply: Reply, rest: Schedule<S>}
  CodeAnswer{present: Bool, rest: Schedule<S>}

type Stretch<-S: Data> is Data:
  Stretch{start: S, end: S, out: Out}

def Trace(S: Data) -> Data:
  List<&2, Stretch<S>>

# This observation function merely runs the schedule; it never sees a
# transition predicate or a proof. A partial schedule observes a prefix.
def observe(-S: Data, sc: Schedule<S>, a: S, +bal: N.U256, t: Run<S>) -> Trace(S):
  match sc t:
    case any Over{s, data}:
      Con{Stretch{a, s, Ended{}}, Nil{}}
    case Tick{rest} Logged{log, next}:
      observe(S, rest, a, bal, next)
    case Succeed{+back, +b, data, rest} Yield{s, req, next}:
      Con{Stretch{a, s, Called{req}}, observe(S, rest, back, b, next(back, b, Good{data}))}
    case Reject{data, rest} Yield{+s, req, next}:
      observe(S, rest, a, bal, next(s, bal, Bad{data}))
    case Answer{reply, rest} Ask{+s, query, next}:
      Con{Stretch{a, s, Asked{query}}, observe(S, rest, s, bal, next(s, bal, reply))}
    case CodeAnswer{present, rest} InspectCode{target, next}: observe(S, rest, a, bal, next(present))
    case any tree:
      Nil{}

def AllMoves(-S: Data, R: S -> S -> Out -> Type, xs: Trace(S)) -> Type:
  match xs:
    case Nil{}: Unit
    case Con{Stretch{a, b, out}, rest}:
      (R(a, b, out) & AllMoves(S, R, rest))

def Moves(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, R: S -> S -> Out -> Type, a: S, bal: N.U256, t: Run<S>) -> Type:
  match t:
    case Over{s, data}: R(a, s, Ended{})
    case Stop{error}: Unit
    case Logged{log, next}: Moves(S, T, I, tr, R, a, bal, next)
    case Yield{s, req, next}:
      ((CanPay(req, bal) -> R(a, s, Called{req}))
       & ((CanPay(req, bal) -> @b: S -> @v: N.U256 -> I(b, v) -> {tr(b) == tr(s) : T} ->
           @data: Bytes -> Moves(S, T, I, tr, R, b, v, next(b, v, Good{data})))
       & (@data: Bytes -> Moves(S, T, I, tr, R, a, bal, next(s, bal, Bad{data})))))
    case Ask{s, query, next}:
      (R(a, s, Asked{query}) & (@r: Reply -> Moves(S, T, I, tr, R, s, bal, next(s, bal, r))))
    case InspectCode{target, next}: @bit: Bool -> Moves(S, T, I, tr, R, a, bal, next(bit))

type Permission<-C: Data, -I: Type, -E: Data, -Tail: Type> is Type:
  ResumeFacts{can: C, inv: I, same: E, tail: Tail}

def Permission.both(-A: Type, -B: Type, -C: Data, -I: Type, -E: Data, -Tail: Type,
                    ok: Permission<C, I, E, Tail>, seen: C -> A, resume: C -> I -> E -> Tail -> B) -> A & B:
  match ok:
    case ResumeFacts{+can, inv, same, tail}:
      (seen(can), resume(can, inv, same, tail))

def Admissible(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, sc: Schedule<S>, +bal: N.U256, t: Run<S>) -> Type:
  match sc t:
    case Tick{rest} Logged{log, next}:
      Admissible(S, T, I, tr, rest, bal, next)
    case Succeed{+back, +b, data, rest} Yield{s, req, next}:
      Permission<CanPay(req, bal), I(back, b), {tr(back) == tr(s) : T}, Admissible(S, T, I, tr, rest, b, next(back, b, Good{data}))>
    case Reject{data, rest} Yield{s, req, next}:
      Admissible(S, T, I, tr, rest, bal, next(s, bal, Bad{data}))
    case Answer{r, rest} Ask{s, query, next}:
      Admissible(S, T, I, tr, rest, bal, next(s, bal, r))
    case CodeAnswer{present, rest} InspectCode{target, next}: Admissible(S, T, I, tr, rest, bal, next(present))
    case any tree:
      Unit

def keep_first(-A: Type, -B: Type, -C: Type, pair: A & B, f: B -> C) -> A & C:
  (first, second) = pair
  (first, f(second))

def on_code(-P: Bool -> Type,proof: @bit: Bool -> P(bit),+bit: Bool) -> P(bit): proof(bit)

def moves_trace(-S: Data, -T: Data, -I: S -> N.U256 -> Type, -tr: S -> T, -R: S -> S -> Out -> Type,
                sc: Schedule<S>, a: S, +bal: N.U256, t: Run<S>, h: Moves(S, T, I, tr, R, a, bal, t), ok: Admissible(S, T, I, tr, sc, bal, t)) ->
    AllMoves(S, R, observe(S, sc, a, bal, t)):
  match sc t:
    case any Over{s, data}:
      (h, Unit{})
    case Tick{rest} Logged{log, next}:
      moves_trace(S, T, I, tr, R, rest, a, bal, next, h, ok)
    case Succeed{+back, +b, +data, rest} Yield{s, req, next}:
      (seen, resume, failed) = h
      Permission.both(R(a, s, Called{req}), AllMoves(S, R, observe(S, rest, back, b, next(back, b, Good{data}))),
        CanPay(req, bal), I(back, b), {tr(back) == tr(s) : T}, Admissible(S, T, I, tr, rest, b, next(back, b, Good{data})),
        ok, seen, can => inv => same => tail =>
          moves_trace(S, T, I, tr, R, rest, back, b, next(back, b, Good{data}), resume(can, back, b, inv, same, data), tail))
    case Reject{+data, rest} Yield{s, req, next}:
      (seen, resume, failed) = h
      moves_trace(S, T, I, tr, R, rest, a, bal, next(s, bal, Bad{data}), failed(data), ok)
    case Answer{+r, rest} Ask{+s, query, next}:
      keep_first(R(a, s, Asked{query}),
        @reply: Reply -> Moves(S, T, I, tr, R, s, bal, next(s, bal, reply)),
        AllMoves(S, R, observe(S, rest, s, bal, next(s, bal, r))), h,
        resume => moves_trace(S, T, I, tr, R, rest, s, bal, next(s, bal, r), resume(r), ok))
    case CodeAnswer{+present, rest} InspectCode{target, next}: moves_trace(S, T, I, tr, R, rest, a, bal, next(present), on_code(bit => Moves(S,T,I,tr,R,a,bal,next(bit)),h,present), ok)
    case EndSchedule{} InspectCode{target, next}: Unit{}
    case Tick{rest} InspectCode{target, next}: Unit{}
    case Succeed{back, b, data, rest} InspectCode{target, next}: Unit{}
    case Reject{data, rest} InspectCode{target, next}: Unit{}
    case Answer{r, rest} InspectCode{target, next}: Unit{}
    case CodeAnswer{present, rest} Stop{error}: Unit{}
    case CodeAnswer{present, rest} Logged{log, next}: Unit{}
    case CodeAnswer{present, rest} Yield{s, req, next}: Unit{}
    case CodeAnswer{present, rest} Ask{s, query, next}: Unit{}
    case EndSchedule{} Stop{error}: Unit{}
    case EndSchedule{} Logged{log, next}: Unit{}
    case EndSchedule{} Yield{s, req, next}: Unit{}
    case EndSchedule{} Ask{s, query, next}: Unit{}
    case Tick{rest} Stop{error}: Unit{}
    case Tick{rest} Yield{s, req, next}: Unit{}
    case Tick{rest} Ask{s, query, next}: Unit{}
    case Succeed{back, b, data, rest} Stop{error}: Unit{}
    case Succeed{back, b, data, rest} Logged{log, next}: Unit{}
    case Succeed{back, b, data, rest} Ask{s, query, next}: Unit{}
    case Reject{data, rest} Stop{error}: Unit{}
    case Reject{data, rest} Logged{log, next}: Unit{}
    case Reject{data, rest} Ask{s, query, next}: Unit{}
    case Answer{r, rest} Stop{error}: Unit{}
    case Answer{r, rest} Logged{log, next}: Unit{}
    case Answer{r, rest} Yield{s, req, next}: Unit{}

def Keeps(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, t0: T, bal: N.U256, t: Run<S>) -> Type:
  match t:
    case Over{s, data}: (I(s, bal) & {tr(s) == t0 : T})
    case Stop{error}: Unit
    case Logged{log, next}: Keeps(S, T, I, tr, t0, bal, next)
    case Yield{s, req, next}:
      ((CanPay(req, bal) -> I(s, Word.sub(256n, bal, Request.pay(req))))
       & ((CanPay(req, bal) -> @back: S -> @b: N.U256 -> I(back, b) -> {tr(back) == tr(s) : T} ->
           @data: Bytes -> Keeps(S, T, I, tr, t0, b, next(back, b, Good{data})))
       & (@data: Bytes -> Keeps(S, T, I, tr, t0, bal, next(s, bal, Bad{data})))))
    case Ask{s, query, next}:
      (I(s, bal) & (@r: Reply -> Keeps(S, T, I, tr, t0, bal, next(s, bal, r))))
    case InspectCode{target, next}: @bit: Bool -> Keeps(S, T, I, tr, t0, bal, next(bit))

type Account<-S: Data> is Data:
  Acct{state: S, balance: N.U256}

# A successful return commits the final state. An interrupted schedule or a
# revert produces no replacement for the entering account.
def finish(-S: Data, sc: Schedule<S>, +bal: N.U256, t: Run<S>) -> Maybe<&2, Account<S>>:
  match sc t:
    case any Over{s, data}: Some{Acct{s, bal}}
    case Tick{rest} Logged{log, next}: finish(S, rest, bal, next)
    case Succeed{+s, +b, data, rest} Yield{old, req, next}: finish(S, rest, b, next(s, b, Good{data}))
    case Reject{data, rest} Yield{s, req, next}: finish(S, rest, bal, next(s, bal, Bad{data}))
    case Answer{r, rest} Ask{s, query, next}: finish(S, rest, bal, next(s, bal, r))
    case CodeAnswer{present, rest} InspectCode{target, next}: finish(S, rest, bal, next(present))
    case any tree: None{}

def Post(-S: Data, -T: Data, I: S -> N.U256 -> Type, tr: S -> T, t0: T, result: Maybe<&2, Account<S>>) -> Type:
  match result:
    case None{}: Unit
    case Some{Acct{s, b}}: (I(s, b) & {tr(s) == t0 : T})

def Permission.resume(-B: Type, -C: Data, -I: Type, -E: Data, -Tail: Type,
                      ok: Permission<C, I, E, Tail>, f: C -> I -> E -> Tail -> B) -> B:
  match ok:
    case ResumeFacts{can, inv, same, tail}: f(can, inv, same, tail)

def Frame.sound(-S: Data, -T: Data, -I: S -> N.U256 -> Type, -tr: S -> T, -t0: T,
                sc: Schedule<S>, +bal: N.U256, t: Run<S>, h: Keeps(S, T, I, tr, t0, bal, t), ok: Admissible(S, T, I, tr, sc, bal, t)) ->
    Post(S, T, I, tr, t0, finish(S, sc, bal, t)):
  match sc t:
    case any Over{s, data}: h
    case Tick{rest} Logged{log, next}:
      Frame.sound(S, T, I, tr, t0, rest, bal, next, h, ok)
    case Succeed{+back, +b, +data, rest} Yield{s, req, next}:
      (seen, resume, failed) = h
      Permission.resume(Post(S, T, I, tr, t0, finish(S, rest, b, next(back, b, Good{data}))),
        CanPay(req, bal), I(back, b), {tr(back) == tr(s) : T}, Admissible(S, T, I, tr, rest, b, next(back, b, Good{data})),
        ok, can => inv => same => tail =>
          Frame.sound(S, T, I, tr, t0, rest, b, next(back, b, Good{data}), resume(can, back, b, inv, same, data), tail))
    case Reject{+data, rest} Yield{s, req, next}:
      (seen, resume, failed) = h
      Frame.sound(S, T, I, tr, t0, rest, bal, next(s, bal, Bad{data}), failed(data), ok)
    case Answer{+r, rest} Ask{s, query, next}:
      (seen, resume) = h
      Frame.sound(S, T, I, tr, t0, rest, bal, next(s, bal, r), resume(r), ok)
    case CodeAnswer{+present, rest} InspectCode{target, next}: Frame.sound(S, T, I, tr, t0, rest, bal, next(present), on_code(bit => Keeps(S,T,I,tr,t0,bal,next(bit)),h,present), ok)
    case EndSchedule{} InspectCode{target, next}: Unit{}
    case Tick{rest} InspectCode{target, next}: Unit{}
    case Succeed{back, b, data, rest} InspectCode{target, next}: Unit{}
    case Reject{data, rest} InspectCode{target, next}: Unit{}
    case Answer{r, rest} InspectCode{target, next}: Unit{}
    case CodeAnswer{present, rest} Stop{error}: Unit{}
    case CodeAnswer{present, rest} Logged{log, next}: Unit{}
    case CodeAnswer{present, rest} Yield{s, req, next}: Unit{}
    case CodeAnswer{present, rest} Ask{s, query, next}: Unit{}
    case EndSchedule{} Stop{error}: Unit{}
    case EndSchedule{} Logged{log, next}: Unit{}
    case EndSchedule{} Yield{s, req, next}: Unit{}
    case EndSchedule{} Ask{s, query, next}: Unit{}
    case Tick{rest} Stop{error}: Unit{}
    case Tick{rest} Yield{s, req, next}: Unit{}
    case Tick{rest} Ask{s, query, next}: Unit{}
    case Succeed{back, b, data, rest} Stop{error}: Unit{}
    case Succeed{back, b, data, rest} Logged{log, next}: Unit{}
    case Succeed{back, b, data, rest} Ask{s, query, next}: Unit{}
    case Reject{data, rest} Stop{error}: Unit{}
    case Reject{data, rest} Logged{log, next}: Unit{}
    case Reject{data, rest} Ask{s, query, next}: Unit{}
    case Answer{r, rest} Stop{error}: Unit{}
    case Answer{r, rest} Logged{log, next}: Unit{}
    case Answer{r, rest} Yield{s, req, next}: Unit{}
