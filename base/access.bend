import Base
import ./abi.bend as Abi
import ./chain.bend as C
import ./uniform.bend as U
import ./trace.bend as F
import ./checked_words.bend as W
import ./shifts.bend as Shifts
import ./division.bend as Div
import ./dispatch.bend as D
import ./numbers.bend as N
import ./runtime.bend as R

# A distinct field type keeps the EVM storage bank visible in a checked book.
type TransientSlot<-A: Data> is Data:
  TransientSlot{value: A}

def transient_value(-A: Data,slot: TransientSlot<A>) -> A:
  match slot:
    case TransientSlot{x}: x

# Pure subexpressions of a statement see one environment and the state
# at that statement. The next bind observes all preceding writes.
type Frame is Data:
  Frame{env: C.Env, balance: N.U256}
def environment(frame: Frame) -> C.Env:
  match frame:
    case Frame{e,b}: e
def balance(frame: Frame) -> N.U256:
  match frame:
    case Frame{e,b}: b
def context(-S: Data) -> C.Tx(S,Frame):
  C.Tx.bind(S,C.Env,Frame,U.environment(S,C.Env,e => e),env =>
    C.Tx.bind(S,N.U256,Frame,U.balance(S),b => C.Tx.pure(S,Frame,Frame{env,b})))
def inspect(-S: Data,-A: Type,f: Frame -> S -> A) -> C.Tx(S,A):
  C.Tx.bind(S,Frame,A,context(S),frame => U.read(S,A,s => f(frame,s)))
def assign(-S: Data,f: Frame -> S -> S) -> C.Tx(S,Unit):
  C.Tx.bind(S,Frame,Unit,context(S),frame => U.write(S,s => f(frame,s)))
def require_le(-S: Data,+lo: N.U256,+hi: N.U256,reason: F.Bytes) -> C.Tx(S,W.Bound(lo,hi)):
  W.need(C.Tx(S,W.Bound(lo,hi)),lo,hi,U.halt(S,W.Bound(lo,hi),reason),
    h => C.Tx.pure(S,W.Bound(lo,hi),h))
def require(-S: Data,test: Frame -> S -> Bool,reason: F.Bytes) -> C.Tx(S,Unit):
  C.Tx.bind(S,Bool,Unit,inspect(S,Bool,test),ok => U.guard(S,Unit,ok,reason,C.Tx.pure(S,Unit,Unit{})))

# Both expressions see the same active frame and state. Neither read yields or writes.
def require_from(-S: Data,test: Frame -> S -> Bool,reason: Frame -> S -> F.Bytes) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Bytes,Unit,inspect(S,F.Bytes,reason),why => require(S,test,why))

def fit(-S: Data,checked: W.GuardedWord) -> C.Tx(S,N.U256):
  match checked:
    case W.GuardedWord{result,ok}: U.guard(S,N.U256,ok,R.panic(),C.Tx.pure(S,N.U256,result))

def emit(-S: Data,get: Frame -> S -> F.Log) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Log,Unit,inspect(S,F.Log,get),event => U.emit(S,event))

def send(-S: Data,target: Frame -> S -> F.Address,amount: Frame -> S -> N.U256) -> C.Tx(S,Unit):
  C.Tx.bind(S,F.Address,Unit,inspect(S,F.Address,target),to =>
    C.Tx.bind(S,N.U256,Unit,inspect(S,N.U256,amount),value => U.send(S,to,value)))

def try_send_stipend(-S: Data,target: Frame -> S -> F.Address,amount: Frame -> S -> N.U256) -> C.Tx(S,F.Reply):
  C.Tx.bind(S,F.Address,F.Reply,inspect(S,F.Address,target),to =>
    C.Tx.bind(S,N.U256,F.Reply,inspect(S,N.U256,amount),value => U.try_send_stipend(S,to,value)))

