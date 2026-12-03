import Base
import ../certificate/uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/map_words.bend as M
import ../../base/runtime.bend as R
import ../../base/abi.bend as ABI
import ../../base/reply_bounds.bend as B
import ../../base/stretch.bend as L
import ./premises.bend as P

# Gas forwarding is outside F.Request. The separate Cancun test checks the
# recipient's 2300 gas and revert bytes against DappHub WETH9. This book
# checks the accounting, target, data, logs and both resumed results.
type Account is Data:
  Ledger{credits: M.Table,allowances: M.NestedTable}
type Method is Data:
  Withdraw{amount: N.U256}
  Supply{}
  Deposit{}
def zero() -> N.U256: Word.zero(256n)
def hold(s: Account,who: F.Address) -> N.U256:
  match s:
    case Ledger{m,limits}: M.get(m,who)
def debit(s: Account,+who: F.Address,v: N.U256) -> Account:
  match s:
    case Ledger{+m,limits}: Ledger{M.put(m,who,Word.sub(256n,M.get(m,who),v)),limits}
def paid(e: C.Env) -> Bool: Cmp.is_eq(Word.cmp(256n,C.pay(e),zero()))
def enough(v: N.U256,have: N.U256) -> Bool: Bool.not(Cmp.is_lt(Word.cmp(256n,have,v)))
def eligible(+e: C.Env,+s: Account,+b: N.U256,+v: N.U256) -> Bool:
  Bool.and(Bool.not(U.static(e)),Bool.and(enough(v,hold(s,U.caller(e))),enough(v,b)))
def tag() -> N.U256:
  R.word_or(ABI.Abi.word(R.prefix(2144293676,R.prefix(368092891,R.prefix(198627552,R.prefix(952018717,
    R.prefix(819464391,R.prefix(3649876927,R.prefix(1919461723,R.prefix(4110949221,Nil{}))))))))),zero())
def note(who: F.Address,v: N.U256) -> F.Log:
  F.Log{Con{tag(),Con{R.wide(who),Nil{}}},R.bytes(v,Nil{})}
def req(who: F.Address,v: N.U256) -> F.Request: F.Request{who,v,Nil{}}
def done(x: F.Bytes,s: Account,b: N.U256) -> F.Run<Account>: F.Over{s,x}
def received(who: F.Address,v: N.U256,s: Account,b: N.U256,r: F.Reply,k: F.Bytes -> Account -> N.U256 -> F.Run<Account>) -> F.Run<Account>:
  match r:
    case F.Good{x}: F.Logged{note(who,v),k(Nil{},s,b)}
    case F.Bad{x}: F.Stop{x}
def withdraw(ok: Bool,+who: F.Address,+v: N.U256,s: Account,b: N.U256,k: F.Bytes -> Account -> N.U256 -> F.Run<Account>) -> F.Run<Account>:
  match ok:
    case False{}: F.Stop{Nil{}}
    case True{}:
      U.yield_mode(Account,False{},debit(s,who,v),b,req(who,v),
        ack => back => funds => received(who,v,back,funds,ack,k))
def action(+v: N.U256) -> C.Tx(Account,F.Bytes):
  +e => +s => +b => k => withdraw(eligible(e,s,b,v),U.caller(e),v,s,b,k)
# The deposit arm is used by the concrete nested-frame witness below.
def deposit_note(who: F.Address,v: N.U256) -> F.Log:
  +sig = R.word_or(ABI.Abi.word(R.prefix(3791649988,R.prefix(2453472437,R.prefix(1509216922,R.prefix(2348575962,R.prefix(82533133,R.prefix(1011222353,R.prefix(3258985564,R.prefix(1556680860,Nil{}))))))))),zero())
  F.Log{Con{sig,Con{R.wide(who),Nil{}}},R.bytes(v,Nil{})}
def credit(s: Account,+who: F.Address,v: N.U256) -> Account:
  match s:
    case Ledger{+m,a}: Ledger{M.put(m,who,Word.add(256n,M.get(m,who),v)),a}
def deposit(static: Bool,+who: F.Address,+v: N.U256,s: Account,b: N.U256,k: F.Bytes -> Account -> N.U256 -> F.Run<Account>) -> F.Run<Account>:
  match static:
    case True{}: F.Stop{Nil{}}
    case False{}: F.Logged{deposit_note(who,v),k(Nil{},credit(s,who,v),b)}
