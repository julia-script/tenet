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

def empty() -> T.Seed: T.Seed{zero(),zero(),zero(),zero()}
def deploy() ->
    {U.run(T.Seed,T.seed_init(R.bytes(T.w(3),R.bytes(T.w(7),Nil{}))),env(5),empty(),T.w(9)) ==
     F.Over{T.Seed{T.w(3),T.w(7),T.w(5),Word.not(256n,zero())},Nil{}} : F.Run<T.Seed>}: {==}
def no_partial_args() ->
    {U.run(T.Seed,T.seed_init(R.bytes(T.w(3),Nil{})),env(5),empty(),T.w(9)) == F.Stop{Nil{}} : F.Run<T.Seed>}: {==}
