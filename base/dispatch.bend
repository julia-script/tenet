import Base
import ./signed.bend as Signed
import ./bytes32.bend as Digest
import ./cancel.bend as Counter
import ./boolean_abi.bend as Flags
import ./abi.bend as A
import ./trace.bend as F
import ./numbers.bend as N
import ./runtime.bend as R

# Each decoder consumes exactly its own argument spine. A selector is decoded
# once, even when several source methods share the same argument types.
def selected(-T: Data,data: F.Bytes,k: @+id: Word(32n) -> @+args: F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  R.selector(Maybe<&2,T>,A.Abi.take(4n,data),k,None{})
# A fallback receives the complete calldata both for a short selector and
# for a full unknown selector. A recognized selector keeps its own decoder.
def selected_or(-T: Data,+data: F.Bytes,methods: F.Bytes -> @+id: Word(32n) -> @+args: F.Bytes -> Maybe<&2,T>,
                fallback: F.Bytes -> T) -> Maybe<&2,T>:
  R.selector(Maybe<&2,T>,A.Abi.take(4n,data),methods(data),Some{fallback(data)})
def arm(-T: Data,id: Word(32n),other: Word(32n),yes: Maybe<&2,T>,no: Maybe<&2,T>) -> Maybe<&2,T>:
  Bool.pick(Maybe<&2,T>,Cmp.is_eq(Word.cmp(32n,id,other)),yes,no)
def split_word(-T: Data,v: A.Decoded<32n>,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match v:
    case A.ReadBytes{w,rest}: k(w,rest)
def word_result(-T: Data,v: Maybe<&2,A.Decoded<32n>>,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match v:
    case None{}: None{}
    case Some{payload}: split_word(T,payload,k)
def word(-T: Data,bs: F.Bytes,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word_result(T,A.Abi.take(32n,bs),k)
def finish(-T: Data,bs: F.Bytes,value: T) -> Maybe<&2,T>:
  match bs:
    case Nil{}: Some{value}
    case Con{h,t}: None{}

# Solidity offsets are relative to the full argument region. A later argument
# need not follow the preceding tail and only the requested data need exist.
def offset_count(data: F.Bytes,n: N.Num) -> Maybe<&2,F.Bytes>:
  match data n:
    case xs N.NZero{}: Some{xs}
    case Nil{} N.NPos{p}: None{}
    case Con{h,t} N.NPos{p}: offset_count(t,Counter.pred_pos(p))
def at_offset(data: F.Bytes,n: N.U256) -> Maybe<&2,F.Bytes>:
  offset_count(data,N.Word.num(256n,n))
def cons_byte(h: Word(8n),xs: Maybe<&2,F.Bytes>) -> Maybe<&2,F.Bytes>:
  match xs:
    case None{}: None{}
    case Some{t}: Some{Con{h,t}}
def payload_count(data: F.Bytes,n: N.Num) -> Maybe<&2,F.Bytes>:
  match data n:
    case xs N.NZero{}: Some{Nil{}}
    case Nil{} N.NPos{p}: None{}
    case Con{h,t} N.NPos{p}: cons_byte(h,payload_count(t,Counter.pred_pos(p)))
def payload(data: F.Bytes,n: N.U256) -> Maybe<&2,F.Bytes>:
  payload_count(data,N.Word.num(256n,n))
def field_piece(-T: Data,value: Maybe<&2,F.Bytes>,rest: F.Bytes,k: F.Bytes -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match value:
    case None{}: None{}
    case Some{bs}: k(bs,rest)
def field_offset(-T: Data,prefix: Maybe<&2,F.Bytes>,rest: F.Bytes,k: F.Bytes -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match prefix:
    case None{}: None{}
    case Some{tail}: word(T,tail,n => bs => field_piece(T,payload(bs,n),rest,k))
def blob(-T: Data,all: F.Bytes,heads: F.Bytes,k: F.Bytes -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,heads,idx => rest => field_offset(T,at_offset(all,idx),rest,k))
type Measured is Data:
  Measured{length: N.Num,body: F.Bytes}
def increment(h: Word(8n),tail: Measured) -> Measured:
  match tail:
    case Measured{n,bs}: Measured{N.Num.add(n,N.NPos{N.OneBit{}}),Con{h,bs}}
def measure(data: F.Bytes,position: Word(5n)) -> Measured:
  match data:
    case Nil{}: Measured{N.NZero{},A.Abi.zeros(Word.to_nat(5n,Word.sub(5n,Word.zero(5n),position)))}
    case Con{h,t}: increment(h,measure(t,Word.inc(5n,position)))
def encode_measured(item: Measured) -> F.Bytes:
  match item:
    case Measured{n,bs}: R.bytes(N.Word.low(256n,N.Word.num(32n,R.bits(32))),R.bytes(N.Word.low(256n,n),bs))
def encode_blob(data: F.Bytes) -> F.Bytes: encode_measured(measure(data,Word.zero(5n)))

def narrowed(-T: Data,a: Maybe<&2,F.Address>,rest: F.Bytes,k: F.Address -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match a:
    case Some{who}: k(who,rest)
    case None{}: None{}
def account(-T: Data,bs: F.Bytes,k: F.Address -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,bs,w => rest => narrowed(T,R.address(w),rest,k))

# Legacy fixed heads follow CALLDATALOAD. Preserve short heads by right-padding
# their low bytes. Once a full head exists, subsequent arguments remain intact.
def pad_word(data: F.Bytes) -> F.Bytes:
  match data:
    case Nil{}: A.Abi.zeros(32n)
    case Con{h,t}: Con{h,pad_word(t)}
def load_word(-T: Data,bs: F.Bytes,k: N.U256 -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,pad_word(bs),k)
def load_account(-T: Data,bs: F.Bytes,k: F.Address -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  load_word(T,bs,w => rest => k(N.Word.low(160n,N.U256.num(w)),rest))

def receive(-T: Data,input: F.Bytes,empty: T,methods: F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match input:
    case Nil{}: Some{empty}
    case Con{head,tail}: methods(Con{head,tail})

def small_value(-T: Data,+n: Nat,+w: N.U256,rest: F.Bytes,k: Word(n) -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  +value = N.Word.low(n,N.U256.num(w))
  Bool.pick(Maybe<&2,T>,Cmp.is_eq(Word.cmp(256n,w,N.Word.low(256n,N.Word.num(n,value)))),k(value,rest),None{})
def small(-T: Data,+n: Nat,bs: F.Bytes,k: Word(n) -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,bs,w => rest => small_value(T,n,w,rest,k))

def flag_result(-T: Data,value: Maybe<&2,Bool>,rest: F.Bytes,k: Bool -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  match value:
    case None{}: None{}
    case Some{x}: k(x,rest)
def flag(-T: Data,bs: F.Bytes,k: Bool -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,bs,w => rest => flag_result(T,Flags.decode(w),rest,k))

# A canonical dynamic tail contains its length, data and zero padding.
def concat(xs: F.Bytes,ys: F.Bytes) -> F.Bytes:
  match xs:
    case Nil{}: ys
    case Con{h,t}: Con{h,concat(t,ys)}
def append_measured(item: Measured,tail: F.Bytes) -> F.Bytes:
  match item:
    case Measured{n,bs}: R.bytes(N.Word.low(256n,n),concat(bs,tail))
def append_blob(data: F.Bytes,tail: F.Bytes) -> F.Bytes: append_measured(measure(data,Word.zero(5n)),tail)
def empty(bs: F.Bytes) -> Bool:
  match bs:
    case Nil{}: True{}
    case Con{h,t}: False{}
def same_head(x: Word(8n),right: F.Bytes,next: F.Bytes -> Bool) -> Bool:
  match right:
    case Nil{}: False{}
    case Con{y,ys}: Bool.pick(Bool,Cmp.is_eq(Word.cmp(8n,x,y)),next(ys),False{})
def same(left: F.Bytes,right: F.Bytes) -> Bool:
  match left:
    case Nil{}: empty(right)
    case Con{x,xs}: same_head(x,right,ys => same(xs,ys))
def canonical(-T: Data,input: F.Bytes,encoding: F.Bytes,value: T) -> Maybe<&2,T>:
  Bool.pick(Maybe<&2,T>,same(input,encoding),Some{value},None{})


# A successful foreign return uses the declared result's strict ABI decoder.
def decode_flag(data: F.Bytes) -> Maybe<&2,Bool>: R.flag_result(A.Abi.word(data))
def signed_word(value: Maybe<&2,N.U256>) -> Maybe<&2,Signed.I256>:
  match value:
    case None{}: None{}
    case Some{w}: Some{Signed.from_word(w)}
def decode_signed(data: F.Bytes) -> Maybe<&2,Signed.I256>: signed_word(A.Abi.word(data))
def digest_word(value: Maybe<&2,N.U256>) -> Maybe<&2,Digest.Bytes32>:
  match value:
    case None{}: None{}
    case Some{w}: Some{Digest.from_word(w)}
def decode_digest(data: F.Bytes) -> Maybe<&2,Digest.Bytes32>: digest_word(A.Abi.word(data))
def canonical_blob(data: F.Bytes,+value: F.Bytes) -> Maybe<&2,F.Bytes>:
  canonical(F.Bytes,data,encode_blob(value),value)
def decode_canonical_blob(+data: F.Bytes) -> Maybe<&2,F.Bytes>:
  blob(F.Bytes,data,data,value => rest => canonical_blob(data,value))
def decode_blob(data: F.Bytes) -> Maybe<&2,F.Bytes>: decode_canonical_blob(data)

# The 0.5.x dynamic ABI decoder checks word availability and masks addresses to low160.
def v1_account(-T: Data,bs: F.Bytes,k: F.Address -> F.Bytes -> Maybe<&2,T>) -> Maybe<&2,T>:
  word(T,bs,w => rest => k(N.Word.low(160n,N.U256.num(w)),rest))

# Encode several dynamic values while consuming each input exactly once.
type TupleField is Data:
  FixedField{word: F.Bytes}
  DynamicField{payload: F.Bytes}
type TupleParts is Data:
  TupleParts{heads: F.Bytes,tails: F.Bytes}
def prepend_fixed(w: F.Bytes,p: TupleParts) -> TupleParts:
  match p:
    case TupleParts{h,t}: TupleParts{concat(w,h),t}
def prepend_blob(offset: N.U256,tail: F.Bytes,p: TupleParts) -> TupleParts:
  match p:
    case TupleParts{h,t}: TupleParts{R.bytes(offset,h),concat(tail,t)}
def tuple_parts(fields: List<&2,TupleField>,+offset: N.U256) -> TupleParts:
  match fields:
    case Nil{}: TupleParts{Nil{},Nil{}}
    case Con{FixedField{w},rest}: prepend_fixed(w,tuple_parts(rest,offset))
    case Con{DynamicField{raw},rest}:
      +tail = append_blob(raw,Nil{})
      prepend_blob(offset,tail,tuple_parts(rest,Word.add(256n,offset,R.byte_length(tail))))
def join_parts(p: TupleParts) -> F.Bytes:
  match p:
    case TupleParts{heads,tails}: concat(heads,tails)
def encode_fields(fields: List<&2,TupleField>,offset: N.U256) -> F.Bytes:
  join_parts(tuple_parts(fields,offset))