def method(call: Method) -> U.Method<Account>:
  match call:
    case Supply{}:
      U.Nonpayable{C.Tx.bind(Account,N.U256,F.Bytes,U.balance(Account),b => C.Tx.pure(Account,F.Bytes,R.bytes(b,Nil{})))}
    case Withdraw{v}: U.Nonpayable{action(v)}
    case Deposit{}: U.Payable{+e => s => b => k => deposit(U.static(e),U.caller(e),C.pay(e),s,b,k)}
# A solc 0.4.26 static argument is a CALLDATALOAD. It right-pads the
# last word and does not reject extra trailing bytes after the last argument.
def legacy_bytes(n: Nat,data: F.Bytes) -> F.Bytes:
  match n data:
    case 0n any: Nil{}
    case 1n+p Nil{}: ABI.Abi.zeros(1n+p)
    case 1n+p Con{head,tail}: Con{head,legacy_bytes(p,tail)}
def argument(data: F.Bytes) -> N.U256: R.word_or(ABI.Abi.word(legacy_bytes(32n,data)),zero())
def select(+id: Word(32n),+xs: F.Bytes) -> Maybe<&2,Method>:
  Bool.pick(Maybe<&2,Method>,Cmp.is_eq(Word.cmp(32n,id,R.bits(404098525))),Some{Supply{}},
    Bool.pick(Maybe<&2,Method>,Cmp.is_eq(Word.cmp(32n,id,R.bits(773487949))),Some{Withdraw{argument(xs)}},Bool.pick(Maybe<&2,Method>,Cmp.is_eq(Word.cmp(32n,id,R.bits(3504541104))),Some{Deposit{}},None{})))
def decode(data: F.Bytes) -> Maybe<&2,Method>:
  R.selector(Maybe<&2,Method>,ABI.Abi.take(4n,data),select,None{})
