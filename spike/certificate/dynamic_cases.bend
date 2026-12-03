import Base
import ./targets.bend as T
import ../../base/uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/runtime.bend as R
import ../../base/dynamic_abi.bend as ABI
import ../../base/map_words.bend as M

def zero() -> N.U256: Word.zero(256n)
def addr(n: U32) -> F.Address: N.Word.low(160n,N.Word.num(32n,R.bits(n)))
def env(v: U32) -> C.Env: C.Env{addr(42),T.w(v),zero(),zero(),addr(11),T.w(1),False{}}

def sum_input(xs: F.Bytes) -> F.Bytes: R.prefix(2718887176,ABI.encode_blob(xs))
def array() -> F.Bytes: Con{N.Word.low(8n,N.Word.num(32n,R.bits(4))),Con{N.Word.low(8n,N.Word.num(32n,R.bits(255))),Nil{}}}
def sum_ok() ->
    {U.run(Unit,T.sum_entry(sum_input(array())),env(0),Unit{},zero()) == F.Over{Unit{},R.bytes(T.w(259),Nil{})} : F.Run<Unit>}: {==}
def too_many() -> F.Bytes:
  +z = Word.zero(8n)
  Con{z,Con{z,Con{z,Con{z,Con{z,Nil{}}}}}}
def sum_reverts() ->
    {U.run(Unit,T.sum_entry(sum_input(too_many())),env(0),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}
