import Base
import ../certificate/uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/abi.bend as ABI
import ../../base/reply_bounds.bend as B
import ../../base/stretch.bend as L
import ./premises.bend as P

type Reserves is Data:
  Reserves{left: N.U256,right: N.U256}
type Reading is Data:
  Failed{reason: F.Bytes}
  Read{word: N.U256}

def unpack(m: Maybe<&2,N.U256>) -> Reading:
  match m:
    case Some{x}: Read{x}
    case None{}: Failed{Nil{}}
def reading(r: F.Reply) -> Reading:
  match r:
    case F.Bad{reason}: Failed{reason}
    case F.Good{data}: unpack(ABI.Abi.word(data))

# The pair at 0x42 requests balanceOf(0x42) from two token addresses.
def bits(w: U32) -> Word(32n):
  match w:
    case U32{x}: x
def byte(n: U32) -> Word(8n): N.Word.low(8n,N.Word.num(32n,bits(n)))
def addr(n: U32) -> F.Address: N.Word.low(160n,N.Word.num(32n,bits(n)))
def word_bytes(n: U32) -> F.Bytes: List.append(&2,Word(8n),ABI.Abi.zeros(31n),Con{byte(n),Nil{}})
def payload() -> F.Bytes:
  Con{byte(112),Con{byte(160),Con{byte(130),Con{byte(49),word_bytes(66)}}}}
def first_query() -> F.Query: F.Query{addr(17),payload()}
def second_query() -> F.Query: F.Query{addr(34),payload()}
def left(broken: Bool,x: N.U256,y: N.U256) -> N.U256:
  match broken:
    case False{}: x
    case True{}: y
def write(broken: Bool,x: N.U256,+y: N.U256,ro: Bool,b: N.U256,k: F.Bytes -> Reserves -> N.U256 -> F.Run<Reserves>) -> F.Run<Reserves>:
  match ro:
    case True{}: F.Stop{Nil{}}
    case False{}: k(Nil{},Reserves{left(broken,x,y),y},b)
def second(broken: Bool,x: N.U256,r: Reading,ro: Bool,b: N.U256,k: F.Bytes -> Reserves -> N.U256 -> F.Run<Reserves>) -> F.Run<Reserves>:
  match r:
    case Failed{reason}: F.Stop{reason}
    case Read{y}: write(broken,x,y,ro,b,k)
def first(broken: Bool,r: Reading,+e: C.Env,s: Reserves,b: N.U256,k: F.Bytes -> Reserves -> N.U256 -> F.Run<Reserves>) -> F.Run<Reserves>:
  match r:
    case Failed{reason}: F.Stop{reason}
    case Read{x}: U.try_ask(Reserves,second_query())(e,s,b,raw => st => bal => second(broken,x,reading(raw),U.static(e),bal,k))
def method(broken: Bool,u: Unit) -> C.Tx(Reserves,F.Bytes):
  +e => s => b => k => U.try_ask(Reserves,first_query())(e,s,b,raw => st => bal => first(broken,reading(raw),e,st,bal,k))
def tree(broken: Bool,+e: C.Env,s: Reserves,b: N.U256) -> F.Run<Reserves>:
  U.run(Reserves,U.step(Reserves,Unit,u => U.Nonpayable{method(broken,u)},Unit{}),e,s,b)
def done(d: F.Bytes,s: Reserves,b: N.U256) -> F.Run<Reserves>: F.Over{s,d}

def observed(h: L.History<Reserves>,x: N.U256,y: N.U256) -> Type:
  match h:
    case L.Resume{L.Resume{L.First{},a,b,ls,hand,L.Query{q1},r1},t,v,logs,st,L.Query{q2},r2}:
      ({q1 == first_query() : F.Query} & ({q2 == second_query() : F.Query} &
       ({reading(r1) == Read{x} : Reading} & {reading(r2) == Read{y} : Reading})))
    case other: Empty
def property(c: L.Span<Reserves>,end: L.End<Reserves>) -> Type:
  match c end:
    case L.Span{e,d,i,f,s,b,h,logs} L.Returned{Reserves{x,y},data}:
      (observed(h,x,y) & ({data == Nil{} : F.Bytes} & {logs == Nil{} : List<&2,F.Log>}))
    case any other: Unit