def try_send(-S: Data,target: Frame -> S -> F.Address,amount: Frame -> S -> N.U256) -> C.Tx(S,F.Reply):
  C.Tx.bind(S,F.Address,F.Reply,inspect(S,F.Address,target),to =>
    C.Tx.bind(S,N.U256,F.Reply,inspect(S,N.U256,amount),value => U.try_call(S,F.Request{to,value,Nil{}})))
def reply_case(-S: Data,reply: F.Reply,good: F.Bytes -> C.Tx(S,F.Bytes),bad: F.Bytes -> C.Tx(S,F.Bytes)) -> C.Tx(S,F.Bytes):
  match reply:
    case F.Good{data}: good(data)
    case F.Bad{reason}: bad(reason)

# Resume at the post-call frame and produce the declared binder type.
def reply_value(-S: Data,-A: Data,reply: F.Reply,good: F.Bytes -> C.Tx(S,A),bad: F.Bytes -> C.Tx(S,A)) -> C.Tx(S,A):
  match reply:
    case F.Good{data}: good(data)
    case F.Bad{reason}: bad(reason)

# A checked arithmetic failure returns the bytes from its source helper.
def fit_or(-S: Data,checked: W.GuardedWord,reason: F.Bytes) -> C.Tx(S,N.U256):
  match checked:
    case W.GuardedWord{result,ok}: U.guard(S,N.U256,ok,reason,C.Tx.pure(S,N.U256,result))

def binary(-S: Data,f: N.U256 -> N.U256 -> C.Tx(S,N.U256),left: C.Tx(S,N.U256),right: C.Tx(S,N.U256)) -> C.Tx(S,N.U256):
  C.Tx.bind(S,N.U256,N.U256,left,x => C.Tx.bind(S,N.U256,N.U256,right,y => f(x,y)))

# Read a big-endian prefix. Missing bytes at the right are zero, and trailing bytes are skipped.
def prefix_word(n: Nat,bs: F.Bytes) -> Word(Abi.Abi.width(n)):
  match n:
    case 0n: WNil{}
    case 1n++p:
      match bs:
        case Nil{}: Word.zero(Abi.Abi.width(1n+p))
        case Con{h,t}: Abi.Abi.join(Abi.Abi.width(p),prefix_word(p,t),h)

# Solidity 0.5.x's ABI decoder v1 reads the first word and permits trailing bytes.
def v1_prefix(decoded: Maybe<&2,Abi.Decoded<32n>>) -> Maybe<&2,N.U256>:
  match decoded:
    case None{}: None{}
    case Some{Abi.ReadBytes{w,rest}}: Some{w}
def v1_word(bs: F.Bytes) -> Maybe<&2,N.U256>:
  v1_prefix(Abi.Abi.take(32n,bs))

# An address returned through the v1 decoder uses the low 160 bits of that word.
def v1_low(value: Maybe<&2,N.U256>) -> Maybe<&2,F.Address>:
  match value:
    case None{}: None{}
    case Some{w}: Some{N.Word.low(160n,N.U256.num(w))}
def v1_address(bs: F.Bytes) -> Maybe<&2,F.Address>:
  v1_low(v1_word(bs))

# Solidity ignores all success bytes when the declared method returns nothing.
def v1_unit(bs: F.Bytes) -> Maybe<&2,Unit>: Some{Unit{}}

# Restoring division needs only k bits of remainder for a k-bit divisor. The
# highest k-1 dividend bits fit in that remainder before any quotient bit is set.
type Dividend<-bits: Nat,-k: Nat> is Data:
  Dividend{low: Word(bits),seed: Word(k)}
def low_bit(-n: Nat,-k: Nat,bit: Bool,d: Dividend<n,k>) -> Dividend<1n+n,k>:
  match d:
    case Dividend{lo,hi}: Dividend{WCon{bit,lo},hi}
