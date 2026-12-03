import Base
import ./targets.bend as T
import ./uniform.bend as U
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

def sum_input(xs: F.Bytes) -> F.Bytes: R.prefix(2718887176,ABI.encode_blob(xs))
def array() -> F.Bytes: Con{N.Word.low(8n,N.Word.num(32n,R.bits(4))),Con{N.Word.low(8n,N.Word.num(32n,R.bits(255))),Nil{}}}
def sum_ok() ->
    {U.run(Unit,T.sum_entry(sum_input(array())),env(0),Unit{},zero()) == F.Over{Unit{},R.bytes(T.w(259),Nil{})} : F.Run<Unit>}: {==}
def too_many() -> F.Bytes:
  +z = Word.zero(8n)
  Con{z,Con{z,Con{z,Con{z,Con{z,Nil{}}}}}}
def sum_reverts() ->
    {U.run(Unit,T.sum_entry(sum_input(too_many())),env(0),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}

def account(+n: U32) -> T.Vault: T.Vault{T.w(n),M.put(M.empty(),addr(42),T.w(n))}
def withdraw() -> F.Bytes: R.prefix(773487949,R.bytes(T.w(1),Nil{}))
def entry(s: T.Vault,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<T.Vault>:
  U.run(T.Vault,T.vault_entry(d),e,s,b)
def receipt() -> C.Script<T.Vault>: C.SkipLog{C.ReturnFrame{}}
def send(inner: C.Script<T.Vault>) -> C.Script<T.Vault>:
  C.PaidBack{account(0),zero(),zero(),Nil{},inner,receipt()}
def nested() -> C.Script<T.Vault>:
  C.Invoke{env(0),withdraw(),account(0),zero(),send(C.EndBatch{}),C.EndBatch{}}
def script() -> C.Script<T.Vault>:
  C.Invoke{env(0),withdraw(),account(0),zero(),send(nested()),C.EndBatch{}}

# The first withdrawal exposes one remaining credit. The recipient invokes
# withdraw(1) again and receives the second payment before the parent logs.
def reentry() ->
    C.Valid(T.Vault,entry,script(),account(2),T.w(2),C.Batch{},account(0),zero()):
  ({==},
   (({==},
     (({==}, (({==}, (({==},{==}), ({==}, ({==},{==})))), ({==},{==}))),
      ({==}, ({==},{==})))),
    ({==},{==})))

def insufficient() ->
    {entry(account(0),zero(),env(0),withdraw()) ==
     F.Stop{R.prefix(3898738688,R.bytes(zero(),R.bytes(T.w(1),Nil{})))} : F.Run<T.Vault>}: {==}
