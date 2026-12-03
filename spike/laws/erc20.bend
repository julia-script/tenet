import Base
import ../certificate/uniform.bend as U
import ../../base/stretch.bend as L
import ./premises.bend as P
import ../../base/chain.bend as C
import ../../base/trace.bend as F
import ../../base/storage.bend as T
import ../../base/map_words.bend as M
import ../../base/numbers.bend as N
import ../../base/runtime.bend as RT
import ../../base/abi.bend as ABI

type Token is Data:
  Token{admin: F.Address,supply: N.U256,balances: M.Table,allowances: T.Trie(160n,M.Table)}

type Call is Data:
  Transfer{dst: F.Address,amount: N.U256}

def balance(s: Token,a: F.Address) -> N.U256:
  match s:
    case Token{admin,supply,ledger,allowances}: M.get(ledger,a)
def store(s: Token,a: F.Address,x: N.U256) -> Token:
  match s:
    case Token{admin,supply,ledger,allowances}: Token{admin,supply,M.put(ledger,a,x),allowances}
def moved(+s: Token,+src: F.Address,+dst: F.Address,+n: N.U256) -> Token:
  +debited = store(s,src,Word.sub(256n,balance(s,src),n))
  store(debited,dst,Word.add(256n,balance(debited,dst),n))

def empty() -> Token: Token{Word.zero(160n),Word.zero(256n),M.empty(),None{}}
def unspecified(s: Token,b: N.U256) -> Type: Unit
def projection(s: Token) -> Unit: Unit{}
# Consume eight low bits at a time and prepend each byte. The final list is
# big endian, as in Solidity ABI. This keeps closed byte comparisons within
# the independent kernel's conversion budget.
def width(n: Nat) -> Nat:
  match n:
    case 0n: 0n
    case 1n+p: 1n+1n+1n+1n+1n+1n+1n+1n+width(p)
def pack(n: Nat,w: Word(width(n)),tail: F.Bytes) -> F.Bytes:
  match n w:
    case 0n WNil{}: tail
    case 1n+p WCon{b0,WCon{b1,WCon{b2,WCon{b3,WCon{b4,WCon{b5,WCon{b6,WCon{b7,rest}}}}}}}}: pack(p,rest,Con{WCon{b0,WCon{b1,WCon{b2,WCon{b3,WCon{b4,WCon{b5,WCon{b6,WCon{b7,WNil{}}}}}}}}},tail})
def bytes(w: N.U256,t: F.Bytes) -> F.Bytes: pack(32n,w,t)
def prefix(v: U32,t: F.Bytes) -> F.Bytes: pack(4n,RT.bits(v),t)
def widen(n: Nat,w: Word(n)) -> Word(Nat.add(n,96n)):
  match n w:
    case 0n WNil{}: Word.zero(96n)
    case 1n+p WCon{b,t}: WCon{b,widen(p,t)}
def pad(a: F.Address) -> N.U256: widen(160n,a)
def null(a: F.Address) -> Bool: Cmp.is_eq(Word.cmp(160n,a,Word.zero(160n)))
def too_little(s: Token,a: F.Address,n: N.U256) -> Bool: Cmp.is_lt(Word.cmp(256n,balance(s,a),n))
def yes() -> F.Bytes: bytes(N.U256.one(),Nil{})
def invalid_sender(a: F.Address) -> F.Bytes: prefix(2529623326,bytes(pad(a),Nil{}))
def invalid_receiver(a: F.Address) -> F.Bytes: prefix(3963891461,bytes(pad(a),Nil{}))
def insufficient(a: F.Address,available: N.U256,n: N.U256) -> F.Bytes:
  prefix(3830502284,bytes(pad(a),bytes(available,bytes(n,Nil{}))))

# keccak256("Transfer(address,address,uint256)") in big-endian 32-bit chunks.
def topic_bytes() -> F.Bytes:
  prefix(3723645613,prefix(467847323,prefix(1774366824,prefix(4231499178,
  prefix(2502666225,prefix(1673830678,prefix(687168077,prefix(4112757743,Nil{}))))))))
def topic_value(t: Maybe<&2,N.U256>) -> N.U256:
  match t:
    case Some{w}: w
    case None{}: Word.zero(256n)
def transfer_log(src: F.Address,dst: F.Address,n: N.U256) -> F.Log:
  F.Log{Con{topic_value(ABI.Abi.word(topic_bytes())),Con{pad(src),Con{pad(dst),Nil{}}}},bytes(n,Nil{})}

# The endpoint and log sequence are specified separately from the transaction.
type Receipt is Data:
  Receipt{outcome: L.End<Token>,events: List<&2,F.Log>}
