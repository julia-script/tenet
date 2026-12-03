import Base
import ./chain.bend as C
import ./dispatch.bend as D
import ./numbers.bend as N
import ./trace.bend as F
import ./uniform.bend as U
import ./bytes32.bend as B
import ./runtime.bend as R
import ./sha256.bend as SHA
import ./ripemd160.bend as RIPEMD

# The request is visible at its actual Cancun address and transfers no value.
# Authenticate the successful response against the computation on the original input.
def confirm(-S: Data,reply: F.Reply,expected: F.Bytes,encode: F.Bytes -> F.Bytes) -> C.Tx(S,F.Bytes):
  match reply:
    case F.Bad{reason}: U.halt(S,F.Bytes,reason)
    case F.Good{+data}: U.guard(S,F.Bytes,D.same(expected,data),Nil{},C.Tx.pure(S,F.Bytes,encode(data)))
def run(-S: Data,to: F.Address,+input: F.Bytes,compute: F.Bytes -> F.Bytes,encode: F.Bytes -> F.Bytes) -> C.Tx(S,F.Bytes):
  C.Tx.bind(S,F.Reply,F.Bytes,U.try_ask(S,F.Query{to,input}),reply => confirm(S,reply,compute(input),encode))
def unchanged(data: F.Bytes) -> F.Bytes: data
def sha(data: F.Bytes) -> F.Bytes: R.bytes(B.to_word(SHA.digest(data)),Nil{})
def ripemd(data: F.Bytes) -> F.Bytes: R.bytes(B.to_word(RIPEMD.digest(data)),Nil{})
def identity(-S: Data,data: F.Bytes) -> C.Tx(S,F.Bytes):
  run(S,N.Word.low(160n,N.Word.num(32n,R.bits(4))),data,unchanged,D.encode_blob)
def sha256(-S: Data,data: F.Bytes) -> C.Tx(S,F.Bytes):
  run(S,N.Word.low(160n,N.Word.num(32n,R.bits(2))),data,sha,unchanged)
def ripemd160(-S: Data,data: F.Bytes) -> C.Tx(S,F.Bytes):
  run(S,N.Word.low(160n,N.Word.num(32n,R.bits(3))),data,ripemd,unchanged)
