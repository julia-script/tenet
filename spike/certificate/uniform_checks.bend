import Base
import ../../base/uniform.bend as U
import ../../base/trace.bend as F
import ../../base/chain.bend as C
import ../../base/numbers.bend as N

def zero() -> N.U256: Word.zero(256n)
def frozen() -> C.Env:
  C.Env{Word.zero(160n),zero(),zero(),zero(),Word.zero(160n),zero(),True{}}

def after_write() -> C.Tx(Unit,F.Bytes):
  C.Tx.bind(Unit,Unit,F.Bytes,U.write(Unit,s => Unit{}),v => C.Tx.pure(Unit,F.Bytes,Nil{}))

def frozen_refuses_a_write() ->
    {U.run(Unit,after_write(),frozen(),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}

def reject_unknown(data: F.Bytes) ->
    {U.run(Unit,U.entry(Unit,Unit,d => None{},v => U.Nonpayable{C.Tx.pure(Unit,F.Bytes,Nil{})},data),frozen(),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}

def open_env() -> C.Env:
  C.Env{Word.zero(160n),zero(),zero(),zero(),Word.zero(160n),zero(),False{}}
def bad_or_good(reply: F.Reply) -> C.Tx(Unit,F.Bytes):
  match reply:
    case F.Bad{error}: C.Tx.pure(Unit,F.Bytes,error)
    case F.Good{data}: U.halt(Unit,F.Bytes,data)
def insolvent() ->
    {U.run(Unit,C.Tx.bind(Unit,F.Reply,F.Bytes,U.try_call(Unit,F.Request{Word.zero(160n),Word.inc(256n,zero()),Nil{}}),bad_or_good),
      open_env(),Unit{},zero()) == F.Over{Unit{},Nil{}} : F.Run<Unit>}: {==}
def static_payment() ->
    {U.run(Unit,C.Tx.bind(Unit,F.Reply,F.Bytes,U.try_call(Unit,F.Request{Word.zero(160n),Word.inc(256n,zero()),Nil{}}),bad_or_good),
      frozen(),Unit{},zero()) == F.Stop{Nil{}} : F.Run<Unit>}: {==}