def inv(s: Reserves,b: N.U256) -> Type: Unit
def tr(s: Reserves) -> Unit: Unit{}
def Good(t: F.Run<Reserves>,c: L.Span<Reserves>,b: N.U256) -> Type: L.Local(Reserves,Unit,inv,tr,property,t,c,b)
def accept(ok: Bool,r: F.Reply,k: F.Reply -> F.Run<Reserves>,c: L.Span<Reserves>,b: N.U256,
           h: Good(k(r),c,b)) -> Good(B.choose(Reserves,ok,r,k),c,b):
  match ok:
    case True{}: h
    case False{}:
      match c:
        case L.Span{e,d,i,f,s,v,history,logs}: Unit{}
def c0(+e: C.Env,d: F.Bytes,+s: Reserves,+b: N.U256) -> L.Span<Reserves>: L.open(Reserves,e,d,s,b)
def c1(e: C.Env,d: F.Bytes,+s: Reserves,+b: N.U256,r: F.Reply) -> L.Span<Reserves>:
  L.resume(Reserves,c0(e,d,s,b),s,L.Query{first_query()},r,s,b)
def c2(e: C.Env,d: F.Bytes,+s: Reserves,+b: N.U256,r: F.Reply,v: F.Reply) -> L.Span<Reserves>:
  L.resume(Reserves,c1(e,d,s,b,r),s,L.Query{second_query()},v,s,b)

def after_second(what: Reading,ro: Bool,+e: C.Env,+d: F.Bytes,+s: Reserves,+b: N.U256,+r: F.Reply,+v: F.Reply,+x: N.U256,
      ex: {reading(r) == Read{x} : Reading},ey: {reading(v) == what : Reading}) ->
      Good(second(False{},x,what,ro,b,done),c2(e,d,s,b,r,v),b):
  match what ro:
    case Failed{reason} static: Unit{}
    case Read{y} True{}: Unit{}
    case Read{y} False{}: (({==},{==},ex,ey),{==},{==})
def after_first(what: Reading,+e: C.Env,+d: F.Bytes,+s: Reserves,+b: N.U256,+r: F.Reply,ex: {reading(r) == what : Reading}) ->
      Good(first(False{},what,e,s,b,done),c1(e,d,s,b,r),b):
  match what:
    case Failed{reason}: Unit{}
    case Read{+x}:
      (Unit{},Unit{},+v => accept(B.acceptable(B.limit(),v),v,ack => second(False{},x,reading(ack),U.static(e),b,done),
        c2(e,d,s,b,r,v),b,after_second(reading(v),U.static(e),e,d,s,b,r,v,x,ex,{==})))
def writable(+e: C.Env,+d: F.Bytes,+s: Reserves,+b: N.U256) -> Good(method(False{},Unit{})(e,s,b,done),c0(e,d,s,b),b):
  (Unit{},Unit{},+r => accept(B.acceptable(B.limit(),r),r,ack => first(False{},reading(ack),e,s,b,done),
    c1(e,d,s,b,r),b,after_first(reading(r),e,d,s,b,r,{==})))

def allowed(ok: Bool,+e: C.Env,+d: F.Bytes,+s: Reserves,+b: N.U256) ->
    Good(U.guard(Reserves,F.Bytes,ok,Nil{},method(False{},Unit{}))(e,s,b,done),c0(e,d,s,b),b):
  match ok:
    case False{}: Unit{}
    case True{}: writable(e,d,s,b)
def updates(+e: C.Env,+d: F.Bytes,+s: Reserves,+b: N.U256) -> Good(tree(False{},e,s,b),c0(e,d,s,b),b):
  allowed(Cmp.is_eq(Word.cmp(256n,C.pay(e),P.zero())),e,d,s,b)

def env() -> C.Env: C.Env{addr(51),P.zero(),P.zero(),P.zero(),addr(66),P.zero(),False{}}
def initial() -> Reserves: Reserves{P.zero(),P.zero()}
def one() -> N.U256: WCon{True{},Word.zero(255n)}
def a() -> F.Reply: F.Good{word_bytes(0)}
def b() -> F.Reply: F.Good{word_bytes(1)}
def schedule() -> F.Schedule<Reserves>: F.Answer{a(),F.Answer{b(),F.EndSchedule{}}}
def correct_commits() ->
    {F.finish(Reserves,schedule(),P.zero(),tree(False{},env(),initial(),P.zero()))
     == Some{F.Acct{Reserves{P.zero(),one()},P.zero()}} : Maybe<&2,F.Account<Reserves>>}: {==}
def wrong_commits() ->
    {F.finish(Reserves,schedule(),P.zero(),tree(True{},env(),initial(),P.zero()))
     == Some{F.Acct{Reserves{one(),one()},P.zero()}} : Maybe<&2,F.Account<Reserves>>}: {==}