def rejects(data: F.Bytes) -> Receipt: Receipt{L.Reverted{data},Nil{}}
def expects(value: Bool,sender: Bool,receiver: Bool,short: Bool,ro: Bool,+s: Token,+src: F.Address,+dst: F.Address,+n: N.U256) -> Receipt:
  match value sender receiver short ro:
    case True{} any a b c: rejects(Nil{})
    case False{} True{} a b c: rejects(invalid_sender(src))
    case False{} False{} True{} a b: rejects(invalid_receiver(dst))
    case False{} False{} False{} True{} a: rejects(insufficient(src,balance(s,src),n))
    case False{} False{} False{} False{} True{}: rejects(Nil{})
    case False{} False{} False{} False{} False{}:
      Receipt{L.Returned{moved(s,src,dst,n),yes()},Con{transfer_log(src,dst,n),Nil{}}}

def logs(c: L.Span<Token>) -> List<&2,F.Log>:
  match c:
    case L.Span{e,d,initial,funds,start,balance,h,ls}: ls
def agrees(r: Receipt,c: L.Span<Token>,end: L.End<Token>) -> Type:
  {Receipt{end,logs(c)} == r : Receipt}

# The positive code performs both balance updates in sender-then-receiver
# order. A self transfer credits the balance after the debit. Only the order
# of the receiver and balance guards differs in the negative control.
def complete(ro: Bool,+s: Token,+src: F.Address,+dst: F.Address,+n: N.U256,b: N.U256,
             k: F.Bytes -> Token -> N.U256 -> F.Run<Token>) -> F.Run<Token>:
  match ro:
    case True{}: F.Stop{Nil{}}
    case False{}:
      +first = store(s,src,Word.sub(256n,balance(s,src),n))
      second = store(first,dst,Word.add(256n,balance(first,dst),n))
      F.Logged{transfer_log(src,dst,n),k(yes(),second,b)}
def checked(sender: Bool,swap: Bool,receiver: Bool,short: Bool,ro: Bool,+s: Token,+src: F.Address,+dst: F.Address,+n: N.U256,b: N.U256,
            k: F.Bytes -> Token -> N.U256 -> F.Run<Token>) -> F.Run<Token>:
  match sender swap receiver short:
    case True{} a c d: F.Stop{invalid_sender(src)}
    case False{} False{} True{} a: F.Stop{invalid_receiver(dst)}
    case False{} True{} a True{}: F.Stop{insufficient(src,balance(s,src),n)}
    case False{} True{} True{} False{}: F.Stop{invalid_receiver(dst)}
    case False{} False{} False{} True{}: F.Stop{insufficient(src,balance(s,src),n)}
    case False{} any False{} False{}: complete(ro,s,src,dst,n,b,k)
def transfer(+swap: Bool,+dst: F.Address,+n: N.U256) -> U.Tx(Token,F.Bytes):
  +e => +s => b => k =>
    +src = U.caller(e)
    checked(null(src),swap,null(dst),too_little(s,src,n),U.static(e),s,src,dst,n,b,k)
def method(swap: Bool,call: Call) -> U.Method<Token>:
  match call:
    case Transfer{dst,n}: U.Nonpayable{transfer(swap,dst,n)}
def finish(data: F.Bytes,s: Token,b: N.U256) -> F.Run<Token>: F.Over{s,data}

def cases(sender: Bool,receiver: Bool,short: Bool,ro: Bool,+s: Token,+src: F.Address,+dst: F.Address,+n: N.U256,
          +b: N.U256,e: C.Env,d: F.Bytes) ->
  L.Local(Token,Unit,unspecified,projection,agrees(expects(False{},sender,receiver,short,ro,s,src,dst,n)),
    checked(sender,False{},receiver,short,ro,s,src,dst,n,b,finish),L.open(Token,e,d,s,b),b):
  match sender receiver short ro:
    case True{} a c f: {==}
    case False{} True{} a c: {==}
    case False{} False{} True{} a: {==}
    case False{} False{} False{} True{}: {==}
    case False{} False{} False{} False{}: {==}

def specification(+s: Token,+e: C.Env,+dst: F.Address,+n: N.U256) -> Receipt:
  +src = U.caller(e)
  expects(Bool.not(RT.zero(C.pay(e))),null(src),null(dst),too_little(s,src,n),U.static(e),s,src,dst,n)

def dispatched(zero_value: Bool,+s: Token,+b: N.U256,+e: C.Env,+d: F.Bytes,+dst: F.Address,+n: N.U256) ->
  L.Local(Token,Unit,unspecified,projection,agrees(expects(Bool.not(zero_value),null(U.caller(e)),null(dst),too_little(s,U.caller(e),n),U.static(e),s,U.caller(e),dst,n)),
    U.guard(Token,F.Bytes,zero_value,Nil{},transfer(False{},dst,n))(e,s,b,finish),L.open(Token,e,d,s,b),b):
  match zero_value:
    case False{}: {==}
    case True{}: cases(null(U.caller(e)),null(dst),too_little(s,U.caller(e),n),U.static(e),s,U.caller(e),dst,n,b,e,d)

def transfer_cases(+s: Token,+b: N.U256,+e: C.Env,+d: F.Bytes,+dst: F.Address,+n: N.U256) ->
  L.Local(Token,Unit,unspecified,projection,agrees(specification(s,e,dst,n)),
    U.run(Token,U.step(Token,Call,method(False{}),Transfer{dst,n}),e,s,b),L.open(Token,e,d,s,b),b):
  dispatched(RT.zero(C.pay(e)),s,b,e,d,dst,n)

