import Base
import ./numbers.bend as N
import ./abi.bend as A
import ./trace.bend as F
import ./chain.bend as C
import ./observations.bend as O
import ./vault.bend as V

def bits(x: U32) -> Word(32n):
  match x:
    case U32{w}: w

def drop_bits(n: Nat,x: N.Num) -> N.Num:
  match n:
    case 0n: x
    case 1n+p: drop_bits(p,N.Num.high(x))

def pack(n: Nat,+x: N.Num,tail: F.Bytes) -> F.Bytes:
  match n:
    case 0n: tail
    case 1n+p: pack(p,drop_bits(8n,x),Con{N.Word.low(8n,x),tail})

def word_bytes(w: V.W,tail: F.Bytes) -> F.Bytes: pack(32n,V.num(w),tail)
def u32_bytes(w: U32,tail: F.Bytes) -> F.Bytes: pack(4n,N.Word.num(32n,bits(w)),tail)
def unwrap(x: Maybe<&2,V.W>) -> V.W:
  match x:
    case None{}: Word.zero(256n)
    case Some{w}: w

def topic(a: U32,b: U32,c: U32,d: U32,e: U32,f: U32,g: U32,h: U32) -> V.W:
  unwrap(A.Abi.word(u32_bytes(a,u32_bytes(b,u32_bytes(c,u32_bytes(d,u32_bytes(e,u32_bytes(f,u32_bytes(g,u32_bytes(h,Nil{}))))))))))

# Deposited(address,uint256)
def deposited() -> V.W: topic(765748903,2990736628,2122840622,509247929,2199709007,3961062748,3799501359,968508100)
# Withdrawn(address,uint256)
def withdrawn() -> V.W: topic(1887761735,1712904422,185724685,2101282449,1180020152,2034116863,2130808140,1993672149)
# deposit()
def deposit_id() -> U32: 3504541104
# withdraw(uint256)
def withdraw_id() -> U32: 773487949
# owedTo(address)
def view_id() -> U32: 2221069921
# Insufficient(uint256,uint256)
def insufficient_id() -> U32: 3898738688
# Panic(uint256)
def panic_id() -> U32: 1313373041

def event(tag: V.W,who: F.Address,amount: V.W) -> F.Log:
  F.Log{Con{tag,Con{N.Word.low(256n,N.Word.num(160n,who)),Nil{}}},word_bytes(amount,Nil{})}
def panic() -> F.Bytes:
  u32_bytes(panic_id(),pack(32n,N.Word.num(32n,bits(17)),Nil{}))
def insufficient(s: V.Vault,+who: F.Address,amount: V.W) -> F.Bytes:
  u32_bytes(insufficient_id(),pack(32n,V.at(s,who),word_bytes(amount,Nil{})))
def none() -> V.Method: V.Invalid{Nil{}}

def deposit(static: Bool,who: F.Address,v: V.W,tail: F.Bytes) -> V.Method:
  match static tail:
    case False{} Nil{}: V.Deposit{event(deposited(),who,v),panic()}
    case True{} t: none()
    case False{} Con{h,t}: none()

# Under STATICCALL a guard can revert with data before the first write.
def frozen(t: F.Run<V.Vault>) -> V.Method:
  match t:
    case F.Stop{why}: V.Invalid{why}
    case other: none()

def restrict(s: V.Vault,who: F.Address,static: Bool,m: V.Method) -> V.Method:
  match static:
    case True{}: frozen(V.step(s,who,Word.zero(256n),m))
    case False{}: m

def withdraw(+s: V.Vault,+who: F.Address,static: Bool,allowed: Bool,arg: Maybe<&2,V.W>) -> V.Method:
  match allowed arg:
    case True{} Some{+w}: restrict(s,who,static,V.Withdraw{w,event(withdrawn(),who,w),insufficient(s,who,w),panic()})
    case False{} a: none()
    case True{} None{}: none()

def read_address(s: V.Vault,+w: V.W,ok: Maybe<&2,N.FitsIn(160n,V.num(w))>) -> V.Method:
  match ok:
    case None{}: none()
    case Some{h}: V.View{pack(32n,V.at(s,N.Word.low(160n,V.num(w))),Nil{})}

def view(s: V.Vault,allowed: Bool,arg: Maybe<&2,V.W>) -> V.Method:
  match allowed arg:
    case True{} Some{+w}: read_address(s,w,N.FitsIn.check(160n,V.num(w)))
    case False{} a: none()
    case True{} None{}: none()

def choose(s: V.Vault,who: F.Address,v: V.W,static: Bool,empty_value: Bool,tail: F.Bytes,d: Bool,w: Bool,r: Bool) -> V.Method:
  match d w r:
    case True{} b c: deposit(static,who,v,tail)
    case False{} True{} c: withdraw(s,who,static,empty_value,A.Abi.word(tail))
    case False{} False{} True{}: view(s,empty_value,A.Abi.word(tail))
    case False{} False{} False{}: none()