def answered(-s: Reserves,-q: F.Query,-k: Reserves -> N.U256 -> F.Reply -> F.Run<Reserves>,-c: L.Span<Reserves>,-bal: N.U256,r: F.Reply,
    h: Good(F.Ask{s,q,k},c,bal)) -> Good(k(s,bal,r),L.resume(Reserves,c,s,L.Query{q},r,s,bal),bal):
  (end,inv,answer) = h
  answer(r)
def low(w: N.U256) -> Bool:
  match w:
    case WCon{head,tail}: head
def bit(r: Reading) -> Bool:
  match r:
    case Failed{d}: False{}
    case Read{x}: low(x)
def impossible(h: property(c2(env(),Nil{},initial(),P.zero(),a(),b()),L.Returned{Reserves{one(),one()},Nil{}})) -> Empty:
  (evidence,output) = h
  (q1,q2,x,y) = evidence
  P.incompatible(Equal.sym(Bool,False{},True{},Equal.cong(Reading,Bool,bit,reading(a()),Read{one()},x)))
def second_answer(h: Good(first(True{},Read{P.zero()},env(),initial(),P.zero(),done),
                          c1(env(),Nil{},initial(),P.zero(),a()),P.zero())) -> Empty:
  impossible(answered(initial(),second_query(),
    back => funds => raw => U.resume(Reserves,raw,initial(),P.zero(),ack => st => bal => second(True{},P.zero(),reading(ack),False{},bal,done)),
    c1(env(),Nil{},initial(),P.zero(),a()),P.zero(),b(),h))
def rejects_duplicate(h: Good(tree(True{},env(),initial(),P.zero()),c0(env(),Nil{},initial(),P.zero()),P.zero())) -> Empty:
  second_answer(answered(initial(),first_query(),
    back => funds => raw => U.resume(Reserves,raw,initial(),P.zero(),ack => st => bal => first(True{},reading(ack),env(),st,bal,done)),
    c0(env(),Nil{},initial(),P.zero()),P.zero(),a(),h))

# The pinned Solidity 0.5.16 pair reads the four-byte selector. sync()
# has no argument words; the dispatcher ignores all remaining bytes.
def accepts(ok: Bool) -> Maybe<&2,Unit>:
  match ok:
    case True{}: Some{Unit{}}
    case False{}: None{}
def selector(h: Maybe<&2,ABI.Decoded<4n>>) -> Maybe<&2,Unit>:
  match h:
    case None{}: None{}
    case Some{ABI.ReadBytes{v,tail}}: accepts(Cmp.is_eq(Word.cmp(32n,v,bits(4294363881))))
def decode(d: F.Bytes) -> Maybe<&2,Unit>: selector(ABI.Abi.take(4n,d))
def public_tree(broken: Bool,d: F.Bytes,e: C.Env,s: Reserves,b: N.U256) -> F.Run<Reserves>:
  U.run(Reserves,U.entry(Reserves,Unit,decode,u => U.Nonpayable{method(broken,u)},d),e,s,b)
def shift(-X: Data,-K: X -> Type,-a: X,-b: X,p: {a == b : X},h: K(a)) -> K(b):
  %p : K(_)
  h
def public_updates(+d: F.Bytes,+e: C.Env,+s: Reserves,+b: N.U256,h: {Some{Unit{}} == decode(d) : Maybe<&2,Unit>}) ->
  Good(public_tree(False{},d,e,s,b),c0(e,d,s,b),b):
  shift(Maybe<&2,Unit>,m => Good(U.run(Reserves,U.decoded(Reserves,Unit,m,u => U.Nonpayable{method(False{},u)}),e,s,b),c0(e,d,s,b),b),
    Some{Unit{}},decode(d),h,updates(e,d,s,b))
def sync_bytes(tail: F.Bytes) -> F.Bytes: Con{byte(255),Con{byte(246),Con{byte(202),Con{byte(233),tail}}}}
def sync_input() -> F.Bytes: sync_bytes(Nil{})
def trailing_sync(tail: F.Bytes) -> {decode(sync_bytes(tail)) == Some{Unit{}} : Maybe<&2,Unit>}: {==}
def short_sync() -> {decode(Con{byte(255),Con{byte(246),Con{byte(202),Nil{}}}}) == None{} : Maybe<&2,Unit>}: {==}
def public_commits() ->
    {F.finish(Reserves,schedule(),P.zero(),public_tree(False{},sync_input(),env(),initial(),P.zero()))
     == Some{F.Acct{Reserves{P.zero(),one()},P.zero()}} : Maybe<&2,F.Account<Reserves>>}: {==}
