import Base
import ./uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N
import ../../base/map_words.bend as Maps
import ../../base/abi.bend as A
import ../../base/runtime.bend as R
import ../../base/dynamic_abi.bend as ABI
import ../../base/checked_words.bend as W

def w(n: U32) -> N.U256: N.Word.low(256n,N.Word.num(32n,R.bits(n)))
def zero() -> N.U256: Word.zero(256n)
def word_or_zero(data: F.Bytes) -> N.U256: R.word_or(A.Abi.word(data),zero())
def success(-S: Data) -> C.Tx(S,F.Bytes): C.Tx.pure(S,F.Bytes,Nil{})

def take_selector(-T: Data,n: U32,decode: F.Bytes -> Maybe<&2,T>,data: F.Bytes) -> Maybe<&2,T>:
  R.selector(Maybe<&2,T>,A.Abi.take(4n,data),id => args =>
    Bool.pick(Maybe<&2,T>,Cmp.is_eq(Word.cmp(32n,id,R.bits(n))),decode(args),None{}),None{})

type Vault is Data:
  Vault{owed: N.U256, deposits: Maps.Table}
type VaultCall is Data:
  Withdraw{amount: N.U256}

def withdrawn() -> N.U256:
  word_or_zero(R.prefix(1887761735,R.prefix(1712904422,R.prefix(185724685,R.prefix(2101282449,
    R.prefix(1180020152,R.prefix(2034116863,R.prefix(2130808140,R.prefix(1993672149,Nil{})))))))))

def amount(v: Maybe<&2,N.U256>) -> Maybe<&2,VaultCall>:
  match v:
    case None{}: None{}
    case Some{x}: Some{Withdraw{x}}

def decode_withdraw(data: F.Bytes) -> Maybe<&2,VaultCall>:
  take_selector(VaultCall,773487949,args => amount(A.Abi.word(args)),data)

def owed(s: Vault) -> N.U256:
  match s:
    case Vault{total,m}: total
def credit(s: Vault,who: F.Address) -> N.U256:
  match s:
    case Vault{total,m}: Maps.get(m,who)
def set_owed(s: Vault,word: N.U256) -> Vault:
  match s:
    case Vault{total,m}: Vault{word,m}
def set_credit(s: Vault,who: F.Address,v: N.U256) -> Vault:
  match s:
    case Vault{total,m}: Vault{total,Maps.put(m,who,v)}

def pay_account(+who: F.Address,+value: N.U256,+old: N.U256,+sum: N.U256) -> C.Tx(Vault,F.Bytes):
  U.guard(Vault,F.Bytes,W.le(value,old),R.prefix(3898738688,R.bytes(old,R.bytes(value,Nil{}))),
    U.guard(Vault,F.Bytes,W.le(value,sum),R.panic(),
      C.Tx.bind(Vault,Unit,F.Bytes,U.write(Vault,s => set_credit(s,who,Word.sub(256n,old,value))),_ =>
      C.Tx.bind(Vault,Unit,F.Bytes,U.write(Vault,s => set_owed(s,Word.sub(256n,sum,value))),_ =>
      C.Tx.bind(Vault,Unit,F.Bytes,U.send(Vault,who,value),_ =>
      C.Tx.bind(Vault,Unit,F.Bytes,U.emit(Vault,F.Log{Con{withdrawn(),Con{R.wide(who),Nil{}}},R.bytes(value,Nil{})}),_ => success(Vault)))))))

def vault_step(call: VaultCall) -> C.Tx(Vault,F.Bytes):
  match call:
    case Withdraw{+value}:
      U.nonpayable(Vault,F.Bytes,C.Tx.bind(Vault,F.Address,F.Bytes,U.environment(Vault,F.Address,U.caller),+who =>
        C.Tx.bind(Vault,N.U256,F.Bytes,U.read(Vault,N.U256,s => credit(s,who)),old =>
        C.Tx.bind(Vault,N.U256,F.Bytes,U.read(Vault,N.U256,owed),sum => pay_account(who,value,old,sum)))))

def vault_entry(bytes: F.Bytes) -> C.Tx(Vault,F.Bytes): U.entry(Vault,VaultCall,decode_withdraw,vault_step,bytes)

type Seed is Data:
  Seed{first: N.U256, second: N.U256, paid: N.U256, mask: N.U256}
def first(s: Seed,x: N.U256) -> Seed:
  match s:
    case Seed{a,b,c,d}: Seed{x,b,c,d}
def second(s: Seed,x: N.U256) -> Seed:
  match s:
    case Seed{a,b,c,d}: Seed{a,x,c,d}
def paid(s: Seed,x: N.U256) -> Seed:
  match s:
    case Seed{a,b,c,d}: Seed{a,b,x,d}
def mask(s: Seed,x: N.U256) -> Seed:
  match s:
    case Seed{a,b,c,d}: Seed{a,b,c,x}

def seed(start: N.U256,end: N.U256) -> C.Tx(Seed,F.Bytes):
  +a = start
  C.Tx.bind(Seed,Unit,F.Bytes,U.write(Seed,s => first(s,a)),_ =>
  C.Tx.bind(Seed,Unit,F.Bytes,U.write(Seed,s => second(s,a)),_ =>
  C.Tx.bind(Seed,Unit,F.Bytes,U.write(Seed,s => second(s,end)),_ =>
  C.Tx.bind(Seed,Unit,F.Bytes,U.write(Seed,s => mask(s,Word.not(256n,zero()))),_ =>
  C.Tx.bind(Seed,N.U256,F.Bytes,U.environment(Seed,N.U256,C.pay),v =>
  C.Tx.bind(Seed,Unit,F.Bytes,U.write(Seed,s => paid(s,v)),_ => success(Seed)))))))

def seed_args(xs: Maybe<&2,List<&2,N.U256>>) -> C.Tx(Seed,F.Bytes):
  match xs:
    case Some{Con{a,Con{b,Nil{}}}}: seed(a,b)
    case other: U.halt(Seed,F.Bytes,Nil{})
def seed_init(bytes: F.Bytes) -> C.Tx(Seed,F.Bytes): seed_args(R.words(2n,bytes))

def sum_bytes(fuel: Nat,data: F.Bytes,total: N.U256) -> C.Tx(Unit,F.Bytes):
  match fuel data:
    case any Nil{}: C.Tx.pure(Unit,F.Bytes,R.bytes(total,Nil{}))
    case 0n Con{b,t}: U.halt(Unit,F.Bytes,Nil{})
    case 1n+p Con{b,t}: sum_bytes(p,t,Word.add(256n,total,N.Word.low(256n,N.Word.num(8n,b))))
def sum_step(data: F.Bytes) -> C.Tx(Unit,F.Bytes):
  U.nonpayable(Unit,F.Bytes,sum_bytes(4n,data,zero()))
def sum_decode(bytes: F.Bytes) -> Maybe<&2,F.Bytes>:
  take_selector(F.Bytes,2718887176,ABI.decoded_blob,bytes)
def sum_entry(bytes: F.Bytes) -> C.Tx(Unit,F.Bytes):
  U.entry(Unit,F.Bytes,sum_decode,sum_step,bytes)