def decode(s: V.Vault,who: F.Address,+v: V.W,static: Bool,head: Maybe<&2,A.Decoded<4n>>) -> V.Method:
  match head:
    case None{}: none()
    case Some{A.ReadBytes{+sel,tail}}:
      choose(s,who,v,static,Cmp.is_eq(Word.cmp(256n,v,Word.zero(256n))),tail,
        U32.is_eq(U32{sel},deposit_id()),U32.is_eq(U32{sel},withdraw_id()),U32.is_eq(U32{sel},view_id()))

def call(+s: V.Vault,b: V.W,e: C.Env,d: F.Bytes) -> F.Run<V.Vault>:
  match e:
    case C.Env{+who,+v,time,block,self,chain,static}:
      V.step(s,who,v,decode(s,who,v,static,A.Abi.take(4n,d)))

def entry(s: V.Vault,b: V.W,e: C.Env,d: F.Bytes) -> F.Run<V.Vault>: call(s,b,e,d)

def step_keeps(+s: V.Vault,b: V.W,e: C.Env,d: F.Bytes,fits: N.U256.Fits(b,C.pay(e)),h: V.Inv(s,b)) ->
    F.Keeps(V.Vault,Unit,s => b => V.Inv(s,b),V.transient,V.transient(s),V.credit(b,C.pay(e)),entry(s,V.credit(b,C.pay(e)),e,d)):
  match e:
    case C.Env{+who,+v,time,block,self,chain,static}:
      V.step_keeps(s,who,v,b,decode(s,who,v,static,A.Abi.take(4n,d)),fits,h)

def who(e: C.Env) -> F.Address:
  match e:
    case C.Env{caller,v,time,block,self,chain,static}: caller

def step_moves(+s: V.Vault,b: V.W,e: C.Env,d: F.Bytes) -> V.moves(who(e),s,b,entry(s,b,e,d)):
  match e:
    case C.Env{+caller,+v,time,block,self,chain,static}:
      V.step_moves(s,caller,v,b,decode(s,caller,v,static,A.Abi.take(4n,d)))

def empty() -> V.Vault: V.Vault{Word.zero(256n),None{}}
def construct(args: F.Bytes,ok: Bool) -> C.Tx(V.Vault,F.Bytes):
  match args ok:
    case Nil{} True{}: e => s => b => k => k(Nil{},empty(),b)
    case Nil{} False{}: e => s => b => k => F.Stop{Nil{}}
    case Con{h,t} flag: e => s => b => k => F.Stop{Nil{}}

def init(args: F.Bytes) -> C.Tx(V.Vault,F.Bytes):
  +e => s => b => k => construct(args,Cmp.is_eq(Word.cmp(256n,C.pay(e),Word.zero(256n))))(e,s,b,k)

def construct_ok(args: F.Bytes,flag: Bool,e: C.Env,+b: V.W) ->
    (C.LocalInit(V.Vault,C.Tx.run(V.Vault,construct(args,flag),e,empty(),b))
    & V.keeps(b,C.Tx.run(V.Vault,construct(args,flag),e,empty(),b))):
  match args flag:
    case Nil{} True{}: (Unit{},V.start(b),{==})
    case Nil{} False{}: (Unit{},Unit{})
    case Con{h,t} x: (Unit{},Unit{})

def init_ok(pre: V.W,+e: C.Env,args: F.Bytes,fits: N.U256.Fits(pre,C.pay(e))) ->
    (C.LocalInit(V.Vault,C.Tx.run(V.Vault,init(args),e,empty(),V.credit(pre,C.pay(e))))
    & V.keeps(V.credit(pre,C.pay(e)),C.Tx.run(V.Vault,init(args),e,empty(),V.credit(pre,C.pay(e))))):
  construct_ok(args,Cmp.is_eq(Word.cmp(256n,C.pay(e),Word.zero(256n))),e,V.credit(pre,C.pay(e)))

def seen(ctor: C.Script<V.Vault>,p: O.Point<V.Vault>,+pre: V.W,+e: C.Env,+args: F.Bytes,+mid: V.Vault,+mb: V.W,-t: V.Vault,-v: V.W,
         fits: N.U256.Fits(pre,C.pay(e)),
         created: C.Valid(V.Vault,entry,ctor,empty(),V.credit(pre,C.pay(e)),C.Frame{C.Tx.run(V.Vault,init(args),e,empty(),V.credit(pre,C.pay(e)))},mid,mb),
         point: O.Located(V.Vault,entry,p,mid,mb,C.Batch{},t,v)) -> V.Inv(t,v):
  O.deployed(V.Vault,Unit,s => b => V.Inv(s,b),V.transient,entry,s => b => g => fit => h => V.gift(s,b,g,fit,h),s => b => e => d => fit => h => step_keeps(s,b,e,d,fit,h),
    Unit{},empty(),init,pre => e => data => fit => init_ok(pre,e,data,fit),ctor,p,pre,e,args,mid,mb,t,v,fits,created,point)