def separate(remaining: Nat,n: Nat,w: Word(n),+k: Nat) -> Dividend<remaining,k>:
  match remaining n:
    case 0n p: Dividend{WNil{},Div.pad_quotient(k,p,w)}
    case 1n+p 0n: Dividend{Word.zero(1n+p),Word.zero(k)}
    case 1n+p 1n+h:
      match w:
        case WCon{bit,rest}: low_bit(p,k,bit,separate(p,h,rest,k))
def quotient_bit(-p: Nat,+k: Nat,+b: Word(k),bit: Bool,qr: Word(p) & Word(k)) -> Word(1n+p) & Word(k):
  (q,r) = qr
  Div.ones_shifted(p,k,q,b,Word.shl.out(k,bit,r))
def quotient_bits(n: Nat,low: Word(n),+k: Nat,+b: Word(k),seed: Word(k)) -> Word(n) & Word(k):
  match n:
    case 0n: (WNil{},seed)
    case 1n+p:
      match low:
        case WCon{bit,tail}: quotient_bit(p,k,b,bit,quotient_bits(p,tail,k,b,seed))
def finish_div(+n: Nat,+k: Nat,b: Word(k),d: Dividend<n,k>) -> N.U256:
  match d:
    case Dividend{lo,seed}: Div.ones_first(n,k,quotient_bits(n,lo,k,b,seed))
def trimmed_div(a: Div.Divisor,+k: Nat,b: Word(k)) -> N.U256:
  match a:
    case Div.ZeroDivisor{}: Word.zero(256n)
    case Div.PositiveDivisor{+n,w}:
      +steps = Nat.sub(1n+n,k)
      finish_div(steps,k,b,separate(steps,n,w,k))
def choose_div(a: N.U256,b: Div.Divisor,otherwise: N.U256) -> N.U256:
  match b:
    case Div.ZeroDivisor{}: otherwise
    case Div.PositiveDivisor{k,w}: trimmed_div(Div.trim(256n,a),k,w)
def div_or(a: N.U256,b: N.U256,otherwise: N.U256) -> N.U256:
  choose_div(a,Div.trim(256n,b),otherwise)

def apply_word(-S: Data,f: @+a: N.U256 -> N.U256,input: C.Tx(S,N.U256)) -> C.Tx(S,N.U256):
  C.Tx.bind(S,N.U256,N.U256,input,a => C.Tx.pure(S,N.U256,f(a)))

# Multiply significant bits before retaining the low 256. Shifting a Positive
# constructs one bit regardless of how many high bits the 256-bit word has.
def positive_product(a: N.Positive,+b: N.Positive) -> N.Positive:
  match a:
    case N.OneBit{}: b
    case N.EvenBit{p}: N.EvenBit{positive_product(p,b)}
    case N.OddBit{p}: N.Positive.add(b,N.EvenBit{positive_product(p,b)})
def natural_product(a: N.Num,b: N.Num) -> N.Num:
  match a b:
    case N.NZero{} other: N.NZero{}
    case N.NPos{x} N.NZero{}: N.NZero{}
    case N.NPos{x} N.NPos{y}: N.NPos{positive_product(x,y)}
def mul_wrap(a: N.U256,b: N.U256) -> N.U256:
  N.Word.low(256n,natural_product(N.U256.num(a),N.U256.num(b)))

def min_word(-S: Data,left: C.Tx(S,N.U256),right: C.Tx(S,N.U256)) -> C.Tx(S,N.U256):
  C.Tx.bind(S,N.U256,N.U256,left,+a => C.Tx.bind(S,N.U256,N.U256,right,+b => C.Tx.pure(S,N.U256,Bool.pick(N.U256,Cmp.is_le(Word.cmp(256n,a,b)),a,b))))

def saturating_sub(+a: N.U256,+b: N.U256) -> N.U256:
  Bool.pick(N.U256,Cmp.is_lt(Word.cmp(256n,a,b)),Word.zero(256n),Word.sub(256n,a,b))
