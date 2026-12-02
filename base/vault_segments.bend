import Base
import ./vault_abi.bend as A
import ./vault.bend as V
import ./segments.bend as M
import ./trace.bend as F
import ./chain.bend as C
import ./numbers.bend as N

def stretch(e: C.Env,d: F.Bytes,a: V.Vault,b: V.Vault,out: F.Out) -> Type:
  V.Both(A.who(e),a,b,out)

def split(-s: V.Vault,-b: V.W,+h: V.Inv(s,b)) -> V.Inv(s,b) & V.Inv(s,b): (h,h)

def every(ctor: C.Script<V.Vault>,p: M.Focus<V.Vault>,+pre: V.W,+e: C.Env,+args: F.Bytes,+mid: V.Vault,+mb: V.W,
          fit: N.U256.Fits(pre,C.pay(e)),
          created: C.Valid(V.Vault,A.entry,ctor,A.empty(),V.credit(pre,C.pay(e)),C.Frame{C.Tx.run(V.Vault,A.init(args),e,A.empty(),V.credit(pre,C.pay(e)))},mid,mb)) ->
    M.At(V.Vault,stretch,A.entry,p,mid,mb,C.Batch{},e,args,mid):
  M.deployed(V.Vault,Unit,s => b => V.Inv(s,b),V.transient,stretch,A.entry,
    s => b => g => fit => h => V.gift(s,b,g,fit,h),s => b => e => d => fit => h => A.step_keeps(s,b,e,d,fit,h),
    s => +b => +e => d => fit => h => A.step_moves(s,V.credit(b,C.pay(e)),e,d),
    s => b => h => split(s,b,h),Unit{},A.empty(),A.init,pre => e => data => fit => A.init_ok(pre,e,data,fit),
    ctor,p,pre,e,args,mid,mb,fit,created)