# Decode only the transfer selector (a9059cbb). Solidity's static-argument
# decoding accepts extra calldata, rejects truncated words and dirty addresses.
def call_words(dst: Maybe<&2,F.Address>,n: Maybe<&2,ABI.Decoded<32n>>) -> Maybe<&2,Call>:
  match dst n:
    case Some{a} Some{ABI.ReadBytes{amount,tail}}: Some{Transfer{a,amount}}
    case other rest: None{}
def recipient(r: Maybe<&2,ABI.Decoded<32n>>) -> Maybe<&2,Call>:
  match r:
    case Some{ABI.ReadBytes{w,tail}}: call_words(RT.address(w),ABI.Abi.take(32n,tail))
    case None{}: None{}
def selector(ok: Bool,tail: F.Bytes) -> Maybe<&2,Call>:
  match ok:
    case True{}: recipient(ABI.Abi.take(32n,tail))
    case False{}: None{}
def head_word(r: Maybe<&2,ABI.Decoded<4n>>) -> Maybe<&2,Call>:
  match r:
    case Some{ABI.ReadBytes{w,tail}}: selector(U32.is_eq(U32{w},2835717307),tail)
    case None{}: None{}
def decode(d: F.Bytes) -> Maybe<&2,Call>: head_word(ABI.Abi.take(4n,d))
def decoded_receipt(call: Maybe<&2,Call>,s: Token,e: C.Env) -> Receipt:
  match call:
    case None{}: rejects(Nil{})
    case Some{Transfer{dst,n}}: specification(s,e,dst,n)
def for_call(+call: Maybe<&2,Call>,+s: Token,+b: N.U256,+e: C.Env,+d: F.Bytes) ->
  L.Local(Token,Unit,unspecified,projection,agrees(decoded_receipt(call,s,e)),
    U.run(Token,U.decoded(Token,Call,call,method(False{})),e,s,b),L.open(Token,e,d,s,b),b):
  match call:
    case None{}: {==}
    case Some{Transfer{+dst,+n}}: transfer_cases(s,b,e,d,dst,n)
def for_entry(+s: Token,+b: N.U256,+e: C.Env,+d: F.Bytes) ->
  L.Local(Token,Unit,unspecified,projection,agrees(decoded_receipt(decode(d),s,e)),
    U.run(Token,U.entry(Token,Call,decode,method(False{}),d),e,s,b),L.open(Token,e,d,s,b),b):
  for_call(decode(d),s,b,e,d)

# A caller with a zero token balance transfers one token to address zero.
# The two applicable custom errors disagree at bit 3 of the first ABI byte.
def bit3(w: Word(8n)) -> Bool:
  match w:
    case WCon{a,WCon{b,WCon{c,WCon{x,rest}}}}: x
def distinguish(out: L.End<Token>) -> Bool:
  match out:
    case L.Reverted{Con{w,tail}}: bit3(w)
    case other: False{}
def origin() -> F.Address: Word.inc(160n,Word.zero(160n))
def context() -> C.Env:
  C.Env{origin(),P.zero(),P.zero(),P.zero(),Word.zero(160n),P.zero(),False{}}
def zeros(n: Nat,tail: F.Bytes) -> F.Bytes:
  match n:
    case 0n: tail
    case 1n+p: Con{Word.zero(8n),zeros(p,tail)}
def calldata_with(tail: F.Bytes) -> F.Bytes:
  prefix(2835717307,zeros(63n,Con{WCon{True{},Word.zero(7n)},tail}))
def calldata() -> F.Bytes: calldata_with(Nil{})
def selected() -> Maybe<&2,Call>: Some{Transfer{Word.zero(160n),N.U256.one()}}
def trailing_bytes(tail: F.Bytes) -> {decode(calldata_with(tail)) == selected() : Maybe<&2,Call>}: {==}
def bad_obligation() -> Type:
  L.Local(Token,Unit,unspecified,projection,agrees(decoded_receipt(decode(calldata()),empty(),context())),
    U.run(Token,U.entry(Token,Call,decode,method(True{}),calldata()),context(),empty(),P.zero()),
    L.open(Token,context(),calldata(),empty(),P.zero()),P.zero())
def outcome(r: Receipt) -> L.End<Token>:
  match r:
    case Receipt{end,events}: end
def reported() -> L.End<Token>: L.Reverted{insufficient(origin(),P.zero(),N.U256.one())}
def required() -> L.End<Token>: L.Reverted{invalid_receiver(Word.zero(160n))}
def refuted(h: bad_obligation()) -> Empty:
  P.incompatible(Equal.sym(Bool,False{},True{},Equal.cong(Receipt,Bool,r => distinguish(outcome(r)),
    Receipt{reported(),Nil{}},Receipt{required(),Nil{}},h)))
