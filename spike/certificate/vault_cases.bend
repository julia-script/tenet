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