def entry(s: Account,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Account>:
  U.run(Account,U.entry(Account,Method,decode,method,d),e,s,b)

def mark(s: Account) -> Unit: Unit{}
def any_account(s: Account,b: N.U256) -> Type: Unit
def Logs() -> Data: List<&2,F.Log>
def same(end: L.End<Account>,want: L.End<Account>,logs: Logs,wanted: Logs) -> Type:
  ({end == want : L.End<Account>} & {logs == wanted : Logs})
def beginning(ok: Bool,s: Account,+who: F.Address,+v: N.U256,end: L.End<Account>,logs: Logs) -> Type:
  match ok:
    case False{}: same(end,L.Reverted{Nil{}},logs,Nil{})
    case True{}: same(end,L.Issued{debit(s,who,v),L.Call{req(who,v)}},logs,Nil{})
def good(ok: Bool,s: Account,who: F.Address,v: N.U256,end: L.End<Account>,logs: Logs) -> Type:
  match ok:
    case True{}: same(end,L.Returned{s,Nil{}},logs,Con{note(who,v),Nil{}})
    case False{}: same(end,L.Reverted{Nil{}},logs,Nil{})
def bad(ok: Bool,x: F.Bytes,end: L.End<Account>,logs: Logs) -> Type:
  match ok:
    case True{}: same(end,L.Reverted{x},logs,Nil{})
    case False{}: same(end,L.Reverted{Nil{}},logs,Nil{})
def expect(ok: Bool,who: F.Address,v: N.U256,c: L.Span<Account>,end: L.End<Account>) -> Type:
  match c:
    case L.Span{e,d,i,f,s,b,h,ls}:
      match h:
        case L.First{}: beginning(ok,s,who,v,end,ls)
        case L.Resume{prior,start,funds,logs,out,edge,F.Good{+x}}: good(B.allowed(B.limit(),x),s,who,v,end,ls)
        case L.Resume{prior,start,funds,logs,out,edge,F.Bad{+x}}: bad(B.allowed(B.limit(),x),x,end,ls)
def shift(-A: Type,-P: A -> Type,-x: A,-y: A,eq: {x == y : A},p: P(x)) -> P(y):
  %eq : P(_)
  p
def opening(e: C.Env,d: F.Bytes,s: Account,b: N.U256) -> L.Span<Account>: L.open(Account,e,d,s,b)
def checked(predicate: L.Law(Account),r: F.Run<Account>,c: L.Span<Account>,b: N.U256) -> Type:
  L.Local(Account,Unit,any_account,mark,predicate,r,c,b)

def resumed(+e: C.Env,d: F.Bytes,+s: Account,b: N.U256,+who: F.Address,+v: N.U256,r: F.Reply,back: Account,funds: N.U256) -> L.Span<Account>:
  L.resume(Account,opening(e,d,s,b),debit(s,who,v),L.Call{req(who,v)},r,back,funds)
def good_local(flag: Bool,+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,+who: F.Address,+v: N.U256,+back: Account,+funds: N.U256,+x: F.Bytes,
    eq: {flag == B.allowed(B.limit(),x) : Bool}) ->
    checked(expect(True{},who,v),B.choose(Account,flag,F.Good{x},ack => received(who,v,back,funds,ack,done)),
            resumed(e,d,s,b,who,v,F.Good{x},back,funds),funds):
  match flag:
    case True{}:
      shift(Bool,f => good(f,back,who,v,L.Returned{back,Nil{}},Con{note(who,v),Nil{}}),True{},B.allowed(B.limit(),x),eq,({==},{==}))
    case False{}:
      shift(Bool,f => good(f,back,who,v,L.Reverted{Nil{}},Nil{}),False{},B.allowed(B.limit(),x),eq,({==},{==}))
def bad_local(flag: Bool,+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,+who: F.Address,+v: N.U256,+x: F.Bytes,
    eq: {flag == B.allowed(B.limit(),x) : Bool}) ->
    checked(expect(True{},who,v),B.choose(Account,flag,F.Bad{x},ack => received(who,v,debit(s,who,v),b,ack,done)),
            resumed(e,d,s,b,who,v,F.Bad{x},debit(s,who,v),b),b):
  match flag:
    case True{}:
      shift(Bool,f => bad(f,x,L.Reverted{x},Nil{}),True{},B.allowed(B.limit(),x),eq,({==},{==}))
    case False{}:
      shift(Bool,f => bad(f,x,L.Reverted{Nil{}},Nil{}),False{},B.allowed(B.limit(),x),eq,({==},{==}))
def withdrawal(ok: Bool,+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,+who: F.Address,+v: N.U256) ->
    checked(expect(ok,who,v),withdraw(ok,who,v,s,b,done),opening(e,d,s,b),b):
  match ok:
    case False{}: ({==},{==})
    case True{}:
      (({==},{==}),can => Unit{},
       can => +back => +funds => inv => same_mark => +x =>
         good_local(B.allowed(B.limit(),x),e,d,s,b,who,v,back,funds,x,{==}),
       +x => bad_local(B.allowed(B.limit(),x),e,d,s,b,who,v,x,{==}))

def value_local(ok: Bool,+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,+v: N.U256) ->
    checked(expect(Bool.and(ok,eligible(e,s,b,v)),U.caller(e),v),U.run(Account,U.guard(Account,F.Bytes,ok,Nil{},action(v)),e,s,b),opening(e,d,s,b),b):
  match ok:
    case False{}: ({==},{==})
    case True{}: withdrawal(eligible(e,s,b,v),e,d,s,b,U.caller(e),v)

def proved_withdraw(+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,+v: N.U256,h: {Some{Withdraw{v}} == decode(d) : Maybe<&2,Method>}) ->
    checked(expect(Bool.and(paid(e),eligible(e,s,b,v)),U.caller(e),v),entry(s,b,e,d),opening(e,d,s,b),b):
  shift(Maybe<&2,Method>,m => checked(expect(Bool.and(paid(e),eligible(e,s,b,v)),U.caller(e),v),
    U.run(Account,U.decoded(Account,Method,m,method),e,s,b),opening(e,d,s,b),b),
    Some{Withdraw{v}},decode(d),h,value_local(paid(e),e,d,s,b,v))

def supply_read() -> C.Tx(Account,F.Bytes):
  C.Tx.bind(Account,N.U256,F.Bytes,U.balance(Account),b => C.Tx.pure(Account,F.Bytes,R.bytes(b,Nil{})))
def supply_law(ok: Bool,c: L.Span<Account>,end: L.End<Account>) -> Type:
  match ok c:
    case False{} L.Span{e,d,i,f,s,b,h,ls}: same(end,L.Reverted{Nil{}},ls,Nil{})
    case True{} L.Span{e,d,i,f,s,b,h,ls}: same(end,L.Returned{s,R.bytes(b,Nil{})},ls,Nil{})
def view_local(ok: Bool,+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256) ->
    checked(supply_law(ok),U.run(Account,U.guard(Account,F.Bytes,ok,Nil{},supply_read()),e,s,b),opening(e,d,s,b),b):
  match ok:
    case False{}: ({==},{==})
    case True{}: ({==},{==})
def proved_view(+e: C.Env,+d: F.Bytes,+s: Account,+b: N.U256,h: {Some{Supply{}} == decode(d) : Maybe<&2,Method>}) ->
    checked(supply_law(paid(e)),entry(s,b,e,d),opening(e,d,s,b),b):
  shift(Maybe<&2,Method>,m => checked(supply_law(paid(e)),U.run(Account,U.decoded(Account,Method,m,method),e,s,b),opening(e,d,s,b),b),
    Some{Supply{}},decode(d),h,view_local(paid(e),e,d,s,b))

def one() -> N.U256: Word.inc(256n,zero())
def account() -> F.Address: Word.inc(160n,Word.zero(160n))
def empty() -> Account: Ledger{M.empty(),None{}}
def start() -> Account: credit(empty(),account(),one())
def env(v: N.U256) -> C.Env: C.Env{account(),v,zero(),zero(),Word.zero(160n),zero(),False{}}
def supply_data() -> F.Bytes: R.prefix(404098525,Nil{})
def deposit_data() -> F.Bytes: R.prefix(3504541104,Nil{})
def withdraw_data() -> F.Bytes: R.prefix(773487949,R.bytes(one(),Nil{}))

# Forced ETH changes this view without minting any credit.
def gift_commits() -> C.Valid(Account,entry,C.Forced{one(),C.EndBatch{}},empty(),zero(),C.Batch{},empty(),one()):
  ({==},{==},{==})
def gift_view() -> checked(supply_law(True{}),entry(empty(),one(),env(zero()),supply_data()),opening(env(zero()),supply_data(),empty(),one()),one()):
  proved_view(env(zero()),supply_data(),empty(),one(),{==})

# S1 omits the stipend and consequently overapproximates the permitted callbacks.
# In this model the receiver deposits one during the withdrawal of one.
def deposit_batch() -> C.Script<Account>:
  C.Invoke{env(one()),deposit_data(),start(),one(),C.SkipLog{C.ReturnFrame{}},C.EndBatch{}}
def withdrawal_frame() -> C.Script<Account>:
  C.PaidBack{start(),one(),zero(),Nil{},deposit_batch(),C.SkipLog{C.ReturnFrame{}}}
def nested_exec() -> C.Valid(Account,entry,withdrawal_frame(),start(),one(),C.Frame{entry(start(),one(),env(zero()),withdraw_data())},start(),one()):
  ({==},({==},({==},{==}),({==},{==})),{==},({==},{==}))
def schedule() -> F.Schedule<Account>:
  F.Succeed{start(),one(),Nil{},F.Tick{F.EndSchedule{}}}
def wrong(result: Maybe<&2,F.Account<Account>>) -> Type:
  match result:
    case Some{F.Acct{s,b}}: {hold(s,account()) == zero() : N.U256}
    case None{}: Unit
def low(w: N.U256) -> Bool:
  match w:
    case WCon{bit,rest}: bit
def whole_call_refuted(h: wrong(F.finish(Account,schedule(),one(),entry(start(),one(),env(zero()),withdraw_data())))) -> Empty:
  P.incompatible(Equal.cong(N.U256,Bool,low,one(),zero(),h))


def short_withdraw() -> {decode(R.prefix(773487949,Nil{})) == Some{Withdraw{zero()}} : Maybe<&2,Method>}:
  {==}
def trailing_withdraw() -> {decode(R.prefix(773487949,R.bytes(one(),Con{Word.zero(8n),Nil{}}))) == Some{Withdraw{one()}} : Maybe<&2,Method>}:
  {==}
